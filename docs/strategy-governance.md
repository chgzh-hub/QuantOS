# Strategy Governance

M0-10 建立策略元数据、版本、说明书和人工审批的安全边界，不实现任何策略计算、回测、模拟交易或实盘交易。

## 对象关系

```text
Strategy（稳定身份）
  ↓
StrategyVersion（不可随意修改的版本与来源信息）
  ↓
StrategySpecification（一个版本至多一份正式说明书）
  ↓
TESTING
  ↓
BACKTESTED（仅流程状态，不代表存在回测引擎或盈利）
  ↓
PAPER（仅流程状态，不代表存在模拟盘）
  ↓
Human Approval（必须由明确的人类 actor 执行）
  ↓
APPROVED
```

`Strategy` 只保存稳定的 UUID、机器友好代码、名称、描述和创建时间，不保存 Python 策略代码。一个 `Strategy` 可以拥有多个 SemVer 版本。

`StrategyVersion` 保存状态、说明书 SHA-256、代码 SHA-256、完整 40 字符 Git SHA，以及最近一次人工批准事实。正式说明书或行为改变时必须创建新版本；Repository 不提供通用 update/delete，已批准版本不能覆盖说明书、代码 hash、Git commit、版本或 strategy identity。

`StrategySpecification` 使用 UniverseSpec、FrequencySpec、ParameterSpec、RuleSpec、PositionSpec 和 RiskRequirementSpec 等受控模型，不使用松散的 `dict[str, Any]` 充当业务对象。JSONB 只存在于持久化边界，读取后必须转换回领域模型。Decimal 参数使用显式 decimal 标记序列化，不转换为浮点数。

## 稳定 hash

Specification hash 使用 canonical JSON（UTF-8、键排序、紧凑分隔符）和 SHA-256。以下行为说明字段参与 hash：

- `hypothesis`
- `universe`
- `frequency`
- `parameters`
- `entry_rules`
- `exit_rules`
- `position_rules`
- `risk_requirements`

以下身份或运行时字段不参与 hash：`specification_id`、`strategy_id`、`version`、`created_at`。因此 YAML/映射键顺序或创建时间变化不会改变语义相同说明书的 hash。

Code hash 只对调用者明确提供的字符串或 bytes 计算 SHA-256；不会执行代码，也不会扫描 Git 仓库。

## 状态与人工闸门

非审批状态转换仅允许：

- `DRAFT → TESTING`
- `TESTING → DRAFT | BACKTESTED`
- `BACKTESTED → TESTING | PAPER`
- `PAPER → BACKTESTED`

进入 `TESTING` 或后续状态前，`spec_hash`、`code_hash` 和 `git_commit` 必须完整。当前不会访问 Git 验证 commit 是否真实存在。

审批动作规则：

- `PAPER → APPROVED`：只能由人工 APPROVE
- `PAPER → BACKTESTED`：人工 REJECT
- `APPROVED → PAPER`：REVOKE
- `APPROVED → PAUSED`：PAUSE
- `PAUSED → APPROVED`：需要新的人工 RESUME
- 任意非 `ARCHIVED` 状态可 ARCHIVE；`ARCHIVED` 不可恢复

`codex`、`ai`、`system` 和 `automation`（不区分大小写）不能执行 APPROVE 或使 PAUSED 版本重新 APPROVED。这个限制同时存在于 Service 和 PostgreSQL 约束中。

每次 APPROVE、REJECT、REVOKE、PAUSE、RESUME、ARCHIVE 会在同一个 PostgreSQL 事务中完成：

1. 锁定并更新 StrategyVersion 状态；
2. append StrategyApprovalRecord；
3. append AuditRecord；
4. 两条记录使用同一个 correlation_id。

任一步失败时整个事务回滚。Approval Repository 不提供 update/delete。离开 APPROVED 后保留最近一次 `approved_at` 和 `approved_by`，当前状态由 `status` 表达，完整历史由 ApprovalRecord 表达。

## Live eligibility 的边界

纯函数 `is_live_eligible` 只检查：

- 状态为 APPROVED；
- approved_by 与 approved_at 完整；
- spec_hash、code_hash、git_commit 完整。

`Live Eligible ≠ Live Trading Enabled`。QuantOS 当前仍没有 RiskEngine、ExecutionEngine、Broker 或 Live Safety Gate，也不会提交真实订单或操作真实资金。

## 示例说明书

[`strategy_specs/example_strategy.yaml`](../strategy_specs/example_strategy.yaml) 仅展示非执行格式，不具有投资意义，不代表任何可用策略。
