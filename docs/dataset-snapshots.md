# Dataset Snapshot 与可复现研究输入

M0-16 在 Backtest Engine 之前建立不可变数据视图。本阶段只有数据模型、文件存储、校验、构建器和只读 Provider；没有策略执行、回测、组合会计、风控、订单、模拟盘或实盘能力。

## 为什么需要 Snapshot

未来回测若直接通过当前 `ParquetDataProvider` 读取“最新 DataHub”，历史结果会随 Bar 修订、Calendar 修复、Factor 修订或 Instrument Master 变化而漂移。可复现研究必须显式绑定 `dataset_snapshot_id` 和 `dataset_snapshot_hash`，文件缺失或损坏时失败，绝不自动切换到最新数据。

## Current 与 Snapshot Provider

- `ParquetDataProvider` 读取当前 active manifest，适合数据验证、研究准备和创建 Snapshot。
- `SnapshotDataProvider` 只读取 `snapshot.json` 固定的文件与 `instruments.json`，适合未来 Backtest。它不会读取 current manifest，也没有 fallback。

未来 Backtest 不应直接使用 current `ParquetDataProvider`。

## Snapshot 内容

一个 Snapshot 锁定：

- raw Bar immutable part files；
- Trading Calendar immutable version files；
- FORWARD/BACKWARD 请求所需的 Adjustment Factor immutable version files；
- PostgreSQL Domain Instrument 的冻结 JSON 副本；
- 明确的 InstrumentKey、左闭右开时间范围、timeframe 与 adjustment scope；
- 每个组件的 SHA-256、schema version、record count 和 lineage 标识。

`AdjustmentType.NONE` 不需要 Factor。FORWARD/BACKWARD 必须包含在 `start` 当日已生效的最近累计 Factor，以及范围内后续 Factor 所在的版本文件。Provider 仍严格执行 `effective_date <= trading_date`，不会使用未来因子。

Corporate Action 可作为 provenance 组件加入，但当前复权执行直接依赖累计 Factor，因此它不是第一版调整查询的强制组件。

## Snapshot ID 与 Snapshot Hash

`snapshot_id` 是 Snapshot 实例的 UUID，用于目录和引用。`snapshot_hash` 是研究数据内容身份，使用稳定 canonical JSON 和 SHA-256 计算，参与内容包括：

- Snapshot schema version；
- 逻辑 scope；
- 排序后的组件类型、内容 hash、schema、版本、record count 与受控分区字段。

名称、说明、创建人、创建时间、snapshot UUID、物理路径、ingestion ID 和 lineage ID 不参与内容 hash。因此同一数据内容创建两次时 ID 可以不同，hash 必须相同；任一组件内容 hash 改变，snapshot hash 必须改变。

## Instrument Freeze

PostgreSQL `instruments` 仍是当前运行时唯一 authoritative Instrument Master。创建 Snapshot 时只冻结请求中每个 `symbol + exchange` 对应的 Domain Instrument 字段，并按 `exchange`、`symbol`、`instrument_id` 排序后写入 deterministic UTF-8 JSON。

`instruments.json` 是历史研究输入副本，不是第二个 authoritative source，不能反向同步 PostgreSQL。它不包含 DSN、SQL、ORM repr 或数据库内部字段。UUID、日期和 Decimal 都使用稳定字符串形式，整份 Domain 内容另有 SHA-256 fingerprint。

## 文件布局

```text
data/parquet/
├── bars/.../ingest-<ingestion-id>-part-<n>-<file-id>.parquet
├── reference/
│   ├── manifest.json
│   ├── calendars/.../sessions-<file-id>.parquet
│   ├── corporate_actions/.../actions-<file-id>.parquet
│   └── adjustment_factors/.../factors-<file-id>.parquet
└── snapshots/
    └── <snapshot-uuid>/
        ├── snapshot.json
        └── instruments.json
```

Snapshot 不复制 Bar、Calendar 或 Factor Parquet，只用相对 DataHub root 的路径和内容 hash 引用它们。

## Immutable Reference Files

Reference manifest schema 在 M0-16 升级为 v2。每个逻辑分区只保留一个 active entry，但新写入产生新的 UUID 版本文件；旧 active entry 会退出 current manifest，旧物理文件不会被覆盖或删除。这样已有 Snapshot 的路径与 hash 继续有效。

Bar Store 原本已经使用 append-only immutable part files，无需改变。当前没有生产数据，v2 属于开发期文件布局演进；未知 manifest 版本会 fail closed。

本阶段不实现自动 garbage collection。未来只有扫描全部 Dataset Snapshot 并确认没有引用后，才可以考虑清理旧 immutable 文件。

## 创建与原子提交

`DatasetSnapshotBuilder` 的流程是：

1. 按明确 InstrumentKey 从 PostgreSQL 冻结全部 Instrument；
2. 从 current manifests 选择范围相关的 Bar、Calendar 和 Factor active files；
3. 真实读取并验证必需数据、文件存在性和 SHA-256；
4. 计算 Instrument fingerprint 与 dataset content hash；
5. 在 `snapshots/.staging/<snapshot-id>` 写入两个 JSON；
6. 校验 staging；
7. 原子移动为最终 UUID 目录。

任一 Instrument、Bar、Calendar 或必要 Factor 缺失都会抛出明确错误。失败不会留下半个正式 Snapshot。Store 只提供 `create`、`get`、`list`、`exists`、`validate`，不提供 update 或任意 delete。

## Validation 与数据漂移

每次 Snapshot Provider 查询前都会 fail-closed 校验：

- UUID 目录与 `snapshot.json` 安全；
- Dataset Snapshot schema version；
- snapshot content hash；
- `instruments.json` hash、schema、record count 与 fingerprint；
- 每个引用文件存在且不是逃逸 symlink；
- 文件实际 SHA-256；
- Parquet schema metadata 与 schema version；
- Parquet record count；
- component 与逻辑 scope 一致。

检测结果使用专用 issue 类型表示 file missing、hash mismatch、schema mismatch、record-count mismatch、Instrument fingerprint mismatch、snapshot-hash mismatch、scope mismatch 和 unsafe path。校验只报告，不修复；Provider 不读取“差不多能用”的数据。

## Scope

第一版请求必须显式列出非空 `InstrumentKey(symbol, exchange)`，避免裸 symbol 和 exchanges 笛卡尔积歧义，也避免意外冻结整个 DataHub。Bar 查询必须同时满足：

- symbol + exchange 已锁定；
- `start <= timestamp < end` 且查询是 Snapshot 范围的子集；
- timeframe 完全一致；
- adjustment 完全一致。

底层分区文件允许包含物理超集，但 `SnapshotDataProvider` 始终按逻辑 scope 过滤。wrong symbol、wrong exchange、wrong timeframe、wrong adjustment 或越界时间都会抛出 `SnapshotScopeError`。

Calendar 和 Factor 同样只从 Snapshot 组件读取。Calendar 修订、Factor 新版本或 PostgreSQL Instrument 改变后，旧 Snapshot 仍返回冻结事实。

## 可复现研究边界

未来一次可复现 Research Run 至少需要共同锁定：

- Strategy Version ID；
- Strategy specification hash；
- Strategy code hash；
- Git commit；
- Dataset Snapshot ID；
- Dataset Snapshot hash；
- Backtest config hash（后续里程碑实现）。

`StrategyVersion + DatasetSnapshot + Future BacktestConfig` 才构成研究输入。Strategy 已 APPROVED 也不代表允许读取任意最新数据。

## 限制

- 没有 Backtest Engine；
- 没有自动 GC；
- 没有远程对象存储；
- 没有多 writer；
- 没有真实 vendor 数据；
- 没有 Snapshot HTTP API、Redis cache/lock 或 EventBus 自动发布。
