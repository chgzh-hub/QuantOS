# Research Dataset Split 与 Out-of-Sample Validation

## Why Split

在同一段历史数据上反复查看结果、修改规则或参数，会引入 data snooping、
selection bias 和 overfitting。M1-02 把一份冻结数据按时间切成 Development、
Validation 和 Out-of-Sample（OOS），并把切分方案纳入可复现身份。本机制约束研究
过程，但不证明策略有效。

## Development

Development 用于建立假设、验证实现逻辑和确认受治理 Runtime 可以完成回测。
Development 的表现不能代表独立验证结果。

## Validation

Validation 用于检查固定假设在另一段较晚数据上的行为是否一致。它不是无限次修改
策略的反馈循环。研究者一旦根据 Validation 结果改变行为，应创建新的受治理版本和
新的实验，并如实记录已有数据暴露。

## Out-of-Sample

OOS 是研究方案固定后的最终独立检查，也是三段结果中最重要的结果。这里的
“unseen”表示该区间没有被用于设计规则或调整参数；运行时仍可按 point-in-time
规则看到当前及过去的 OOS Bar。系统始终按 Development、Validation、OOS 的顺序
完整展示结果，不挑选最好区间，也不计算综合策略评分。

Development 表现好而 OOS 表现差，是重要的失败信号。即使 OOS 表现好，也不能据此
保证未来收益。

## Chronological

时间序列必须按时间顺序切分，禁止随机 shuffle 或普通随机 train/test split。
M1-02 要求三个区间连续、互不重叠，统一使用左闭右开边界：
`start <= timestamp < end`。普通 K-fold、walk-forward 和 purged validation 均不在
本阶段范围。

## Immutable Plan

`ResearchDatasetPlan` 冻结 Base Snapshot ID/hash、三个边界和 `warmup_bars`。
`plan_hash` 只由这些行为输入规范化计算，不受 plan ID、名称或创建时间影响。修改
边界或 warmup 会产生不同 hash；已有 Plan 不可原地修改。

切分点本身也可能产生选择偏差，例如根据已经看到的走势挑选 OOS 起点。不可变、
可审计的 Plan 只能固定并揭示选择，不能消除所有研究偏差。

## Warmup

每个 split 的 child Snapshot 可以从 Base Snapshot 包含评价开始前最近 N 根历史 Bar，
用于初始化指标。`WarmupRangeResolver` 对每个 Instrument 从 Base Snapshot 查找 N 根，
多证券取能覆盖所有证券的最早时间；任何证券不足都会 fail closed。

Warmup 只进入 `HistoryBuffer`：不触发策略 callback，不产生 Signal、OrderIntent、
Order、Trade、Portfolio 变化或 EquityPoint，也不计入 Metrics。正式回测配置仍从
`evaluation_start` 开始。

## Independent Runs

每个 split 都创建全新的 Benchmark 与 Strategy 回测运行，使用相同初始现金、零持仓、
全新 Portfolio、全新 Runtime 实例及独立 artifacts。前一段的策略状态、信号、订单、
成交、持仓、净值和指标均不会传给后一段；唯一允许跨边界出现的是冻结 Base Snapshot
中的历史市场数据 warmup。

## Fixed Strategy

一次 `ResearchValidationExperiment` 的三个 split 必须使用同一个 StrategyVersion、
Runtime ID/version 和 parameter hash。Benchmark 也必须固定同一个受治理版本及参数。
timeframe、adjustment、initial cash、currency、execution mode 和 seed 除时间边界外完全
相同。任何 provenance 变化都会被视为协议错误并停止后续阶段。

## No OOS Tuning

Service 只执行固定实验，不搜索或修改参数，不创建 StrategyVersion，也不改变审批状态。
如果研究者看过 Validation 或 OOS 后修改策略规则、参数或 Runtime version，必须创建
新的 StrategyVersion 和新的 ResearchValidationExperiment。原区间已经暴露，不能继续
称为严格 unseen OOS；新实验应通过 `parent_experiment_id` 保留迭代关系。

## Benchmark

每个 split 都通过正常 BacktestEngine、Risk、NEXT_BAR_CLOSE Execution、Accounting、
Metrics 和 Persistence 路径独立运行固定 Benchmark。同一 split 内 Strategy 与
Benchmark 使用同一个 child Snapshot、评价范围、初始现金和执行假设，不使用首尾价格
捷径。

## No Guarantee

所有输出只是历史模拟事实。系统不会自动输出 `valid`、`profitable` 或 `approved`，
不会自动批准策略。人工解释必须同时查看三段结果，特别是 OOS，并保留所有模拟限制。
历史 OOS 表现不代表或保证未来收益。

## Limitations

M1-02 只使用 75 根人工合成日 Bar 和一组固定参数来验证工程机制。当前模拟仍是
long-only、cash-only、无杠杆、fee-free、无 slippage；没有参数优化、随机切分、
walk-forward、普通 K-fold、purged CV、Monte Carlo 或真实市场数据。短 split 的 CAGR、
波动率和 Sharpe 年化结果可能非常不稳定，只用于验证计算和隔离链路。
