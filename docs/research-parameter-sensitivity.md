# Parameter Sensitivity、Neighborhood Robustness 与 Anti-Optimization

## Why Parameter Sensitivity

单个固定参数点可能因噪声、偶然区间或 synthetic artifact 表现突出。M1-05 在实验前
声明一个很小的局部邻域，完整展示相邻参数在多个固定时间窗口中的行为差异。它只提供
可审计事实，不把差异解释成策略有效性或未来收益。

## Sensitivity vs Optimization

Parameter sensitivity 从研究者预先选择的 baseline 出发，只运行少量预声明邻点并报告
全部结果。Parameter optimization 会在较大空间反复尝试并按表现选择参数。后者以及
grid/random/Bayesian search、参数评分、排序和自动选择均不属于本阶段。

## OAT

实验采用 One Parameter At A Time。唯一允许变化的是 `sma_period`；`quantity=1`，
其余 StrategySpecification 行为、Runtime、代码、数据、窗口、Benchmark 与成本保持
一致。这样逐窗口差异才能明确归因于一个声明的参数变化。

## Neighborhood

第一版固定三个点并保持语义顺序：LOWER=4、BASELINE=5、UPPER=6。整数点满足严格
递增和对称距离。Plan 是 frozen domain model，其 hash 包含参数名、三个值及 spec
hash、Walk-Forward plan hash、cost hash 和 semantics version 1。

## Governance

4、5、6 各自对应显式创建的 TESTING StrategyVersion 和 StrategySpecification，属于
同一 Strategy。三个版本必须使用相同 Runtime ID/version、代码 hash 和 Git commit，
且只有 `sma_period` 的规范化值及其衍生 hash 可以不同。服务不自动创建或修改治理版本。

## Same Research Environment

M1-05 复用 M1-04 的 Base Snapshot 和四个 Walk-Forward windows，以及 M1-03 的 BASE
synthetic 成本场景。每个窗口使用同一个 child Snapshot、BacktestConfig 和 Benchmark。
运行顺序固定为 Benchmark、LOWER、BASELINE、UPPER；Benchmark 只持久化一次，三个
Strategy Run 都引用该只读结果。

所有 Run 都创建独立 Strategy、Portfolio、Orders、History 和 Execution 状态。历史
只来自冻结 Snapshot，遵守 point-in-time 和 next-bar execution；commission/slippage
通过相同 execution/accounting 路径只应用一次。

## No Best Parameter

结果按固定语义顺序保存每个窗口的原始 return、drawdown、Sharpe、turnover、execution
cost，相对 Benchmark 的比较以及 LOWER/UPPER 相对 BASELINE 的 delta。Summary 仅保存
事实计数和最大绝对偏差，不生成赢家、排名、推荐、评分、稳定性标签或自动重调。

## Parameter Fragility

邻点明显恶化、baseline 较差或非 baseline 较好的结果都必须保留。系统不做曲线拟合、
插值或 statistical smoothing；只有人类可以结合完整研究限制阅读这些离散事实。

## Revision Rule

查看结果后若要改变 baseline、添加参数值或移动邻域，必须创建新的 governed
StrategyVersion/StrategySpecification、新 immutable ParameterSensitivityPlan 和新
experiment。已完成计划不能修改，原始不利证据不能删除。

## Relationships

M1-02 提供 chronological split、冻结 Base/child Snapshot 与 OOS 纪律；M1-03 提供进入
行为身份的成本/滑点假设；M1-04 提供不可变、独立状态的多时间窗口。M1-05 复用这些
约束，在时间窗口 × 单参数邻域上增加事实报告，不取代任何既有验证。

## Limitations

- 数据仅为 synthetic。
- 只检查一个参数和三个局部点。
- 窗口和成本均预先固定。
- 不做优化、统计显著性检验、置信区间或成功概率。
- 不提供真实市场结论或投资建议。
- 不保证未来表现。
- 不具备模拟盘、实盘、Broker、网络行情或自动治理能力。
