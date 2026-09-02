# Local Historical DataHub

M0-12 establishes local historical Bar storage only. It does not connect to a
market-data vendor and does not add strategy, backtest, broker, paper-trading,
or live-trading behavior.

## Facts and responsibilities

- Parquet files are the source of truth for standardized historical Bars.
- DuckDB is an in-memory query engine over selected Parquet files. It is not the
  system of record and no persistent `.duckdb` database is created.
- PostgreSQL remains responsible for governed business and trading metadata; it
  does not store bulk historical Bars.
- Redis remains infrastructure health only; it does not cache, lock, stream, or
  persist historical Bars.
- Strategy code must use a `DataProvider`. It must not receive Parquet paths,
  DuckDB connections, or SQL access.

## Data directories

- `data/raw`: reserved for future original supplier files; unused by M0-12.
- `data/clean`: reserved for future normalized intermediate data; unused here.
- `data/parquet`: runtime standardized Bar files and `manifest.json`.

Tests use pytest temporary directories and never write generated data into the
repository data directories.

## Partition layout

The current Instrument/Bar identity has no separate market field, so the first
layout follows existing domain semantics:

```text
data/parquet/
├── manifest.json
└── bars/
    └── exchange=<EXCHANGE>/
        └── timeframe=<TIMEFRAME>/
            └── year=<YYYY>/
                └── month=<MM>/
                    └── ingest-<ingestion_id>-part-<NNN>-<file_id>.parquet
```

Symbols remain columns, avoiding a directory per symbol. A write spanning
months or years is split across matching partitions. Every file from one write
shares its `ingestion_id`.

## Schema and time range

The Bar schema version is `1`. Parquet metadata includes `quantos_schema=bars`
and `schema_version=1`. OHLCV use `decimal128(38, 18)` without float conversion.
Timestamps use Arrow `timestamp[us, tz=UTC]`; non-UTC aware input represents the
same absolute instant after UTC normalization. Enums are stored as stable string
values.

Historical reads preserve the M0-11 boundary:

```text
start <= timestamp < end
```

`limit` applies to the complete deterministically sorted result, not once per
symbol. Only `AdjustmentType.NONE` is supported because no adjusted dataset is
stored.

## Duplicate and quality policy

Every write runs `BarQualityValidator` before persistence. Any ERROR rejects the
entire write; WARNING findings can be returned in `BarWriteResult`. Suspicious
data is never silently repaired or forward-filled.

Bar identity is `(symbol, exchange, timeframe, timestamp)`:

- An identical existing Bar is an idempotent no-op.
- The same identity with different OHLCV is a `DataConflictError`.
- Existing history is never silently overwritten.

## Manifest, integrity, and lineage

`manifest.json` stores only DataHub-relative paths plus schema, partition,
record-count, SHA-256, creation, source, file, lineage, and ingestion metadata.
It is written through a closed and fsynced temporary file followed by atomic
replacement. The Parquet file is durably closed before its manifest entry is
published.

`validate_store()` checks manifest parsing, referenced-file existence, SHA-256,
schema metadata/version, record count, and partition/content consistency. It
reports corruption and never repairs it automatically.

LocalDataHub version 1 is explicitly single-writer. It does not claim safe
multi-process writes and does not use Redis locks or PostgreSQL advisory locks.

## Current limitations

- No real supplier or network ingestion
- No Tick storage or streaming
- No trading-calendar or Instrument file store
- No corporate-action data or forward/backward adjustment
- No multi-process writer coordination
- No public DataHub HTTP API or automatic BAR Event publication
