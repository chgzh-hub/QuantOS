# 2025 Strict Holdout Execution

## Purpose

M1-14 formally opens the pre-registered 2025 SPY/ARCX holdout exactly once. It
executes the frozen benchmark and strategy against the already-qualified frozen
Snapshot and records only the metrics and comparisons declared before the data
was acquired.

This is a research result, not a promise of future performance, an investment
recommendation, or authorization for paper or live trading.

## Protocol

The execution is bound to Protocol Hash
`cdbd159e17191172f9926b83a373a466c7322757a85c0134bbdba71f1c631fa8`
and Protocol Artifact Hash
`2105d0f3e22fb0281ccb4e67bc415fec2e29c2f59f75c21f3fd7ff2553a96cda`.
The evaluation interval is the half-open UTC range from 2025-01-01 through
2026-01-01. Instrument, runtimes, parameters, costs, sizing, execution,
accounting, metrics, comparison fields, and interpretation constraints remain
frozen.

## Bound Dataset

The only permitted market-data input is Snapshot
`4346fbf7-6943-4652-ad94-a15abb75d5f4`, Snapshot Hash
`cf7b26e4995e08f79739dd1b0091a3724c614d43eeae3beca7f492d45212b87e`,
Qualification Hash
`b3bae7521455832558139d020d4e14fba5c9a901ae24ed7406456922b056bf45`,
and Bound Dataset Hash
`b2c34392e4b2f8352cac70fbcfb085b0159ae30f49e23dc278e48c8e195e2a62`.
Formal execution and reload are offline and do not fall back to the current
DataHub or any market-data Provider.

## Sealed Execution

An immutable execution seal is created before the first formal evaluation Bar.
The benchmark runs first to match the pre-registration, but its performance is
not exposed while the strategy is pending. A completed result becomes visible
only after benchmark, strategy, metrics, and comparison all succeed.

## Authorization

`BoundHoldoutExecutionAuthorization` is a dedicated, immutable permission for
the exact Protocol, Bound Dataset, Snapshot, qualification, SPY/ARCX identity,
2025 range, governed versions, execution cost identity, and sizing semantics.
It is not a general research bypass and cannot be reused for another symbol,
range, Snapshot, or Protocol. Ordinary research remains blocked by the holdout
guard.

## Lifecycle

The successful formal pair, metrics, comparison, immutable result, and single
observation transition the holdout from `FETCHED_NOT_EVALUATED` to `EVALUATED`.
The original `RESERVED_UNOBSERVED` reservation remains intact as historical
proof of the pre-execution state.

## Incomplete Attempt

The attempt record is written before evaluation starts. If benchmark, strategy,
metrics, comparison, result persistence, or observation persistence fails, the
workflow cannot claim a completed evaluation. Once evaluation has begun, the
lifecycle is `EVALUATION_ATTEMPTED_INCOMPLETE`; it must not revert to an
unobserved state or expose a partial completed result.

## Benchmark

The benchmark is `fully_invested_buy_and_hold@1.0.0`, governed by
StrategyVersion `491fb4ce-fa52-4018-964d-43b77c5b13de`. It requests a 100%
target allocation once, then holds. Dividend cash is not automatically
reinvested.

## Strategy

The strategy is `simple_trend_filter_target_percent@1.0.0`, governed by
StrategyVersion `b5c3f250-fc08-4d6f-a9f6-5b9704d8f778`, with frozen parameters
`sma_period=5` and `target_percent=1`. No post-observation retuning or alternate
holdout run belongs to M1-14.

## Costs

Both independent portfolios start with USD 10,000. Execution is
`NEXT_BAR_CLOSE`; sizing is long-only, cash-only `TARGET_PERCENT` version 1.
Commission is 0.001 proportional and slippage is 5 bps adverse, bound by Cost
Hash `62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133`.

## Corporate Actions

Raw/NONE prices use explicit Corporate Action accounting version 1. The frozen
2025 evaluation schedule contains four cash-dividend facts. Dividend income is
portfolio cash and is not trade realized PnL.

## Deterministic Replay

After the first complete observation, one identical replay verifies
reproducibility. Replay uses different Backtest Run IDs but the same frozen
inputs and economic hashes. It does not create another first-observation record
and is not a second unseen OOS experiment.

## Interpretation

The formal report records only pre-registered benchmark facts, strategy facts,
capital-allocation facts, Corporate Action facts, costs, and the eight declared
strategy-minus-benchmark comparisons. It does not add post-hoc metrics, apply a
performance pass/fail label, compare against a return target, or select new
parameters.

## No Approval

M1-14 does not approve or reject a StrategyVersion and does not grant paper or
live eligibility. Strategy governance remains `TESTING`, and human approval is
still mandatory for any future governance change.
