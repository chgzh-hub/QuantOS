# Transaction Cost and Research Robustness Stress

## Why Costs Matter

交易越频繁，手续费和不利成交偏移累积得越多。完全零成本的结果只能作为
frictionless baseline，用于回归和对照，不能当作现实执行估计。

## Commission

M1-03 仅支持 `NONE` 与 `PROPORTIONAL`。比例手续费使用 Decimal ratio：

```text
commission = quantity × fill_price × commission_rate
```

例如 `0.001` 表示 0.1%，BUY 与 SELL 使用相同比率。系统不按币种或交易所猜测
费率，也不自动加入税费、最低收费或市场专用规则。

## Slippage

M1-03 仅支持 `NONE` 与 `BPS`。`slippage_rate = slippage_bps / 10000`，且滑点
始终使成交价格对交易方向不利：

```text
BUY fill  = reference_price × (1 + slippage_rate)
SELL fill = reference_price × (1 - slippage_rate)
```

## Fill

成交时序保持不变：策略观察 Bar T 后，最早使用下一根 eligible Bar 的 close 作为
reference price，再应用一次方向性滑点得到模拟 fill price，最后按 fill 计算手续费。
不存在同 Bar 成交、partial fill、数量自动缩减或未来价格预读。

## Accounting

BUY 所需现金为 `quantity × fill_price + commission`；手续费进入持仓平均成本。
SELL 现金流为 `quantity × fill_price - commission`；已实现盈亏等于净卖出收入减去
处置成本基础。未实现盈亏使用已经包含历史 BUY 手续费的平均成本。

## No Double Count

滑点已经反映在 `Trade.price`，手续费已经真实改变 cash 和 cost basis。分析层的
`total_commission`、`total_slippage_cost`、`total_execution_cost` 仅用于归因汇总，
不会再次从收益或权益扣除。Portfolio mark 始终使用观测 Bar close，不应用滑点。

## Zero Cost

ZERO 使用 `NONE` commission 与 `NONE` slippage，只是 frictionless simulation。
它用于复现 M1-02 的经济行为，不代表现实交易没有成本。

## Cost Stress

正式协议固定运行 ZERO、BASE、ADVERSE 三个预先声明场景，并完整覆盖 DEV、
Validation、OOS。每个 split/scenario 依次运行 Benchmark 和 Strategy，总计 18 次。
系统不扫描更多费率、不寻找 break-even cost，也不选择结果更漂亮的场景。

## Fairness

同一个 split/scenario 内 Benchmark 与 Strategy 使用完全相同的 Snapshot、初始现金、
非时间配置和 `ExecutionCostConfig`。StrategyVersion、Runtime 与参数哈希在 18 次运行
中固定，运行之间不共享 Portfolio 或 Runtime 可变状态。

## Research Integrity

结果只展示回报、结束权益、turnover、手续费、滑点和总执行成本等事实，不输出
“robust”“profitable”或自动投资结论。BASE/ADVERSE 表现变差不会触发自动调参、
自动批准或自动拒绝；任何策略行为修改都需要新 StrategyVersion 和新实验。

## No Market Claim

测试中的 BASE（0.1% commission、5 bps slippage）和 ADVERSE（0.2%、20 bps）
仅是 synthetic engineering assumptions，不是中国 A 股、美国股票或任何市场的真实
收费标准或预测。实际研究必须显式声明适合其目的的假设并由人类审阅。

## Limitations

当前模型不包含真实交易所或券商费用、税费、bid/ask order book、spread 模型、
非线性 market impact、流动性、成交量约束、partial fills、期货/期权/外汇费用、
融资、杠杆或做空。它不连接网络、Broker、paper trading 或 live execution。
