# QuantOS Reference Data

M0-14 建立 Instrument Master 查询边界和显式 Trading Calendar。本阶段只有模型、离线 synthetic Adapter、严格标准化、质量门、持久化和查询基础设施；没有真实供应商、行情下载、策略、回测、交易或订单能力。

## Instrument Master

PostgreSQL 现有 `instruments` 表是当前唯一的 authoritative Instrument Master。M0-14 复用 `InstrumentRepository`，不创建第二份 `instruments.parquet`、新表或 migration，从而避免 PostgreSQL 与 Parquet 出现无法解释的双重真相。

`InstrumentReferenceService` 封装 Repository，并只返回不可变的 Domain `Instrument`。调用者看不到 `AsyncSession`、SQLAlchemy ORM 或 SQL。Instrument identity 是 `(symbol, exchange)`，跨模块业务 ID 使用 UUID；同 identity 或 UUID 冲突必须拒绝。

生命周期采用闭区间：

- `trading_date < listing_date`：不活跃；
- `trading_date == listing_date`：活跃；
- `trading_date == delisting_date`：仍活跃；
- `trading_date > delisting_date`：不活跃；
- 缺少 listing date：表示起点未知，兼容层不擅自推断日期。

## Trading Calendar

Trading Calendar 是独立的 Parquet Reference Dataset，不进入 PostgreSQL。`TradingSession` 包含稳定 UUID、`session_name`、exchange、独立 `trading_date`、timezone-aware open/close。它支持同一交易日多个不重叠 session；同名冲突、UUID 重绑定、重复事实、时间倒置和 overlap 都会被拒绝。

当前布局：

```text
data/parquet/reference/
├── manifest.json
└── calendars/
    └── exchange=<EXCHANGE>/
        └── year=<YYYY>/
            └── sessions-<file-id>.parquet
```

每个 exchange/year 只有一个固定分区文件。增加 session 时会读取完整旧分区、合并、质量验证，在 `.staging/<ingestion_id>` 写出并验证新文件，再安全替换正式分区，最后原子更新独立 manifest。这样不会无限追加重复小文件。

## Schema、Manifest 与 Lineage

Trading Session schema version 当前为 `1`：UUID 和枚举式字段存字符串，`trading_date` 使用 Arrow `date32`，open/close 使用 `timestamp[us, tz=UTC]`。Parquet metadata 与 manifest 都记录 schema version；未知版本抛出 `UnsupportedSchemaVersionError`，不会猜测解析。

Reference manifest 至少记录文件 UUID、相对路径、schema/version、record count、SHA-256、source、ingestion UUID、lineage UUID、exchange 和 partition year。source 只保存在 metadata，不进入文件路径。`validate_store` 检查 manifest、文件存在性、hash、schema、版本、记录数、路径分区、重复和 session overlap；发现损坏只报告，不自动修复。

一次 ingestion UUID 贯穿 lineage、Parquet metadata、manifest receipt 和结果。相同完整 session 使用新 ingestion ID 是幂等 skipped；已完成的 ingestion ID 不能复用；相同 session identity 但事实不同会 fail closed。

## 原子性与恢复边界

Calendar Store 是 single writer，不声称支持多进程并发写。所有目标年份先在 staging 完整写入并验证；正式分区替换时旧文件暂存为 backup；manifest 最后提交。manifest 失败时恢复旧分区。若极端情况下回滚本身失败，会抛出明确 recovery-required 异常并保留 staging，禁止静默清理恢复证据。

## Provider

`ParquetDataProvider` 通过构造函数显式注入三个边界：

- `LocalBarStore` 提供 Bars；
- `LocalTradingCalendarStore` 提供 Calendar；
- `InstrumentReferenceService` 通过 PostgreSQL Repository 提供 Instrument。

调用者只看到统一 `DataProvider` 的 Domain 对象，不看到 Parquet 路径、DuckDB、PostgreSQL session 或 ORM。Tick 仍明确不支持。

## Trading Date 与 UTC

`trading_date` 是供应方明确给出的交易日业务事实，不能通过 `open_time.astimezone(UTC).date()` 推导。对 UTC+08:00 的 `00:30` session，UTC instant 可能落在前一天，但 `trading_date` 仍保持原值。M0-14 不内置真实交易所 timezone registry，也不猜夜盘、跨日、半日市或夏令时规则。

Calendar 查询日期范围是闭区间：

```text
start_date <= trading_date <= end_date
```

`is_trading_day`、`next_trading_day` 和 `previous_trading_day` 只依据 Store 中明确存在的 session。没有记录返回 `False` 或 `None`；周一到周五也不会被自动视为交易日。

## Adapter、Normalizer 与 STRICT

第一版 Reference 流程为：

```text
RawInstrumentRecord / RawTradingSessionRecord
  → ReferenceDataAdapter
  → ReferenceNormalizer
  → InstrumentQualityValidator / TradingCalendarQualityValidator
  → PostgreSQL InstrumentRepository / LocalTradingCalendarStore
```

`MemoryReferenceDataAdapter` 只返回调用方提供的 synthetic 数据，不联网。数字字符串直接进入 `Decimal`，禁止经过 float；naive datetime 被拒绝。Reference Data 是关键主数据，因此只采用整批 STRICT，不实现 ALLOW_PARTIAL。

可选 `validate_bars_against_reference` 只做显式调用，不让 `LocalBarStore` 依赖 Instrument Master。它可以校验 `(symbol, exchange)`；生命周期校验必须由调用方显式提供每条 Bar 的 `trading_date`，不能把 UTC timestamp 的 date 当作所有市场交易日。

## 当前限制

- 无真实 Reference 数据供应商或网络调用；
- 无 Corporate Actions、split、dividend 或 symbol change；
- 无真实 exchange timezone registry；
- 无 Calendar HTTP API、EventBus 发布或 Redis 缓存；
- 无多 writer、scheduler、retry 或自动恢复；
- 无策略、回测、风控、模拟盘、实盘或券商接入。
