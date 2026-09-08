# 2025 Strict Holdout Pre-Registration

## Purpose

M1-12 freezes the 2025 research question and every behavioral input before any
2025 SPY price or strategy result enters QuantOS. This separates a genuine
strict holdout from a date range selected or modified after seeing results.

The authoritative protocol hash is
`cdbd159e17191172f9926b83a373a466c7322757a85c0134bbdba71f1c631fa8`.
The immutable local lock is stored below the Git-ignored research data root.

## Observation History

- 2024: `EVALUATED` / previously observed
- 2025 at M1-12 completion: `NOT_FETCHED` / not observed

The M1-10A Base Snapshot remains
`7f2681d2-0617-4dd8-a032-43f7feb6a74e`, hash
`600c86c8a8a93c7f6856464b6066f9ac844c85aa81e34819ded705de03b726a3`,
with scope `[2021-12-01T00:00:00Z, 2025-01-01T00:00:00Z)`. It contains no
2025 evaluation Bar.

## Fixed Hypothesis

Under identical long-only, cash-only, fully-invested capital allocation,
transaction cost, corporate-action, and NEXT_BAR_CLOSE assumptions, the study
will report how `SimpleTrendFilterTargetPercent(sma_period=5,
target_percent=1)` compares factually with `FullyInvestedBuyAndHold` on the
2025 SPY/ARCX daily holdout.

The question does not declare that the strategy must earn 15%, beat the
Benchmark, or pass a return threshold.

## Fixed Scope

- Instrument: SPY / ARCX / ETF / USD
- Evaluation: `[2025-01-01T00:00:00Z, 2026-01-01T00:00:00Z)`
- Timeframe: `1d`
- Adjustment: `NONE`
- Initial capital: USD 10,000 in each independent Portfolio
- Warmup: five strictly pre-evaluation Bars

The existing frozen 2024 Context can supply these five timestamps:

- `2024-12-24T18:00:00Z`
- `2024-12-26T21:00:00Z`
- `2024-12-27T21:00:00Z`
- `2024-12-30T21:00:00Z`
- `2024-12-31T21:00:00Z`

No 2025 evaluation Bar may be used as warmup.

## Fixed Strategy

- Governed StrategyVersion:
  `b5c3f250-fc08-4d6f-a9f6-5b9704d8f778`
- Status: `TESTING`
- Runtime: `simple_trend_filter_target_percent@1.0.0`
- `sma_period = 5`
- `target_percent = 1`
- Runtime parameter hash, specification hash, code hash, and M1-11 Git commit
  are locked inside the protocol.

## Fixed Benchmark

- Governed BenchmarkVersion:
  `491fb4ce-fa52-4018-964d-43b77c5b13de`
- Status: `TESTING`
- Runtime: `fully_invested_buy_and_hold@1.0.0`
- It requests `TARGET_PERCENT=1` once and does not rebalance or reinvest
  dividends automatically.

The historical fixed-quantity Benchmark remains unchanged.

## Fixed Costs

- Proportional commission: `0.001`
- Adverse slippage: `5 bps`
- Cost hash:
  `62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133`

These are synthetic research assumptions, not a representation of an actual
Broker fee schedule.

## Fixed Corporate Actions

`EXPLICIT_RAW_ACTIONS`, accounting version 1, is mandatory. Dividends are gross
cash with no withholding tax, fee, or DRIP and remain separate from realized
trade PnL. Split and reverse-split accounting continues; pending executable
state at a split boundary fails closed, while split-created fractional
residuals may be fully liquidated.

Price-only fallback is prohibited if the authoritative 2025 Corporate Action
component is absent, unsupported, or invalid.

## Fixed Sizing and Execution

- `PositionSizingMode.TARGET_PERCENT`
- Position sizing semantics version 1
- Long-only and cash-only
- No leverage, margin, shorting, or borrowing
- `NEXT_BAR_CLOSE`: an Intent from T may first size/fill on eligible T+1

## Fixed Metrics

Both Strategy and Benchmark must report processed Bars, trades, ending equity,
total return, annualized return, max drawdown, annualized volatility, Sharpe,
turnover, total execution cost, dividend income, Corporate Actions applied,
and reliable capital-utilization facts available from sizing provenance.

The fixed comparisons are Strategy minus Benchmark for return, CAGR,
drawdown, volatility, Sharpe, turnover, cost, and dividend income. There is no
composite score or automated pass/fail interpretation.

## Acquisition and Qualification

M1-13 may acquire only Tiingo raw OHLCV and Corporate Actions for SPY/ARCX over
the fixed evaluation range, together with authoritative ARCX sessions and
Instrument Master validation. It must create a new immutable raw/NONE Snapshot
and must not execute a strategy.

Before later economic research, expected and received sessions must match;
missing, duplicate, and invalid counts must be zero; Calendar, Instrument,
Corporate Action, deterministic Snapshot, disk reload, and offline-read gates
must all pass. The required state is
`eligible_for_economic_backtest_research`. Any unsupported action or integrity
failure blocks execution.

## Holdout Reservation

The Artifact-backed reservation is:

- Purpose: `strict_holdout`
- State: `RESERVED_UNOBSERVED`
- Observation state: `NOT_FETCHED`
- Instrument/range: SPY/ARCX, calendar year 2025
- Protocol hash: the authoritative hash above

The ordinary QuantOS research service automatically discovers this reservation
from the DataHub and rejects overlapping research. A later bound execution
must supply both the same protocol hash and a qualified Snapshot hash; that
execution path is intentionally not enabled in M1-12.

## State Machine

```text
NOT_FETCHED
→ FETCHED_NOT_EVALUATED
→ EVALUATED
```

Acquisition alone may only perform the first transition. Once an interval is
`EVALUATED`, it can never again be described as strictly unseen.

## No Optimization and Why 100%

The 100% target defines a fully invested, long-only allocation baseline. It
was not selected by comparing 50%, 80%, and 100%, and M1-11 did not run a real
target-percent performance search. M1-12 performs no sweep, retuning, ranking,
or score construction.

## Code Change Rule

Data Adapter, Calendar, and Snapshot qualification work can continue if it does
not change Strategy, Backtest, sizing, Risk, execution, accounting, or analytics
behavior. Any such behavioral change requires a protocol-integrity review and
a new protocol identity. If 2025 prices have already been observed, strict
unseen eligibility may be lost.

## Limitations

- Pre-registration only; no 2025 Dataset or Backtest exists yet
- Single Instrument, long-only, cash-only
- No leverage, margin, shorting, FX, optimizer, or significance claim
- No Broker, paper, or live execution
- No Strategy approval or future-return guarantee
