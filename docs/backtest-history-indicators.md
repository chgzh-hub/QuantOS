# Backtest Point-in-Time History and Indicators

M0-20 为回测策略提供受控历史窗口和最小指标基础。它不是投资策略，不增加实盘、模拟盘、券商或 HTTP 交易能力。

## Point-in-Time History

当 BacktestClock.current_time 等于 T 时，策略只能访问已经由 Engine 宣布可见且 timestamp 小于或等于 T 的 Bar。可见性由模拟市场时间决定，不使用墙上时钟。数据链路固定为：

    Dataset Snapshot
      -> SnapshotDataProvider
      -> BacktestDataFeed
      -> HistoryBuffer
      -> BacktestHistory
      -> Strategy Context

HistoryBuffer 是 Engine 内部的追加式可变组件，以 InstrumentKey + Timeframe 隔离数据。Strategy 只得到 BacktestHistory 只读 facade，返回冻结 tuple；它不能取得内部 list、DataFeed 或 Provider。

## No Direct Provider

固定 Snapshot 只能保证数据集可复现，不能自动阻止策略查询 Snapshot 中的未来部分。因此 Strategy Context 不暴露 DataProvider 或 SnapshotDataProvider，历史 API 也不接受调用者提供的 start、end 或 current_time。策略只能按回看条数读取 Engine 已推进到当前时点的数据。

## Timestamp Batch

同一 timestamp 的全部证券 Bar 构成一个 TimestampBatch，批内按 exchange、symbol 稳定排序。Engine 在该时点执行顺序为：

1. 时钟推进到 T。
2. 为 T 的全部 Bar 执行早于 T 创建的 pending orders，并应用 Trades。
3. 用 T 的全部 Bar 更新 Portfolio marks。
4. 将整个 T batch 一次性加入 HistoryBuffer。
5. 按稳定顺序执行每个 Bar 的 Strategy callback、Risk 与新 Order 创建。
6. 记录唯一一个 T EquityPoint。

因此 A@T callback 可以看到 B@T。这是 bar-close 的同时可见语义，不是前视；任何 callback 都看不到 B@T+1。T callback 产生的新 Intent 已错过 T 的 execution 阶段，仍只能在 timestamp 大于 T 的下一根 eligible Bar 成交。

## Lookback

history.bars 接受明确 InstrumentKey 和正整数 lookback=N，返回当前配置 timeframe 下最近最多 N 根已观察 Bar，结果按时间升序。

窗口以实际 Bar 数计数，不以自然日或 Trading Session 数计数。停牌、缺失 Bar、周末和其他 calendar gap 不会被自动填充，也不进行 forward fill。

history.count 返回当前已可见的实际 Bar 数，不扫描 Snapshot 的未来部分。当前仅支持 BacktestConfig 的单一 timeframe；请求其他 symbol、exchange 或 timeframe 会 fail closed。

## include_current

默认 include_current=true，窗口可以包含 timestamp 等于当前 T 的 Bar。设置为 false 时只返回 timestamp 小于 T 的最近 N 根 Bar。

## Warmup

如果 Dataset Snapshot 的 scope start 早于 BacktestConfig.start，二者之间满足 timestamp 小于 config.start 的 Bar 会以相同 adjustment 口径加载到 HistoryBuffer。它们只用于预热：

- 不调用 Strategy callback；
- 不产生 Signal、Intent、RiskDecision、Order 或 Trade；
- 不改变 cash、position 或 Portfolio marks；
- 不产生 EquityPoint 或性能观察。

on_start 和 on_finish 均不允许读取 History 或 Indicator。到第一根可交易 Bar 的 on_bar 时，策略才可以读取预热历史以及当前完整 batch。Snapshot 内历史不足时 Indicator 保持 not ready；系统绝不回退到 Current DataHub 获取更早数据。

## Indicator Ready

IndicatorResult 是冻结对象，包含 name、可选 Decimal value、ready、required_periods、available_periods、当前模拟时间 timestamp 和实现 version。

历史少于完整窗口时：

    ready = false
    value = None

系统不会缩短 requested period、填零或 forward fill。当前实现版本为 INDICATOR_VERSION = 1。指标中间值不单独进入 result hash；策略因指标产生的 Signal 或 Intent 会自然改变执行结果。算法代码变化由 Git commit 与策略代码环境承担可复现追踪，本阶段不新增 runtime hash。

## Strategy Indicators

IndicatorService 只依赖 BacktestHistory，用于 Strategy callback 内的 point-in-time 决策。全部价格和计算使用 Decimal、50 位局部精度，不修改全局 Decimal context，不经过 float，也不按 instrument tick size 自动舍入。

第一版 close-based 指标为 SMA、EMA、rolling population standard deviation 和 period return；rolling high/low 分别读取 Bar.high 与 Bar.low。

## SMA

周期 N 需要完整 N 根 Bar，使用最后 N 个 close：

    SMA_N = sum(close[-N:]) / Decimal(N)

不做 quantize 或 float 转换。

## EMA

周期 N 至少需要 N 根 Bar。最早 N 个可见 close 的 SMA 作为 seed，之后使用全部可见历史递推：

    alpha = Decimal(2) / Decimal(N + 1)
    EMA_t = alpha * close_t + (Decimal(1) - alpha) * EMA_(t-1)

每次从完整可见历史确定性重算，不使用隐式缓存或 Redis。

## Rolling Std

rolling_std 使用最后 N 个 close 的总体标准差（population standard deviation，ddof=0）：

    mean = sum(x) / N
    variance = sum((x - mean)^2) / N
    std = Decimal.sqrt(variance)

它只是 Strategy 窗口统计，不是年化波动率，也不是 Sharpe 指标。

## Rolling High / Low

rolling_high 返回完整 N-Bar 窗口中 Bar.high 的最大值；rolling_low 返回 Bar.low 的最小值。两者历史不足时均不 ready。

## Period Return

N-period return 需要 N+1 根 close：

    return_N = current_close / close_N_bars_ago - Decimal(1)

simple_returns 对相邻正 Decimal 价格使用同一公式；少于两个价格返回空 tuple，非正价格抛出明确 IndicatorError。

## No Calendar Fill

所有窗口基于实际观察到的 Bar。Calendar 只描述 session，不会触发创建缺失 Bar。对于日线、分钟线或多 session 数据，计数始终按实际 timestamp 顺序进行。

## Adjustment

History 保存 BacktestDataFeed 从绑定 Snapshot Provider 实际得到的 Bar。FORWARD/BACKWARD 调整已经由 Provider 明确完成，Indicator 不再应用 Factor；NONE 则使用未复权 Bar。同一 run 不允许混合 adjustment。

## Performance Analytics

Strategy Indicators 在回测运行中使用可见市场历史产生策略输入。M0-19 的 Performance Analytics 在执行后使用 Equity Curve、Trades 和 Realized PnL 计算 CAGR、Sharpe、Drawdown 等结果。两个 service 的输入、时点和用途不同，不能混用。

## Error Safety

History 的重复 identity、倒序、未来数据、scope/timeframe 越界和非法 lookback 会抛出明确的 backtest error。非法指标 period 会抛出 InvalidIndicatorPeriodError；not-ready 不是错误。错误信息不包含绝对路径、DSN、Secret 或策略源代码。

## Current Limitations

- 单一 timeframe；
- 不 resample，不支持 multi-timeframe；
- 不实现 time-based/calendar-day indicator；
- 不使用 pandas、polars、NumPy、TA-Lib 或 pandas-ta；
- 不持久化 History 或 Indicator，不新增 cache、EventBus 或 API；
- 不包含真实 Strategy、参数优化、模拟盘、实盘或 Broker。
