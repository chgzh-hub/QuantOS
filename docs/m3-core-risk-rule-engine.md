# M3 Core Risk Rule Engine

M3-04 的执行边界严格停在：

```text
OrderIntent → RiskContextBuilder → CoreRiskEngine → RiskDecision
```

机器 PASS 仅表示 `MACHINE_RISK_CHECKS_PASSED`，不代表 human approval、Strategy
Approval、PAPER、LIVE 或 Broker submission authorization。

## Versioned TESTING policy

固定规则顺序由 policy 明确声明，而不是依赖 dict/set：

1. intent structural validity；
2. current-policy long-only；
3. current-policy no-leverage/cash funding；
4. kill switch；
5. duplicate business intent；
6. stale intent。

long-only、cash-only、no-leverage 与 no-short 是当前 versioned policy 约束，不是永久
领域限制。M3-04 没有引入 position、concentration、daily-loss 或 turnover 生产阈值。

## Rule semantics

- Structural rule 校验 normalized intent 与 projected facts 完整且一致。
- Long-only rule 只阻止最终 target quantity 小于 0；SELL 减仓和平至 0 合法。
- Cash rule 对增加 long exposure 检查 notional 加显式 TESTING commission；projected
  cash 小于 0 返回 `CASH_INSUFFICIENT`。
- `STOP_NEW_ORDERS` 按 M3-01 authority 阻止所有新 executable intents；本阶段不添加
  risk-reducing exception，也不执行 cancel/close 行为。
- Duplicate rule 区分 business duplicate 与 technical exact repeat。
- Stale rule 只使用 policy 显式 `max_intent_age_seconds`；未配置时返回确定的
  policy-unspecified reason，不隐藏默认秒数。evaluation time 早于 intent time 会
  fail-safe。

## Aggregation 与异常安全

聚合顺序固定为 `REJECT > MODIFY > PASS`。compatible modifications 合并；字段冲突为
`MODIFICATION_CONFLICT → REJECT`。规则异常转换为不可执行 REJECT，只记录 rule
identity、exception type 与脱敏 deterministic fingerprint；raw message 和 stack trace
不进入 audit。

相同完整 context 产生相同 ordered results、core `RiskDecision`、deterministic UUID 与
evaluation hash。最终 decision 复用现有 core `RiskDecision`，没有平行生产决策模型。

固定 synthetic registry 含 21 个场景，覆盖三类 normalization、增减仓和平仓、穿越
short、cash/commission、幂等冲突、staleness、kill switch、missing mark、zero/negative
equity、authority mismatch、rule exception、MODIFY merge/conflict 与 replay。
