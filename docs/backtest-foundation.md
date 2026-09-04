# Backtest Foundation

M0-17 establishes a deterministic, synchronous, Bar-close-driven runtime
contract. It is infrastructure for research reproducibility, not a complete
backtest product and not a trading system.

## Input Identity

One canonical `input_hash` identifies the behavioral research input:

```text
StrategyVersion provenance
+ DatasetSnapshot identity and content hash
+ BacktestConfig
= input_hash (SHA-256)
```

Strategy provenance contains the governed version ID, specification hash, code
hash, and Git commit. Dataset provenance contains the immutable Snapshot ID and
content hash. Config contains start, end, timeframe, adjustment, initial cash,
base currency, execution mode, and seed. `run_id` and wall-clock `created_at` do
not participate, so repeated runs of the same input retain the same input hash.

`BacktestService` reads strategy and dataset provenance from their authoritative
repositories/stores. A caller cannot supply trusted hashes, and a mismatch is
rejected before execution.

## Run Identity

Every execution gets a new UUID `run_id`, even when its `input_hash` matches a
previous run. The run ID identifies an execution instance; the input hash
identifies reproducible research inputs.

## Determinism

The feed globally orders Bars by `(timestamp, exchange, symbol)`. Equal
timestamps are valid and receive a stable exchange/symbol tie-break. Signal and
OrderIntent collection preserves emission order. A successful `result_hash`
covers the input hash, processed count, output counts, and a canonical semantic
output summary. Generated object IDs and wall-clock run timestamps are excluded.

Therefore, identical Strategy runtime behavior, input, and Snapshot produce the
same counts, trace, input hash, and result hash, while each run ID remains unique.

## Clock

`BacktestClock.current_time` is simulated market time sourced only from the
current frozen Bar. It starts empty, accepts equal timestamps, normalizes aware
timestamps to UTC, and rejects backward or naive time.

Run `started_at` and `finished_at` are wall-clock audit timestamps. They are not
visible as market time and never participate in deterministic result identity.

A completed Bar becomes visible before `on_bar` runs. M0-18 defines execution
as `NEXT_BAR_CLOSE`: an intent created after observing Bar T cannot fill until
the first strictly later eligible Bar for the same symbol, exchange, and
timeframe. Bar-open decisions, tick replay, intrabar behavior, and next-open
execution remain intentionally absent.

## Data Access

Backtests accept only `SnapshotDataProvider`. A current `ParquetDataProvider`
cannot be injected and there is no fallback to the latest DataHub manifest.
Snapshot integrity is revalidated before `on_start`; tampered or missing pinned
content fails closed.

Config timeframe and adjustment must exactly match Snapshot scope. The configured
time range must be contained by it, and instruments cannot be added at runtime.
Bar selection remains left-closed/right-open: `start <= timestamp < end`.

The strategy receives a path-free Dataset provenance object. It never receives
the provider, DuckDB, a Parquet path, a filesystem handle, PostgreSQL session,
Redis client, broker, or store.

## No Lookahead

M0-17 intentionally exposes only the current immutable Bar and its immutable
Instrument. There is no history API and no future-Bar collection on the Context.
A Signal timestamp or OrderIntent `created_at` must equal the current
`BacktestClock` time; other timestamps are rejected. Snapshot range checks also
reject out-of-scope data requests before the strategy starts.

Python cannot prevent arbitrary user code from importing `datetime.now()` by
itself. Such wall-clock use is forbidden by the runtime contract and AGENTS.md;
the official Context provides no wall-clock market-time API.

## Strategy Lifecycle and Failures

The minimal async protocol is `on_start`, one `on_bar` call per Bar, then
`on_finish`. A failing `on_start` processes zero Bars and does not call finish. A
failing Bar is not included in `processed_bars`, remaining Bars and finish are
not called. A failing finish leaves the successfully processed Bar count intact.
All three cases return `FAILED`, omit `result_hash`, and expose only a safe generic
error—not the exception message, strategy source, path, or secret text.

Only complete versions in `TESTING`, `BACKTESTED`, `PAPER`, `APPROVED`, or
`PAUSED` may run. `DRAFT`, `ARCHIVED`, incomplete provenance, and caller-provided
provenance mismatches are rejected.

A config subrange with zero Bars fails explicitly. It never reports a successful
zero-data backtest.

## Current Scope

Implemented now:

- governed run input and deterministic hashing
- immutable config/result contracts
- Snapshot-only deterministic Bar feed
- BacktestClock and controlled Context
- `on_start` / `on_bar` / `on_finish`
- in-memory Signal and OrderIntent collection
- minimal safe execution trace for verification

Not implemented:

- matching or fill simulation
- Orders or Trades
- Portfolio accounting or PnL
- transaction costs or slippage
- performance metrics, Sharpe, CAGR, or drawdown
- optimization, multiprocessing, queues, HTTP APIs, or persistence

`initial_cash` and `base_currency` are provenance inputs only. No cash balance or
FX conversion is calculated. The seed is fixed input for future reproducibility;
M0-17 uses no randomness.

## Future Pipeline

The intended future safety boundary remains:

```text
Strategy → Signal → OrderIntent → RiskEngine → Execution → Order / Trade
```

M0-17 stops after in-memory Signal/OrderIntent collection. An emitted Intent is
not an order, is not sent, does not enter RiskEngine, and cannot be filled.
