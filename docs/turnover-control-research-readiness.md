# Turnover Control Research Readiness

## Ledger Identity

The exact fourth hypothesis loaded from the immutable M1-16 Research
Hypothesis Ledger is `Turnover Control`:

- Hypothesis hash:
  `a63b046fbf587a0a9f2aa6fbd9214397a2e869b863306bc80017a7a4c06c92e8`
- Ledger status: `PROPOSED`
- Priority/order: `4`
- Ledger hash:
  `5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb`

## Original Statement

> A structural turnover-control mechanism may reduce the economic drag of
> repeated transitions under unchanged cost assumptions.

## Original Mechanism

The exact Ledger mechanism description is `Turnover Control`. The name is
not an executable semantic specification and must not be interpreted as a
cooldown, no-trade band, cost threshold, minimum order size, hysteresis, or
rebalance frequency.

## Falsifiable Prediction

> Under identical commission and slippage assumptions on predeclared
> independent data, a turnover-control-only variant lowers both turnover and
> execution cost; failure on either falsifies the claim.

## Independence

Turnover Control is required to remain independent of Signal Persistence,
Holding Constraint, and Exposure Control. It does not inherit
`confirmation_bars=2`, `minimum_holding_bars=2`, or any nonzero
`off_state_target_percent`. No combination hypothesis is authorized.

## Baseline

The baseline is `simple_trend_filter_target_percent@1.0.0`, sourced from the
M1-16 Ledger experiment fixed variables. M1-32 results did not redefine this
baseline.

## Changed Dimension

The Ledger does not identify an executable single changed dimension. It is
therefore frozen as `UNRESOLVED_HYPOTHESIS4_CHANGED_DIMENSION`; M1-33 does
not invent one.

## Unresolved Semantics

Only independence from prior hypotheses is resolved. The following remain
unresolved:

- the unique control variable;
- whether the controlled object is signal, target, order, or execution;
- entry semantics;
- exit semantics;
- target-exposure semantics;
- time dependence;
- cost dependence;
- portfolio-state dependence; and
- the signal/execution-layer boundary.

The Ledger has a falsifiable direction, but these missing boundaries prevent
an unambiguous Development protocol.

## Candidate Design Constraints

No candidate values were selected. A future architecture-level semantic
supplement must first define exactly one turnover-control variable, its layer,
and its entry, exit, target, time, cost, and portfolio-state semantics. It
must not infer a mechanism from the name or from observed M1-32 turnover,
cost, or return, and must keep the previous three mechanisms disabled.

Candidate selection belongs to a later Development Protocol Freeze only after
readiness has been re-established.

## Dataset Contamination

The potential Development Snapshot
`9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60`
is `MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET`: 2010–2017 has been observed
by Hypotheses 1, 2, and 3. Hypothesis 4 has not executed.

The potential Validation Snapshot
`1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`
is `MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET`: 2018–2021 has been
observed by Hypotheses 1 and 2; Hypothesis 3 did not enter Validation and
Hypothesis 4 has not executed. Neither Snapshot is globally unseen.

The contamination map remains:

- 2010–2017: `OBSERVED_BY_HYPOTHESES_1_2_3`;
- 2018–2021: `OBSERVED_BY_HYPOTHESES_1_2`;
- 2025: `EVALUATED / STRICT_HOLDOUT_CONSUMED`;
- 2026: `CONTAMINATED / PARTIALLY_EVALUATED`; and
- 2027: `NOT_FETCHED / NOT_OBSERVED`.

## Future 2027

2027 is protected future data. Local price metadata count is zero. M1-33 made
no Provider request and performed no read, Snapshot, strategy, Benchmark,
Backtest, or evaluation involving 2027.

## Readiness Decision

The fail-closed decision is `NOT_READY`.

The Ledger supplies an exact identity, statement, baseline, and falsifiable
direction, but it does not supply a sufficiently specific executable
mechanism, unique variable, changed dimension, or layer and state semantics.
No candidate values were selected and no real research was executed.

The immutable local governance Artifact is
`data/parquet/research/m1-33/turnover_control_readiness.json`, linked to the
Hypothesis 3 closure. Its deterministic readiness hash is
`43fb54ce0d01acef6183b6cda7caf83d742375ba8054b82f6d600c1ad28c9c3f`.
Reload and tamper detection are enforced.

The next stage is not authorized. An architecture-level semantic supplement
must resolve the listed ambiguity before a Development Protocol Freeze can be
considered.
