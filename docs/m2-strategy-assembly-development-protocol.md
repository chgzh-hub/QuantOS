# M2 Strategy Assembly Development Protocol

## Status

**M2-02 PREREGISTERED — NO ASSEMBLY BACKTEST EXECUTED**

Protocol state: `ASSEMBLY_DEVELOPMENT_RESERVED`.

This document freezes the first M2 assembly experiment before any assembled
strategy result is observed. It does not approve a strategy, authorize paper or
live trading, or make a performance claim.

## Authority

The protocol binds these immutable authorities:

- M1→M2 handoff:
  `cc6cb1631309d016546d15c848bbb7e012625361b08ff6e7ab55ac9ed05fc118`
- M2-01 architecture decision:
  `3c7bda7df841a0738644166f2be33e66d3964dadebdf1f05647c83a83ff1b6b7`
- M2-01 semantic specification:
  `6495a87f912be8e8259e57b2cba81ec6ea9a41c7ff6bfa51874b656a452653bc`
- selected architecture: `H4_THEN_H1_THEN_H2`

The frozen layer order is:

`Raw SMA Regime → H4 → H1 → H2 → Final Strategy State → TARGET_PERCENT → Execution`

## Eligible and excluded mechanisms

Only the independently replicated M1 mechanisms are eligible:

- H1 Signal Persistence: `confirmation_bars = 2`
- H2 Holding Constraint: `minimum_holding_bars = 2`
- H4 Turnover Control: `turnover_hysteresis_band_bps = 25`

H3 is `INELIGIBLE_FOR_ASSEMBLY`. H5 is
`RESEARCH_ONLY_NOT_VALIDATED`. Neither can appear in a formal M2-02
configuration.

## Frozen formal configuration set

| Code | Identity | Enabled mechanisms |
|---|---|---|
| C0 | BASELINE | none |
| C1 | H4_ONLY | H4 |
| C2 | H4_PLUS_H1 | H4, H1 |
| C3 | H4_PLUS_H2 | H4, H2 |
| C4 | H4_PLUS_H1_PLUS_H2 | H4, H1, H2 |

Each configuration receives a deterministic hash binding the architecture
version, exact mechanisms and parameters, layer order, baseline identity, and
execution/cost/accounting assumptions.

H4 is the first-round anchor because M1 replicated the mechanism, observed
positive baseline-relative economics, and established its direct relationship
to transition and turnover noise. This is an architecture anchor, not a
best-mechanism ranking.

H1-only and H2-only are historical M1 references and are not rerun. H1+H2
without H4 is outside the frozen architecture-consistent first-round path.

## Frozen interaction questions

- Q1, C2 vs C1: does adding H1 reduce transition noise without state
  inconsistency?
- Q2, C3 vs C1: does adding H2 reduce short-holding/exit churn without changing
  entry semantics?
- Q3, C4 vs C1: is the complete state machine stable, explainable and free from
  interaction anomalies?
- Q4, C4 vs C2 and C4 vs C3: does the complete combination show non-additive
  interaction effects?

## Diagnostics and integrity

Primary diagnostics are raw, H4, H1-confirmed and final transition counts; H2
blocked exits; latched and cancelled exits; average holding duration; time
invested; turnover; and execution cost.

The following integrity values must all be zero:

- impossible transitions
- stale latches
- invalid holding-age transitions
- duplicate transition requests
- target/state desynchronization
- state-reset anomalies

Every candidate must also preserve the baseline/feature-flag contract, use no
future information, depend on neither H3 nor H5, and derive its target only from
the final strategy state. Any violation is
`ASSEMBLY_IMPLEMENTATION_ANOMALY` and makes the candidate
`ASSEMBLY_CANDIDATE_INVALID`.

Total return, CAGR, max drawdown, annualized volatility, Sharpe, ending equity
and dividend income are `DESCRIPTIVE_ONLY`. They cannot rescue an invalid
candidate and have no pass threshold in this protocol.

## Frozen comparisons and selection

The only formal comparisons are:

- C1 vs C0
- C2 vs C1
- C3 vs C1
- C4 vs C1
- C4 vs C2
- C4 vs C3

Selection is governance for a next-stage candidate, not Strategy Approval:

1. acceptable C4 without a redundancy warning selects C4;
2. invalid C4 with acceptable C2 and C3 requires
   `ASSEMBLY_REDESIGN_REQUIRED`, not performance ranking;
3. only acceptable C2 selects C2;
4. only acceptable C3 selects C3;
5. no acceptable candidate selects `NONE`.

Excessive latch dependence, duplicate suppression, near-duplicate H1/H4
behavior, or pathological holding extension produces an
`ASSEMBLY_REDUNDANCY_WARNING`. Such a warning blocks automatic C4 selection.

## Dataset governance

The future assembly Development identity is the existing 2010–2017 Snapshot,
classified `MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET`. Any later evidence is
only `ASSEMBLY_DEVELOPMENT_EVIDENCE`, not clean development evidence.

The existing 2018–2021 Snapshot is identity-bound only. M2-02 does not access
it; any assembly-level Validation use requires a separate preregistration.

The protected 2027 state remains `NOT_FETCHED / NOT_OBSERVED`. M2-02 performs
only a manifest-metadata absence check and does not obtain or inspect 2027 data.

## Future execution matrix

A future M2 execution may run SPY, QQQ and IWM across C0–C4:

- 15 formal Strategy runs
- 15 deterministic replays
- expected Backtest delta: 30
- new Benchmark runs: 0

Historical Benchmark context may be cited later, but the first-round question is
assembled interaction versus the baseline and H4 anchor.

## No-grid and no-rescue rules

After preregistration, it is prohibited to change H1, H2 or H4 parameter values;
add H3, H5 or another mechanism; reorder layers; expand combinations; add a
result-driven comparator; or perform a grid search.

If C4 fails, return, Sharpe or cost cannot rescue it. Changing parameters or
mechanisms requires a separately preregistered architecture redesign.

## Zero-execution audit

M2-02 freezes models, an immutable Artifact and tests only:

- Strategy runs: 0
- Backtests: 0
- Replays: 0
- Metrics runs: 0
- Provider calls: 0
- Snapshot delta: 0
- Approval delta: 0
- PAPER/LIVE delta: 0
- 2027 access: 0

The next possible milestone is
`M2-03 Strategy Assembly Development Execution`; this document does not
execute or authorize it.
