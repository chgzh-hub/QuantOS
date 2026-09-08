# Real-Market Warmup Context Snapshot

## Purpose

M1-10A repairs one data prerequisite for the still-unexecuted M1-10 experiment.
The original frozen dataset began at the same instant as the fixed Development
interval, so it could not provide five pre-evaluation SPY Bars for the fixed
five-period SMA.

This change adds history context only. It does not change the research strategy,
evaluation windows, costs, execution model, instrument, adjustment mode, or
corporate-action accounting semantics.

## Frozen protocol

- Instrument: `SPY@ARCX`
- Timeframe: `1d`
- Adjustment: `NONE` (raw OHLCV)
- Context: `[2021-12-01T00:00:00Z, 2022-01-01T00:00:00Z)`
- Development: `[2022-01-01T00:00:00Z, 2023-01-01T00:00:00Z)`
- Validation: `[2023-01-01T00:00:00Z, 2024-01-01T00:00:00Z)`
- OOS: `[2024-01-01T00:00:00Z, 2025-01-01T00:00:00Z)`
- Strategy parameters remain `sma_period=5` and `quantity=1`.
- Corporate actions remain `EXPLICIT_RAW_ACTIONS`, accounting version 1.

The context is visible only to point-in-time History/SMA warmup. It must not
generate strategy callbacks, signals, orders, trades, portfolio changes,
dividend cash, equity points, or metrics.

## Provider and import

Tiingo was called through the existing read-only Adapter for only the Context
interval. The formal normalization, quality, Instrument Master, Calendar,
ingestion, LocalBarStore, Corporate Action store, and DatasetSnapshot boundaries
were retained.

The Context import produced 22 raw daily Bars and one cash-dividend fact. Its
immediate idempotent re-import wrote zero Bars and zero actions, skipping all 22
Bars and the one already stored action. Existing 2022–2024 rows were not fetched
or rewritten.

Credentials remain environment-only. They are not written to this document,
source files, logs, snapshots, tests, or Git.

## Calendar

December 2021 uses an explicit reviewed NYSE/ARCX regular-session list derived
from the NYSE published calendar, not weekday inference. There are 22 sessions.
December 24, 2021 is closed because Christmas was observed that day, and there
are no early closes within this Context interval. December sessions use
America/New_York standard time and therefore close at 21:00 UTC.

Authoritative reference: [NYSE Holidays & Trading Hours](https://www.nyse.com/trade/hours-calendars).

## Immutable Snapshot

The new extended Base Snapshot covers
`[2021-12-01T00:00:00Z, 2025-01-01T00:00:00Z)` and pins Bars, Calendar,
Instrument, and Corporate Action components.

- Primary Snapshot ID: `7f2681d2-0617-4dd8-a032-43f7feb6a74e`
- Determinism Snapshot ID: `dcae17d9-590f-4f0a-929f-4c3dd76a98b6`
- Shared Snapshot hash:
  `600c86c8a8a93c7f6856464b6066f9ac844c85aa81e34819ded705de03b726a3`
- Bars: 775
- Calendar sessions: 775
- Corporate Actions: 13 cash dividends, 0 splits

The two different Snapshot UUIDs have the same content hash. The prior M1-08
Snapshot remains unchanged:

- ID: `4e3e991f-79b0-4685-b2a4-a2931e197e02`
- Hash:
  `bf4e296d65b7274009ed3a67c52134a5e887e5d1c72612436140a803d98ea71f`

## Warmup verification

The existing `WarmupRangeResolver` selected exactly these five Bars before the
Development boundary:

- `2021-12-27T21:00:00Z`
- `2021-12-28T21:00:00Z`
- `2021-12-29T21:00:00Z`
- `2021-12-30T21:00:00Z`
- `2021-12-31T21:00:00Z`

The Context dividend is frozen provenance but is excluded when the corporate
action ledger is prepared from the Development start. It cannot credit the new
10,000 USD evaluation portfolio.

## Offline verification

After creation, the credential-free verifier loads and integrity-checks every
Snapshot component, reads all 775 Bars and sessions, loads the frozen action
ledger, and resolves the five Context Bars without constructing a Provider
Adapter:

```bash
env -u QUANTOS_TIINGO_API_TOKEN \
  uv run python -m scripts.verify_warmup_context_snapshot
```

Current DataHub drift cannot change the immutable Snapshot or resolver result.
Real Parquet and Snapshot files remain local and ignored by Git.

## Why this is not data snooping

M1-10 stopped before any Development, Validation, Benchmark, Strategy, metric,
or OOS run. The extension was selected only to satisfy a predeclared history
requirement and does not alter any evaluation observation. Therefore no
performance result influenced the added Context range.

M1-10 remains unexecuted, and **2024 remains unobserved** as strict OOS.

## Limitations

This Snapshot covers one ETF and one exchange mapping. Tiingo historical facts
remain subject to provider provenance and redistribution restrictions. The
Snapshot supplies research inputs only; it is not strategy approval, a live
trading capability, or a claim about future performance.
