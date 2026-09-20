# Exposure Control Development Protocol

## Hypothesis

Hypothesis 3 remains `Exposure Control`, hash
`1a9a9fdee69fad4b484184c3c1568588c425128b9a663b355d85d422d7c99085`,
status `PROPOSED`. The M1-16 Ledger statement remains verbatim:

> A predeclared exposure-control mechanism may preserve some risk reduction
> while making the opportunity cost of cash explicit.

## Semantic Specification

The concrete behavior comes from the
`M1-30_ARCHITECTURE_APPROVED_SEMANTIC_SUPPLEMENT`, not from original Ledger
text. Semantic Specification hash is
`8dd885e4b9042b10fe75a0ffc4d1e8ab0ba45f32b061414222a43f02f5ace62a`;
Readiness Amendment hash is
`6a765eaad5fb32105985d4e8eb9443f33e6b831ef37d9e2b39505ba455232a3e`.
M1-29 remains historically `NOT_READY`; the amended state is
`READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE`.

## Runtime

The independent runtime is
`simple_trend_filter_exposure_control_target_percent@1.0.0`. It changes only
`off_state_target_percent`. It does not modify the historical baseline runtime,
Signal Persistence runtime, or Holding Constraint runtime. The single governed
StrategyVersion is `f3053374-82c5-40a9-9385-cd06b75f1530` with status `TESTING`.

## Baseline

Candidate 0 is `FIXED_BASELINE`. ON maps to 1 and OFF maps to 0, matching the
frozen regime-to-target behavior of
`simple_trend_filter_target_percent@1.0.0`.

## Candidate Set

The complete frozen set is `{0, 0.25, 0.50}`, represented as Decimal:

- 0: `FIXED_BASELINE`
- 0.25: `MODEST_EXPOSURE_FLOOR`
- 0.50: `MODERATE_EXPOSURE_FLOOR`

The deterministic parameter hashes are:

- 0: `79965b164054a9f9b8cdadc18d5377c208a620a07e251212e5727f1a00711498`
- 0.25: `f5e79a33e33228832e0c3978214cd36fc92f4229bfbe0447e3f6bb6a4d4c19bf`
- 0.50: `2b0a235d2a0abbe30962b4e21038d60819cdac94c759ec0cb97b2567ede33be0`

## Why 0 / 0.25 / 0.50

Zero reproduces the frozen baseline. The 0.25 and 0.50 floors are a very small,
simple, bounded first-round set representing modest and moderate defensive
exposure. They were selected by mechanism design before Development, not from
historical returns.

## Why 0.75 Excluded

Although 0.75 is within the runtime's legal ratio domain, it is too close to
fully invested for the first round and would materially weaken identification
of whether some risk reduction is preserved. This is a design judgment, not a
performance judgment.

## Why 1.00 Excluded

At 1.00 both ON and OFF map to fully invested exposure, so regime has no effect.
That behavior is the separate frozen buy-and-hold Benchmark, not an Exposure
Control candidate.

## Regime Mapping

The raw rule remains `close > visible SMA5` for ON and OFF otherwise. ON maps to
1. OFF maps to the frozen candidate value. All candidates on the same instrument
must have identical raw transitions and identical ON/OFF bar counts.

## Initial OFF

If the first formal evaluation bar is OFF, the runtime immediately maps to 0,
0.25, or 0.50 for the corresponding candidate. A prior ON is not required.

## Path Independence

Target exposure depends only on the current raw regime and the frozen candidate.
The runtime has no confirmation, holding, volatility, drawdown, PnL, or adaptive
exposure state. Per-instrument last-emitted-target bookkeeping exists only to
suppress redundant same-state intents and cannot change the target mapping.

## Fixed Variables

SMA5, ON target 1, TARGET_PERCENT v1, NEXT_BAR_CLOSE, 0.001 proportional
commission, 5 bps adverse slippage, cost hash
`62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133`,
Adjustment NONE, corporate-action accounting v1, independent 10000 USD capital,
long-only, cash-only, no leverage, and no shorting are fixed.

## Dataset Status

Development is frozen to Snapshot
`9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60`,
evaluation `[2010-01-01, 2018-01-01)`, technical context 2009-12, and status
`MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET`. Validation identity is
`1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`
with status `MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET` and
`NOT_EXECUTED_FOR_EXPOSURE_CONTROL`.

## Cross-Hypothesis Contamination

The 2010-2017 and 2018-2021 ranges were already observed under Hypotheses 1 and
2 and are not globally unseen. Hypothesis 3 has not run on either range. 2025 is
consumed and 2026 is contaminated/partially evaluated.

## Primary Exposure Metrics

Future execution must report raw transition count, ON/OFF bar counts, average
target exposure, average/minimum/maximum capital deployed, average cash
fraction, time with nonzero market exposure, target changes, turnover, and
execution cost. Average target exposure, capital deployed, and cash fraction
are primary; binary time invested is insufficient for partial exposure.

## Opportunity-Cost Criterion

For each instrument, candidate total return must be greater than or equal to the
same-instrument Candidate 0 return. Equality is allowed. Highest return is not a
selection rule.

## Risk-Preservation Criterion

Both conditions are required relative to the fully invested Benchmark:

- candidate annualized volatility must be no greater;
- candidate max drawdown must be no worse, meaning its negative value must be
  greater than or equal to Benchmark drawdown.

## Tradeoff Decision

Per-instrument support requires correct mapping, return not below Candidate 0,
volatility no greater than Benchmark, and drawdown no worse than Benchmark.
Implementation anomalies are reported separately and block normal selection.
A candidate passes across instruments only with support on at least 2 of 3.

## Selection Rule

If only 0.25 passes, select 0.25. If only 0.50 passes, select 0.50. If both pass,
select 0.25 as the smaller behavioral change preserving more defensive cash. If
neither passes, select NONE. Return ranking, Sharpe, and CAGR cannot override.
Turnover, cost, and dividend income remain descriptive evidence.

## Anti-Combination

Signal Persistence and Holding Constraint are disabled. No combination or
dynamic volatility/drawdown/PnL targeting is authorized.

## Future 2027 Protection

2027 remains `NOT_FETCHED / NOT_OBSERVED` with zero Provider access and zero
metadata. The Protocol does not authorize future-data acquisition.

The immutable Protocol hash is
`9de9e7a593abf671cdfeca68b2db35290273c16d194464a482e1aa05b11336df`.
Its reservation state is `EXPOSURE_CONTROL_DEVELOPMENT_RESERVED`; no real
Development, Validation, Benchmark, Backtest, or Metrics execution occurred.
