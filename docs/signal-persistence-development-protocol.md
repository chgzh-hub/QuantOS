# Signal Persistence Development Protocol

## Hypothesis

Requiring the SMA5 raw regime to persist for a fixed number of formal evaluation
callbacks may reduce transitions, short cycles, turnover, and execution cost. It may
also delay entry or exit and increase opportunity cost or downside exposure.

## Evidence Source

This protocol binds M1-16 Hypothesis 1
`d8bdae09453636f7db2a84232dd44e3fb6406b29ed0983dc1562493e36814b90` and
the immutable M1-16 ledger. It does not reinterpret or rerun prior evidence.

## Persistence Semantics

Each instrument begins confirmed OFF/FLAT. A changed raw regime must be present on
`confirmation_bars` consecutive formal evaluation callbacks before confirmed state
changes. An interruption resets the pending regime and counter. Entry and exit are
symmetric. State is isolated by symbol and exchange. Technical warmup makes SMA
history available but does not advance confirmation, emit an intent, or make a
trade. A confirmed intent at T remains eligible no earlier than the next eligible
Bar close under `NEXT_BAR_CLOSE`.

## Candidate Set

The set is frozen as `{1,2,3}`. One means no added persistence and must reproduce
`simple_trend_filter_target_percent@1.0.0`; two is the minimal persistence change;
three is the stronger limited change. Four or larger and any additional candidate
are outside this protocol.

## Fixed Variables

SMA period 5, target allocation 1, 10,000 USD initial cash for every independent
instrument/candidate/strategy-or-benchmark run, proportional commission 0.001,
adverse slippage 5 bps, TARGET_PERCENT semantics v1, NEXT_BAR_CLOSE, raw/NONE
prices, and explicit Corporate Action accounting v1 are fixed. Corporate actions
must come from the bound Development Snapshot rather than current DataHub state.
The benchmark is `fully_invested_buy_and_hold@1.0.0` with target allocation 1.

## Development Dataset

The Development reservation binds Snapshot
`9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60`,
SPY/QQQ/IWM, technical context in 2009-12, and evaluation range
`[2010-01-01,2018-01-01)`. Instruments will be run and reported independently.
M1-18 does not open prices or execute the reserved experiment.

## Validation Reservation

Snapshot `1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`
and `[2018-01-01,2022-01-01)` remain `VALIDATION_RESERVED_UNOPENED`. Ordinary
Development access to either identity or interval fails closed. M1-18 and M1-19
must not expose a Validation strategy or benchmark result.

## Metrics

Primary mechanism metrics are regime transitions, short-cycle count and ratio,
round trips, average holding duration, turnover, execution cost, time invested,
and average capital deployed. A whipsaw is a closed cycle exiting within five
evaluation Bars. Economic metrics—total return, CAGR, max drawdown, volatility,
Sharpe, and dividend income—must be reported but are not the sole success rule.

## Selection Rule

At most one candidate may later advance to Validation. It must not increase regime
transitions, short-cycle ratio, turnover, or execution cost versus candidate 1.
Results are reported even when no candidate passes; there is no automatic PASS
threshold. Return or Sharpe cannot override mechanism failure.

## Multi-Instrument Rule

The required mechanism direction must hold on at least two of SPY, QQQ, and IWM,
with no obvious turnover or whipsaw explosion on any instrument. Per-instrument
results are mandatory and aggregate results cannot hide a failure.

## Anti-Leakage

The candidate set, fixed variables, metrics, and selection rule are frozen before
Development results. Validation remains inaccessible, no calendar or universe may
be changed after results, and no candidate may be added. The protocol itself does
not authorize a Provider call, real Backtest, Metrics calculation, or Snapshot.

## No Return Optimization

Candidate selection is mechanism-first, not a return or Sharpe competition. If
candidates 2 and 3 both meet the same objective, candidate 2 is preferred as the
smaller behavioral change. If all mechanism candidates are harmed, none advances.

## 2027 Protection

2027 remains `NOT_FETCHED / NOT_OBSERVED` and is protected as the future strict
holdout candidate. This protocol neither fetches, inspects, snapshots, nor runs any
2027 market data.
