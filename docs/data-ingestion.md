# QuantOS 数据导入管线

M0-13 建立标准历史 Bar 的本地、批次式导入边界。当前实现仅用于 synthetic data、本地 fixture 和内存 fake adapter，不连接任何真实行情供应商。

## 固定数据流

```text
Raw Input
  → DataSourceAdapter
  → BarNormalizer
  → BarQualityValidator
  → IngestionService
  → .staging/<ingestion_id>
  → LocalBarStore
  → manifest / lineage
```

供应商 SDK 或原始字典不能直接进入 Strategy 或 LocalBarStore。Adapter 只负责按请求提供 `RawBarRecord`；它不返回 Domain `Bar`，也不持久化数据。Normalizer 将明确的 symbol、exchange、timezone-aware timestamp、timeframe 和 OHLCV 转换为不可变 Domain `Bar`，不会从 symbol 猜交易所、补后缀或为 naive datetime 猜时区。

## Raw 与精度

`RawBarRecord` 是有明确字段的中间结构，不是 Domain `Bar`。数字允许 `Decimal`、`int` 和数字字符串。数字字符串直接由 `Decimal` 解析，绝不先经过 binary float。非法数字、非有限值、空 symbol/exchange、无时区时间和不支持的 timeframe 都会产生安全的 `NormalizationIssue`；issue 不保存完整供应商响应。

## STRICT 与 ALLOW_PARTIAL

`STRICT` 是默认策略。任何 normalization ERROR、请求边界 ERROR 或数据质量 ERROR 都使整个批次成为 `FAILED`，写入记录数为零。

`ALLOW_PARTIAL` 允许通过全部门禁的记录写入，并为每条被拒记录保留原因。存在拒绝但合法部分成功提交时状态为 `PARTIAL`。如果剩余合法数据发生 storage conflict 或原子提交失败，整个提交为 `FAILED`，不会绕过冲突继续写。

零记录是合法的 `SUCCEEDED` 结果，并在 manifest 中留下完成 receipt，因此相同 ingestion ID 仍不能再次成功。

## 请求边界

Adapter 应按左闭右开区间 `start <= timestamp < end` 返回数据。IngestionService 会再次防御性检查：

- source 必须匹配请求；
- timestamp 必须位于请求范围；
- exchange 与 timeframe 必须匹配；
- `requested_symbols` 非空时不能出现额外 symbol。

不符合条件的数据产生 ERROR，不能静默导入。

## Ingestion ID 与数据幂等

每个 `IngestionRequest` 使用 UUID。相同 ID 贯穿 `IngestionResult`、`DataLineage`、Parquet metadata 和 manifest completion receipt。

数据幂等不等于 ingestion ID 幂等：

- 已成功完成的 ingestion ID 再次使用会抛出 `DuplicateIngestionError`；
- 相同 Bar 使用新的 ingestion ID 可以成功，Store 按既有内容幂等规则返回 `written_records = 0` 和 `skipped_records = N`；
- 同 identity 但 OHLCV 不同仍是 fatal conflict，历史事实不会被覆盖。

## 原子 staging 与 manifest

一次 ingestion 的所有分区先写到 DataHub 根目录下 `.staging/<uuid>/`。流程是：

1. 写完所有 staging Parquet；
2. 校验 hash、metadata、record count、partition 和数据质量；
3. 将全部文件移动到正式分区；
4. 最后原子更新 manifest；
5. 清理该 ingestion 的 staging 目录。

任一分区失败时正式目录不发生提交。若正式文件移动后 manifest 更新失败，Store 会把本次已移动文件回滚到 staging，再执行 best-effort 清理。manifest 不会先于数据文件写入，也不会指向不存在的本次文件。

Staging 路径由内部 UUID 生成，不接收调用方路径。绝对路径、path traversal 和 `.staging` 符号链接均被拒绝。显式 `cleanup_stale_staging(older_than=...)` 只清理超过调用方 UTC cutoff、名称可解析为 UUID、不是符号链接的目录；不会自动恢复、自动提交或删除其他内容。

## 日志与错误

日志仅记录批次级 ingestion ID、source、adapter name、状态、计数和 exception type。不会批量打印 Raw Bar、供应商响应、Token、API key 或 Secret。Adapter 异常对调用者只返回通用失败描述，不透传原始异常文本。

## 当前明确不包含

- 真实供应商或 HTTP/爬虫；
- Tick ingestion、实时订阅或 streaming；
- scheduler、后台任务或自动 retry；
- 多 writer、Redis lock 或分布式协调；
- PostgreSQL 行情表或 Redis 行情缓存；
- 新的 HTTP ingestion API；
- Audit 写入或 EventBus 自动广播；
- Strategy、Backtest、RiskEngine、Broker、模拟盘或实盘。

第一版 Local DataHub 仍是单 writer。Strategy 未来只能通过 DataProvider 读取已经成功提交的标准数据。
