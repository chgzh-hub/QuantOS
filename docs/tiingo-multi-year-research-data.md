# Tiingo Multi-Year Real-Market Research Data

## Purpose

M1-08A/B 为 QuantOS 增加第二个只读历史行情 Provider，并固定验证
SPY/ARCX、1d、raw/NONE、`[2022-01-01, 2025-01-01)`。本阶段只建立可审计的
多年数据、Corporate Action、资格判定与不可变 Snapshot，不执行策略或计算绩效。

## Why Tiingo

Alpha Vantage 已在 M1-07 完成短区间真实链路验证，并继续作为
secondary/reference Provider。其免费服务不适合作为本阶段稳定的多年完整历史来源；
QuantOS 不购买 Premium，也不通过改范围或换标的规避限制。Tiingo 被选为本地个人研究
的主要多年历史来源，不代表供应商背书，也不主张数据再分发权。

## Multi-provider Architecture

Alpha Vantage 与 Tiingo 都位于 `quantos/data/adapters/` 的只读边界后。
Provider 字段、认证和网络请求不得进入 Strategy、Backtest、Domain 或 Snapshot
Provider。两者都必须输出公共 Raw/Domain 契约，并经过相同的 Normalizer、Quality、
Instrument Master、Calendar、DataHub 与 Snapshot 边界。

## Raw vs Adjusted

Tiingo 日线响应同时提供 raw 和 adjusted 字段。QuantOS 的
`AdjustmentType.NONE` Bar 只映射 `open/high/low/close/volume`；`adjOpen`、
`adjHigh`、`adjLow`、`adjClose`、`adjVolume` 仅用于 schema 完整性检查，
绝不写成 raw Bar，也不在本阶段生成复权 Bar。

价格与数量在 Provider 边界稳定为字符串，再由现有 Normalizer 转换为 Decimal。
volume 表示 shares，必须为非负整数。

## Corporate Actions

`divCash` 映射为独立的 `CASH_DIVIDEND` fact；`splitFactor` 不等于 1 时映射为
`SPLIT` 或 `REVERSE_SPLIT`，比例保存为 `factor / 1`。Action 有稳定 UUID、
独立 content hash、严格质量检查和 revision conflict 检查，不混入 raw OHLCV。

固定范围实际保存 12 条现金分红、0 条拆股。最多只能将这些结果视为数据事实，不能
推导策略结论。

## Calendar

SPY 使用明确的 ARCX/NYSE 发布日历。2022、2023、2024 分别固定 251、250、252
个 regular sessions；节假日显式排除，收盘时间使用 `America/New_York` 处理 DST，
并保留 6 个发布的 13:00 ET early closes。系统不以 weekday 猜交易日，不填补缺失 Bar。

## Persistence and Idempotency

live 数据先在临时 DataHub 完成 schema、Decimal、OHLCV、Calendar、Instrument、
coverage 与 action 质量门禁。全部 753 个 session 匹配后，才通过现有原子 component
store 写入 Bars、Calendar 与 Corporate Actions。相同请求重导写入 0 条并跳过全部
既有事实；不同历史事实触发 conflict，绝不覆盖。

真实 Parquet 与 Snapshot 仅保存在本地 `data/parquet`，受 Git ignore，不归档完整
Provider JSON，不写 credential。

## Archival Snapshot vs Research Eligibility

archival Snapshot 表示指定 scope 的 Bars、Calendar、Instrument 与 Corporate Action
components 已完整冻结并可离线重载。Research eligibility 是独立的经济完整性门禁。
Snapshot 能成功归档，并不表示允许多年策略评价。

本次两个 Snapshot UUID 不同，但相同 scope/content 得到相同 snapshot hash。离线
`SnapshotDataProvider` 读取 753 Bars；Corporate Action 也从 Snapshot 锁定的
component 读取，不访问 Provider 或 current manifest。

## Current Limitation

当前 Portfolio Accounting 尚未实现 dividend cashflow 或 split position
transformation。由于固定区间存在分红，资格状态必须为
`blocked_corporate_actions`。在 Corporate-Action Portfolio Accounting 完成前，
不得把该 Snapshot 用于经济完整的多年策略评价、OOS、Walk-Forward 或 Sensitivity。

## No Strategy Evaluation

M1-08A/B 未运行 Benchmark、Trend、OOS、Walk-Forward、Sensitivity 或 Cost Stress，
未计算 CAGR、Sharpe、Drawdown、年化收益或任何选优指标。Provider、Instrument、
范围和研究参数不得在观察策略表现后更改。

## Reviewed Primary Sources

- Tiingo End-of-Day API documentation:
  https://www.tiingo.com/documentation/end-of-day
- Tiingo split semantics:
  https://www.tiingo.com/documentation/corporate-actions/splits
- NYSE yearly trading calendars for 2022, 2023 and 2024:
  https://www.nyse.com/markets/hours-calendars
