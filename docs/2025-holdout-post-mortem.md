# 2025 Holdout Post-Mortem

## Purpose

本文解释 M1-14 已观察到的 2025 正式 Holdout 结果。唯一数据权威是 Formal
Benchmark、Formal Strategy、它们的不可变结果/权益/仓位规模/公司行动制品，以及
同一 Frozen Snapshot。本文不提供投资建议或未来收益承诺。

## Not a New OOS

2025 状态是 `EVALUATED`，不能再称为 strict unseen。M1-15 没有创建 Backtest
Run、Metrics、Observation、StrategyVersion 或 BenchmarkVersion，也没有执行 Replay
或调用外部 Provider。

## Exposure

Capital deployed 定义为每个 evaluation point 的 `market_value / equity`，全部使用
Decimal。Benchmark 投资 249/250 Bars（99.6%），平均部署 94.2609%；Strategy 投资
153/250 Bars（61.2%），平均部署 59.2329%。两者最大部署均不超过 1，且现金均不为负。

## Turnover

Strategy turnover 为 59.801680600159905411，Benchmark 为
0.904143905111434349。高换手来自 31 次完整进场和 31 次完整离场；该事实只解释已发生
的执行频率，不构成参数评价。

## Costs

Strategy 的正式执行成本为 896.7704682 USD，其中 commission 597.8468082、
slippage 298.92366。基于实际 fill 的账务恒等分解得到交易参考价 gross contribution
1023.6，减去上述明确成本后为 realized trading PnL 126.8295318。这里的 gross 不是
零成本回测，也不是反事实收益。

## Dividend Capture

冻结日程包含 4 次现金股息：2025-03-21、2025-06-20、2025-09-19、
2025-12-19。Benchmark 四次均持仓，获得 116.498032；Strategy 在 3 月和 9 月持仓，
获得 56.290686，在 6 月和 12 月没有 entitlement。未捕获事实不构造假想组合收益。

## Trade Cycles

62 笔正式成交严格对应 31 BUY + 31 SELL，即 31 个闭合 cycle，未闭合 cycle 为 0。
持仓期最短 1、最长 14、中位数 5、平均 4.935483870967741935483870968 个
evaluation Bars；日历日最短 1、最长 20、中位数 7、平均
7.129032258064516129032258065。

Whipsaw 预先固定定义为进场后不超过 5 个 evaluation Bars 离场，仅因该窗口等于
已冻结 `sma_period=5`，它不是策略规则。共有 20 个（64.5161%）cycle，相关 realized
PnL 为 -1694.99696913，相关执行成本为 576.73696913。

## Cash State

Strategy 空仓 97 Bars；其中 Benchmark 已持仓 96 Bars。用前一日收盘持仓状态归类
下一段 underlying close-to-close return，Strategy 空仓期间包含 53 个正、43 个负、
0 个平盘期间。此处没有假设空仓资金按 Benchmark 复利。

## Risk Reduction

Strategy 的 volatility 10.9232%、最大回撤 -10.9406%，低于 Benchmark 的
18.3561% 与 -17.7889%；同时 Strategy total return 1.8312%、Sharpe 0.2231，低于
Benchmark 的 15.4181% 与 0.8813。较低风险暴露不能被自动评价为更好。

## Monthly Attribution

月度事实由同一条正式 daily equity、实际 trades 与 dividend events 聚合，不是 12 次
新回测。不可变 Attribution Artifact 完整保存 2025-01 至 2025-12 的 realized PnL、
dividend、execution cost、月末 equity 与 invested fraction。Strategy 成本最高月份为
2025-10（105.42315375 USD）。

## No Optimization

没有改变 SMA5、target percent、成本、执行模型、Benchmark、日期或任何策略规则；
没有 parameter search、ranking、OOS 重用或自动治理决定。

## No Counterfactual Backtest

M1-15 没有启动 Backtest Engine。所有 gross/net 数字均来自既有 fill、commission、
slippage、equity 与 accounting facts 的账务分解，不表示“零成本策略收益”。

## Future Research Boundary

任何由 2025 结果启发的新想法，只能在未来独立 Dataset 上预先注册并验证；不得在
2025 上重新包装为 strict unseen 验证。
