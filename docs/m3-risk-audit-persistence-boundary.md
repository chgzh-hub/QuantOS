# M3 Risk Audit Persistence Boundary

M3-04 定义 `CoreRiskEvaluation`、`CoreRiskAuditRecord`、
`RiskAuditBundleRepository` contract 与 in-memory contract fake。当前仅为 engineering
persistence boundary ready，不是 persistent audit ledger ready；数据库迁移为 `NONE`。

## Audit record

不可变 audit record 绑定：

- OrderIntent、normalized-intent hash 与 correlation ID；
- accounting-state、portfolio-snapshot、valuation 与 market-context hash；
- policy identity/version/hash 与 operational-state hash；
- ordered rule identities、outcomes 与 machine reason codes；
- final core RiskDecision、evaluation timestamp/hash 与 audit hash。

Audit 不包含 API key、token、password、环境变量、raw exception message 或 stack trace。

## 未来持久化要求

未来进入 Execution handoff 前，evaluation 与 audit record 必须作为一个原子 bundle
持久化，并可按 evaluation ID 与 correlation ID 恢复。只有 durable bundle 成功后，PASS
才有资格进入下游；它仍不代表 human/PAPER/LIVE authorization。

当前 in-memory repository 只验证 interface、bundle identity、idempotent write 和
conflict 语义。它不是审计真相，进程丢失后不可恢复。RiskEngine cache 同样不是 ledger。
未来 durable repository 必须保持 append-only/idempotent identity、原子性和 fail-closed
recovery，不能先把仅 RAM 中的 PASS 交给 Execution。

## 保留的 traceability gaps

M3-04 没有扩大 core domain 修改范围，以下 gaps 仍未解决：

1. `OrderIntent` 缺 explicit `strategy_version`；
2. `Order` 缺 explicit `risk_decision_id`；
3. `Trade` 缺完整 upstream linkage。

当前只以既有 identity 与 application-level correlation 支持工程测试。没有创建 Order、
Trade、Broker action、Provider call、Approval、PAPER/LIVE action 或 2027 access。
