+# Walk-Forward Temporal Robustness
+
+## Purpose
+
+单个固定 OOS 区间可能恰好落在对某种规则有利或不利的时期。M1-04 把同一套受治理
+规则放在多个时间位置独立评价，以完整展示时间阶段差异；它不替代单次 OOS 协议。
+
+## Not Optimization
+
+这不是 Walk-Forward Optimization。计划创建前固定 StrategyVersion、Runtime
+version、parameter hash、Benchmark version、Backtest settings 和一个成本场景。
+窗口之间没有参数搜索、重新拟合、自动调参、最佳版本选择或治理状态变更。
+
+## Window
+
+每个 `WalkForwardWindow` 由明确的 `context_start`、`evaluation_start` 和
+`evaluation_end` 构成，采用左闭右开区间。边界由调用者在实验前显式声明；系统不会
+根据价格走势自动寻找有利区间。第一版采用 rolling context，不提供 expanding 类型
+或自动 Calendar/window generator。
+
+## Independent State
+
+每个窗口从相同 initial cash 和零持仓开始，并重新创建 Strategy、Benchmark、
+Portfolio、Orders、HistoryBuffer、ExecutionSimulator 和成本模型实例。evaluation
+时间连续不表示 Portfolio 连续，前一窗口的持仓、订单或运行状态不会带入下一窗口。
+
+## Historical Context
+
+Context 只提供 evaluation 开始前的冻结市场历史，用于 warmup、point-in-time history
+和 indicators。Context 不触发 strategy callback、signal、order 或 trade，也不产生
+Portfolio PnL、equity point 或 performance metrics。每个 Instrument 的实际 Context
+Bar 数不足计划要求时，实验 fail closed，不回退到 Current DataHub。
+
+## Chronological Windows
+
+Evaluation windows 按 ordinal 1、2、3……严格向前，互不重叠且不允许 gap：前一窗口
+的 `evaluation_end` 必须等于后一窗口的 `evaluation_start`。Context 可以与此前的
+evaluation 市场数据重叠，但只能作为历史数据使用。所有范围必须位于同一个 Base
+Snapshot scope 内。
+
+## Same Strategy
+
+全实验只有一个 StrategyVersion 和一个 Benchmark version。每次真实 governed Run
+完成后，服务核对双方 Runtime ID/version 与 parameter hash；任一窗口发生漂移即停止，
+后续窗口不运行，已完成的 Backtest Runs 保留。
+
+## Same Cost
+
+计划只接受一个预先声明的 `ResearchCostScenario`，并在每个窗口的 Benchmark 和
+Strategy 使用同一 `ExecutionCostConfig` 与 cost hash。测试中的 BASE 费率只是
+synthetic engineering assumption，不代表现实市场费率，也不会根据结果重新选择。
+
+## Negative Evidence
+
+结果按原顺序保存全部窗口，包括负收益或 Strategy 跑输 Benchmark 的窗口。系统不只
+展示最佳、最后或正收益窗口，也禁止选择性省略不利证据。
+
+## No Robustness Score
+
+`TemporalRobustnessSummary` 保存逐窗口收益、回撤、Sharpe、换手率、成本和简单事实
+计数。它没有 robustness score、grade、rank、pass/fail 或概率结论，不触发自动批准
+或拒绝。短 synthetic 窗口的 CAGR/Sharpe 可能非常极端，只用于验证框架计算链路。
+
+## Relationship
+
+M1-02 是一个固定 DEV/Validation/OOS chronological protocol；M1-04 是多个时间位置
+上的固定参数 OOS-like evaluation，两者互补，M1-04 不替代 M1-02。M1-03 检查成本
+敏感性，M1-04 检查时间稳定性；系统不会把二者合并成综合评分。
+
+## Research Revision
+
+研究者查看窗口结果后若修改策略参数，必须创建新 StrategyVersion 和新
+WalkForwardExperiment。查看结果后为改善表现而改变窗口边界会造成 selection bias，
+必须创建新 WalkForwardPlan 与新实验，并保留原结果。
+
+## Limitations
+
+当前只使用 synthetic data、固定参数和固定成本场景；没有优化、统计显著性检验、
+概率判断或真实市场结论。结果不构成投资建议，不承诺未来表现，也不具备模拟盘、
+实盘、Broker、网络行情或交易能力。
