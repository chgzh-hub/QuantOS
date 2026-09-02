# Market Data Contracts

M0-11 建立统一的市场数据访问契约、显式交易日历和纯 Python 数据质量骨架。本阶段没有连接、模拟或伪装任何真实行情供应商，也没有下载真实证券行情。

## DataProvider

`DataProvider` 是 Strategy、未来 Backtest 与数据基础设施之间唯一的标准访问边界。接口全部是 async：

- `get_bars(HistoricalBarsRequest) -> BarsResult`
- `get_latest_ticks(LatestTickRequest) -> TicksResult`
- `get_trading_calendar(TradingCalendarRequest) -> TradingCalendarResult`
- `get_instrument(symbol, exchange) -> Instrument | None`

接口不会暴露 HTTP client、数据库 session、外部 SDK 对象或供应商特有字典。Strategy 永远不得直接依赖供应商 SDK。

未来任何外部数据必须遵循：

```text
External Raw Data
  ↓
Provider Adapter
  ↓
Normalization
  ↓
QuantOS Domain Model
  ↓
Quality Validation
  ↓
Storage / Strategy / Backtest
```

禁止 `External SDK dict → Strategy`。

## HistoricalBarsRequest

请求包含 symbols、start、end、timeframe、可选 exchange、adjustment 和 limit。symbols 会去除首尾空白且不能为空；exchange 会去除空白并转为大写，但不会根据 symbol 猜测市场或自动添加后缀。

所有 datetime 必须 timezone-aware，进入模型后统一转换为 UTC。Bar 查询使用固定的左闭右开边界：

```text
start <= timestamp < end
```

`AdjustmentType` 只表达 NONE、FORWARD、BACKWARD 请求语义。本阶段不实现复权算法；MemoryDataProvider 会明确拒绝非 NONE 请求，不会静默返回未复权数据冒充复权结果。

## 标准结果

BarsResult 与 TicksResult 包含不可变 tuple、DataSourceInfo、requested_at、received_at 和 warnings。TradingCalendarResult 同样使用不可变 sessions tuple。结果只包含 QuantOS 的 Bar、Tick、Instrument 和 TradingSession，不包含供应商原始字段。

## MemoryDataProvider

MemoryDataProvider 是本阶段唯一实现，只用于测试与本地开发：

- 不联网；
- 不依赖 PostgreSQL；
- 不依赖 Redis；
- 不修改调用者传入的 frozen 对象；
- Bar 按 symbol、左闭右开时间、timeframe 和可选 exchange 过滤，并按 symbol、timestamp、exchange 稳定排序；
- Tick 对每个请求 symbol 返回不晚于请求时刻的最新已提供记录；缺失 symbol 不伪造数据；
- Calendar 只返回明确传入且符合 exchange 与日期范围的 session。

MemoryDataProvider 不会 forward fill、不补 Bar、不生成 Tick，也不会从周一到周五推测交易日。

## Trading Calendar

TradingSession 使用显式 exchange、trading_date、timezone-aware open_time 与 close_time，并要求 open_time < close_time。

TradingCalendarRequest 的日期范围是闭区间：

```text
start_date <= trading_date <= end_date
```

日历只能来自明确数据。工作日不一定是交易日，停牌、节假日和特殊休市不能通过 weekday 猜测。M0-14 已允许同一 trading date 存储多个明确、互不重叠的命名 session，但仍不推断午休、半日市、夜盘跨日或真实交易所规则。

## Data Quality

BarQualityValidator 不依赖 pandas，并保留原始输入顺序以发现 NON_MONOTONIC_TIME。它检查：

- 相同 symbol、exchange、timeframe、timestamp 的重复 Bar；
- 同一 symbol、exchange、timeframe 序列的非严格递增时间；
- timezone、OHLC、volume 和空 symbol 的防御性有效性；
- 调用方明确提供 expected sessions 时的日频缺失。

没有 expected sessions 时绝不推断 MISSING_DATA。即使存在 expected sessions，也不会自动修复、forward fill 或生成记录。Missing issue 不会把不存在的记录计入 total_records；valid_records 只计算已提供记录中没有 ERROR 的数量。

InstrumentQualityValidator 检查重复 symbol + exchange，并防御性复核 lot_size 与 tick_size 为正数。

DataQualityReport 只要包含 ERROR 就必须 `is_valid == false`。DataQualityIssue 使用 UUID、明确 enum、可选 symbol/timestamp/field_name 和受控 message，不包含任意 metadata 或 Secret。

## Raw 与 Normalized 数据

未来 Adapter 负责把供应商原始字段、时间、代码与精度转换为 QuantOS 领域对象。原始响应不能穿过 Adapter 边界进入 Strategy。敏感供应商响应也不能直接放入 DataProviderError。

`quantos/data/` 是 Python 数据访问代码；仓库根目录的 `data/raw`、`data/clean`、`data/parquet` 是未来本地数据文件位置，两者职责不同。

## 当前尚未实现

- 真实数据源或供应商 SDK
- HTTP 行情请求
- Parquet
- DuckDB
- pandas、polars、numpy、pyarrow
- Tick streaming 或 live market feed
- Bar/Tick/TradingSession 数据库表
- Redis 行情缓存、锁、Pub/Sub 或 Stream
- Market Data HTTP API
- 自动向 EventBus 发布 BAR/TICK
