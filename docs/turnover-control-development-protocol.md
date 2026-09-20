# Turnover Control Development Protocol

## Hypothesis

Hypothesis 4 is `Turnover Control`, hash
`a63b046fbf587a0a9f2aa6fbd9214397a2e869b863306bc80017a7a4c06c92e8`,
status `PROPOSED`, fourth in the M1-16 Ledger.

## Ledger Prediction

The original falsifiable prediction remains verbatim:

> Under identical commission and slippage assumptions on predeclared
> independent data, a turnover-control-only variant lowers both turnover and
> execution cost; failure on either falsifies the claim.

This is the highest formal Development constraint.

## Semantic Specification

M1-34 defines `SYMMETRIC_SMA_HYSTERESIS_BAND` with only
`turnover_hysteresis_band_bps` changing. Semantic Specification hash is
`128c0e40988fcb88c0a7e25654ac29d2538d868aa01a9bbb3794aaed8aa49cc1`;
Readiness Amendment hash is
`219221d4ebb8c8bcecbd4f447d3a6995b48da8aac00e93fcbfaab49311518d95`.
M1-33 remains historically `NOT_READY`; current readiness is
`READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE`.

## Runtime

The independent runtime is
`simple_trend_filter_turnover_hysteresis_target_percent@1.0.0`. It accepts only
`sma_period=5` and a nonnegative integer `turnover_hysteresis_band_bps`.
The single governed StrategyVersion is
`b4b43e24-dd93-4d8b-aca9-f8839b1dd23d`, status `TESTING`.

## Candidate Set

The complete formal set is integer bps `{0, 25, 50}`:

- 0: `FIXED_BASELINE`
- 25: `MODEST_HYSTERESIS_BAND`
- 50: `MODERATE_HYSTERESIS_BAND`

Parameter hashes are respectively
`c903d37ef5108ce32bfd4698fb46f2a2db3c5c86398a7ec82deb7a37d24004df`,
`249fd9a4beaab7f8bb5fbe19ae0d2472020a6ea7ecaf5409feb881cc8c49bcce`,
and `afd20bf352c41409ab0fdcd155be7892cc927f6a0d597fdc1480fd670d159d06`.

## Why 25 / 50

25 and 50 bps are a small, bounded, symmetric, interpretable first-round set.
They were chosen by mechanism design before Development, not from turnover,
cost, return, or Sharpe observations.

## Why 100 Excluded

100 bps is excluded because a substantially wider deadband may alter regime
lifecycles and weaken identification of whether small hysteresis is sufficient.
This is a mechanism-design boundary, not a performance judgment.

## Zero-Band Baseline

Candidate 0 must reproduce the complete formal raw regime sequence of
`simple_trend_filter_target_percent@1.0.0`, including first evaluation,
equality cases, every transition, and final state. Approximate return equality
is insufficient.

## Hysteresis Formulas

All calculations use `Decimal`:

```text
band_ratio = Decimal(bps) / Decimal("10000")
upper = visible_SMA5 * (1 + band_ratio)
lower = visible_SMA5 * (1 - band_ratio)
```

## Equality Semantics

From OFF, only `close > upper` transitions to ON, so upper equality stays OFF.
From ON, `close <= lower` transitions to OFF, so lower equality exits.

## Initial State

Every instrument begins formal evaluation in OFF. Warmup does not advance the
regime state.

## State Dependence

Only previous ON/OFF regime per symbol and exchange is allowed. No confirmation,
holding, cooldown, turnover, cost, volatility, exposure, PnL, equity, drawdown,
position-age, or trade-price state is permitted.

## Anti-Combination

Signal Persistence, Holding Constraint, Exposure Control, cooldown, rebalance
frequency control, and cost-aware execution are disabled. ON maps to target 1
and OFF to 0; partial exposure is prohibited.

## Dataset Status

Future Development is frozen to Snapshot
`9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60`,
evaluation `[2010-01-01, 2018-01-01)`, technical context 2009-12, status
`MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET`. Hypothesis 4 has not executed.
Validation identity is
`1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`,
status `MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET`.

## Cross-Hypothesis Contamination

2010-2017 was observed by Hypotheses 1, 2, and 3. 2018-2021 was observed by
Hypotheses 1 and 2. These ranges are not globally unseen. 2025 is consumed;
2026 is contaminated/partially evaluated. Hypothesis 4 has not executed on
Development or Validation.

## Development Matrix

Future M1-36 may run exactly SPY, QQQ, and IWM independently with each of
0, 25, and 50 bps: nine Strategy runs, each with independent 10000 USD.
Three independent `fully_invested_buy_and_hold@1.0.0` runs may provide economic
context only. They are not the Ledger comparator.

## Primary Metrics

Every future Strategy run must record raw transitions, OFF→ON transitions,
ON→OFF transitions, round trips, average holding duration, time invested,
average capital deployed, turnover, and execution cost. Directional counts
must differ by at most one. A positive-band transition count cannot exceed a
transitioning baseline without an implementation anomaly.

## Turnover Criterion

For each candidate and instrument, `candidate turnover < baseline turnover` is
required. Equality fails because the Ledger says “lowers.”

## Execution Cost Criterion

For each candidate and instrument,
`candidate execution_cost < baseline execution_cost` is required. Equality
fails.

## Per-Instrument Claim

Support requires no implementation anomaly plus both strict turnover and strict
execution-cost reduction. Failure of either economic-drag dimension means
`TURNOVER_CONTROL_CLAIM_NOT_SUPPORTED`.

## Across-Instrument Criterion

A nonzero candidate passes only if at least two of SPY, QQQ, and IWM support the
claim.

## Selection Rule

If only 25 passes, select 25. If only 50 passes, select 50. If both pass, select
25 as the smaller structural change. If neither passes, select NONE. Any
implementation anomaly fails closed. Lower turnover or lower cost for 50 cannot
override the smaller-change rule.

## Economic Metrics Role

Total return, CAGR, max drawdown, annualized volatility, Sharpe, dividend income,
and ending equity are `DESCRIPTIVE_ONLY`. They cannot change formal claim or
candidate selection.

## Validation Protection

Validation is `NOT_EXECUTED_FOR_TURNOVER_CONTROL`. This Protocol authorizes no
Validation strategy or Benchmark execution.

## Future 2027 Protection

2027 remains `NOT_FETCHED / NOT_OBSERVED`, with zero metadata and zero Provider
access. The Protocol authorizes no future-data request.

The immutable Protocol hash is
`b7813f6549d535e7e3f13dde778fda9694999ceb29286eee0d789c1815b8dd9b`.
Its state is `TURNOVER_CONTROL_DEVELOPMENT_RESERVED`; no real Development,
Validation, Benchmark, Backtest, Metrics, or Snapshot execution occurred.
