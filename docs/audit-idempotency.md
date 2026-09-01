# Audit、幂等与系统状态

M0-09 为 QuantOS 增加最小、持久化的审计轨迹、幂等占用和系统状态历史能力。这些能力是后续模块的安全基础，本身不执行策略、风控、撮合或交易。

## Audit Trail

`AuditRecord` 由业务层在确实需要审计时显式创建，记录：

- 谁或哪个模块执行操作：`source`
- 操作针对的实体类型与标识：`entity_type`、`entity_id`
- 执行了什么操作：`action`、`message`
- 操作时间：timezone-aware `timestamp`
- 所属链路：`correlation_id`

审计 Repository 只提供 append 和查询，不提供 update 或 delete。审计不保存完整领域对象或完整请求 payload。metadata 只允许一层简单标量值；AuditService 会将 `password`、`token`、`secret`、`api_key` 和 `private_key` 等敏感键的值替换为 `[REDACTED]`。

## Correlation ID

`correlation_id` 是 UUID，可自动生成，也可由调用方显式传递，使同一条未来业务链路能够关联查询。它不是数据库主键，也不会替代 signal、order intent、order、trade 等对象自己的业务 UUID。

## Idempotency

PostgreSQL 是当前唯一的幂等事实来源。`idempotency_keys` 使用 `(scope, key)` 联合主键，acquire 通过 PostgreSQL `INSERT ... ON CONFLICT DO NOTHING` 原子完成，不使用存在竞态的“先 SELECT、再 INSERT”。

第一次 acquire 返回 `acquired=true`；重复 acquire 返回 `acquired=false` 及原记录的 `correlation_id`。过期记录只会在明确调用 cleanup 时删除，没有后台清理线程。

幂等 key 只能使用普通随机标识或非敏感业务标识。禁止把 Authorization header、API Token、券商 key、密码、私钥或其他 Secret 放入 key。当前不保存 HTTP response body，也不重放响应。

## System State

`system_state_records` 保存组件状态的追加式历史，例如 RUNNING、DEGRADED 和 FAILED。它不是单行“当前状态”表；最新状态通过 component 和 timestamp 查询。SystemStateService 不执行健康检查、心跳或自动故障探测。

## EventBus 与 API 边界

Event 不等于 Audit。EventBus 发布事件时不会自动写审计表，也没有启用审计 handler。当前没有新增 audit、idempotency 或 system-state HTTP API。

Redis 不作为幂等事实来源，未使用 SETNX、lock、Stream 或 Pub/Sub。

## 当前不实现

- 分布式 tracing 平台
- OpenTelemetry collector
- event sourcing
- Redis 幂等或分布式锁
- 自动业务重试
- 后台 heartbeat 或清理 scheduler
- HTTP idempotency response replay
- 自动持久化所有 Event
- FastAPI 自动启动/停止审计

最后一项暂不自动启用，是为了避免数据库短暂不可用时影响应用安全启动或关闭。调用方可以在未来业务边界明确后，通过服务显式记录状态和审计。
