# M3 Risk Context Integration

M3-04 将 M3-03 accounting facts 与 M3-02 valuation facts 组合到不可变的
`IntegratedRiskContext`。每类事实保留来源和 hash，并在规则引擎前做一致性检查。

## 权威输入

Builder 只接受明确提供的 `OrderIntent`、accounting state、valuation、approved market
context、versioned TESTING policy、operational state、UTC evaluation timestamp 与
correlation identity。Risk rule 不访问数据库、Provider 或 Broker，也不猜缺失输入。

Context identity 绑定 accounting state/source snapshot、portfolio snapshot、valuation、
market context、policy、operational state、normalized intent、evaluation timestamp、
OrderIntent 与 correlation ID。valuation 必须来自同一 portfolio、accounting snapshot 与
market context；symbol 必须唯一映射到一个 approved mark。任何 mismatch、缺失 mark、
歧义 instrument 或 policy authority 问题均 fail-safe。

## Intent normalization

现有 `OrderIntent` 三类 intent 分别使用 `quantity`、`target_quantity` 或
`target_percent`，且恰好一个字段存在；target percent 的 core 范围为 0–1。

`TARGET_PERCENT` 使用 Decimal 严格计算：

```text
desired_market_value = portfolio_equity × target_percent
desired_quantity = desired_market_value / approved_mark
quantity_delta = desired_quantity - current_accounting_quantity
```

没有隐式 rounding 或 lot quantization。equity 小于等于 0 返回
`INVALID_EQUITY_FOR_TARGET_PERCENT`；mark 缺失返回 `MISSING_MARK`。`QUANTITY` 与
`TARGET_POSITION` 复用既有 contract，并以 accounting authority 校验 current quantity。

## Projected facts 与 identity

`ProjectedPortfolioRiskFacts` 以 Decimal 表达 current/target quantity、delta、mark、
current/projected cash、market value、weight 与 gross/net exposure。它不会 apply
synthetic Trade，也不设置任意 concentration limit。

费用 authority 是 versioned TESTING policy 的 `estimated_commission`，明确标记
`SYNTHETIC_TEST_ONLY`；它是 pre-trade estimate，不会重复 M3-03 已发生 commission。

完全相同输入返回缓存中的同一 semantic evaluation。同一 business identity 若绑定不同
policy、valuation、operational state 或 timestamp，则以 `IDEMPOTENCY_CONFLICT`
fail-safe。缓存只用于技术幂等，不是持久审计账本。

M3-04 未访问 2027，未调用 Provider/Broker，也没有进入 ExecutionEngine。
