# Real-Market Research Data Foundation
## Purpose
M1-06 只验证外部历史行情能够安全进入既有研究链路。它不评价策略、不承诺收益，也不提供 Broker、下单、模拟盘或实盘能力。
## Provider
第一版只实现 Alpha Vantage 的只读 `TIME_SERIES_DAILY` raw 日线接口。选择单一 Provider 是为了固定语义和测试边界；当前预声明对象只有美国 NYSE Arca 的 `SPY` ETF，选择理由是身份明确且适合验证现有 long-only 机制，不是依据历史收益筛选。
实际网络访问需要从环境变量 `QUANTOS_ALPHA_VANTAGE_API_KEY` 读取凭据。凭据缺失时 Adapter fail closed。默认单元和集成测试使用固定 Provider-shaped fixture，不访问公网，也不得称为真实公网 E2E。
## Adapter Boundary
链路固定为 `Alpha Vantage -> AlphaVantageDailyRecord -> RawBarRecord -> BarNormalizer -> BarQualityValidator -> InstrumentReferenceService -> IngestionService -> LocalBarStore -> DatasetSnapshot -> SnapshotDataProvider`。
Provider-specific 请求、字段名和 schema 只存在于 `quantos/data/adapters/alpha_vantage.py`。Strategy、Backtest 和 Domain 不导入 Provider SDK、不访问网络，也不接收凭据。Adapter 使用一次有界超时请求，不做无限重试、调度器或网页抓取。
## Instrument Mapping
`ProviderInstrumentMapping` 冻结 QuantOS `InstrumentKey(symbol="SPY", exchange="ARCX")`、Instrument UUID、Provider symbol、时区、币种、资产类型、lot/tick size 与单位。映射缺失或 PostgreSQL Instrument Master 任一事实不一致时，在网络调用前拒绝；不会从 symbol 猜 exchange。
## Decimal Conversion
Provider 数值先进入受控 raw model。字符串保持原值；Provider float 边界使用稳定的 `str(value)`，随后既有 normalizer 通过 `Decimal(str(value))` 语义创建 Domain Bar。Domain 价格、数量和指标不使用 float。
## Timezone
Provider 声明 `US/Eastern`，映射声明交易所时区 `America/New_York`。日线日期必须命中明确 `TradingSession`，Bar timestamp 使用该 session 的正式 close，并转换为 timezone-aware UTC。测试覆盖纽约冬令时 21:00 UTC 与夏令时 20:00 UTC。
## Calendar
交易日来自已导入并带 source 的 `LocalTradingCalendarStore` reference。系统不以 weekday 推测交易日；fixture 明确排除周末及 2024-01-15 Martin Luther King Jr. Day。Provider 返回没有对应 session 的日期会 fail closed。
## Adjustment
第一版只允许 Provider raw OHLCV 与 `AdjustmentType.NONE`。不导入 corporate action，不接收 adjusted close，不执行第二次复权。长期股票研究若涉及 split/dividend，当前 raw price 且无持仓 corporate-action transformation 的能力不足以支持现实结论。
## Quality
复用 M0-13 `BarNormalizer`、现有 `BarQualityValidator`、Instrument Master 校验和 `LocalBarStore` 原子写入。检查明确 identity、timezone-aware session close、有限 Decimal OHLC、OHLC 关系、非负 volume、重复身份和存储冲突。空响应必失败；少量缺失 session 只生成事实报告，不自动评级。
## Immutable Snapshot
真实市场研究与 synthetic research 使用完全相同的 `DatasetSnapshotBuilder`。Snapshot 冻结 scope、Instrument、Calendar、Bar component 与内容 hash，并且只由 `SnapshotDataProvider` 提供给 Backtest。Provider 或 current DataHub 后续变化不能改变旧 Snapshot。
## Research Smoke
M1-06 仅运行固定 `BuyAndHoldBenchmark` 与 `SimpleTrendFilterResearch(sma_period=5)` smoke。两者共享同一 Snapshot、NEXT_BAR_CLOSE、初始资金与 M1-03 BASE synthetic cost（比例手续费 0.001、滑点 5 bps）。结果只证明链路运行，不构成策略评价。
## No Selection Bias
Instrument、范围、StrategyVersion 和参数必须在导入与运行前声明。不得看结果后更换标的、调参、隐藏不利结果或把本阶段扩展为全市场扫描。
## Costs
手续费 0.001 与滑点 5 bps 是确定性研究假设，不是 Alpha Vantage 或任何实际 Broker 的收费。费用通过既有模拟执行与会计路径应用，分析阶段不重复扣除。
## Development Usage
显式开发导入应由调用者准备权威 Instrument Master 与 Trading Calendar，设置环境变量后使用 `AlphaVantageDailyAdapter.from_environment(...)` 和 `RealMarketDataImportService.import_dataset(...)`。只有明确调用时才写项目 `data/parquet`；测试始终使用 `tmp_path`。
不要把 API key 写进命令、`.env`、日志、异常或 Git。不要打印 URL 或完整 Provider payload。真实 Parquet、Snapshot 和外部测试产物受 `.gitignore` 保护。
## Live Verification
M1-07 已使用 Alpha Vantage `TIME_SERIES_DAILY` 对固定范围 `[2026-08-03T00:00:00Z, 2026-09-01T00:00:00Z)` 完成 SPY/ARCX 公网验证。请求使用 `outputsize=compact` 和有界 timeout；真实响应符合 Meta Data 与 Time Series (Daily) 契约，包含 trading date、raw open/high/low/close 和 volume。Adapter 只映射 raw 五字段，不接收 adjusted close、dividend 或 split 字段。
安全验证入口为 `uv run python -m scripts.verify_alpha_vantage_research`。它没有全市场、全历史或动态日期参数，并在失败时只输出安全 error type。
## Credential Safety
凭据只从 `QUANTOS_ALPHA_VANTAGE_API_KEY` 环境变量读取。验证脚本没有 key 参数，不写 `.env`、receipt、artifact 或 Git。HTTP、content-type、JSON、Provider availability 和 injected transport 异常均转换为不含完整 URL 的安全错误；日志只记录 source、Instrument、范围、计数、ingestion ID 和 error type。
## First Persistent Dataset
第一份持久化真实数据固定为 SPY/ARCX、1d、raw/NONE，共 21 个 2026-08 ARCX sessions。首次导入写入 21 Bars，重复导入写入 0、跳过 21；coverage 为 21/21、无 missing、duplicate 或 invalid。Bar 文件和 reference Calendar 只保存在本地 `data/parquet`，不进入 Git，也不主张数据重新分发权。
Calendar 使用 21 个显式 session，source 为 `research-static:NYSE-2026-published-holiday-schedule-reviewed-v1`，不是 weekday generator。该月为纽约夏令时，每根日线 timestamp 均等于 16:00 America/New_York，即 20:00 UTC。
## First Real Snapshot
持久化 Snapshot ID 为 `ab318ad8-f0b5-4404-98e0-b1b77904b927`，content hash 为 `e3d5938c0811306e8f482bf855162d0b0e24af900f3e3691573cdc023dd1c558`。它冻结一个 Alpha Vantage Bar component、一个 ARCX Calendar component 和 SPY Instrument fingerprint，scope 为上述固定区间、1d、Adjustment.NONE。
## Offline Reproducibility
Snapshot 创建后由新的 `DatasetSnapshotStore` 从磁盘重新加载并验证，再由 `SnapshotDataProvider` 离线查询 21 Bars。Research composition 不注入 Alpha Vantage Adapter；两轮相同 Benchmark/Trend 的 input、result 和 metrics hash 分别一致，run IDs 分离。
## Smoke Research
真实 Snapshot 仅运行固定 `BuyAndHoldBenchmark(quantity=1)` 与 `SimpleTrendFilterResearch(sma_period=5, quantity=1)`。两者共享 10000 USD、NEXT_BAR_CLOSE、commission 0.001、slippage 5 bps、raw/NONE。结果只验证数据链路，不形成盈利、优劣、批准或投资建议。
## Persistent Research Facts
开发 PostgreSQL 保留 4 个真实 smoke Backtest Runs、4 个 Metrics 和 8 个 Artifact metadata/file facts，用于确定性审计。Signal、OrderIntent、RiskDecision、Order、Trade、Position 和 PortfolioSnapshot 生产事实表增量全部为 0。
## Limitations
当前只有一个 Provider、一个预声明 ETF、一个市场、raw 日线和小规模研究边界。Calendar 为受控静态验证范围，不是自动更新服务。没有完整 corporate-action 持仓处理、优化、真实 OOS/Walk-Forward/Sensitivity 矩阵、实时行情、Broker、模拟盘或实盘。Synthetic cost 不是实际费用；历史指标不保证未来表现。
