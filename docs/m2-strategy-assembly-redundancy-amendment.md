# M2 Strategy Assembly Redundancy Amendment

## Status

**M2-03 BLOCKED_PRE_EXECUTION_NO_RESULT_EXPOSURE**

**M2-04 REDUNDANCY_RULE_PREREGISTERED**

This append-only amendment resolves the four warning names that M2-02
preregistered without deterministic operational definitions. It is frozen
before any Assembly Development bar, strategy path, diagnostic or performance
result is observed.

The original M2-02 Protocol remains immutable. Future M2-05 authority is the
combination of the original Protocol, this Amendment and the Effective
Protocol identity.

## M2-03 blocked-attempt evidence

M2-03 stopped at `PRE_EXECUTION_REDUNDANCY_RULE_GATE` with state
`ASSEMBLY_SELECTION_BLOCKED_BY_UNDERSPECIFIED_REDUNDANCY_RULE`.

The blocked-attempt Artifact records:

- no runtime or StrategyVersion was created;
- no Development bars were loaded;
- no strategy path, Backtest or diagnostic was generated;
- no performance, Result or Metrics object existed;
- no formal run, Evaluation or logical observation occurred;
- Validation and 2027 access remained zero.

Its exposure classification is
`NO_RESULT_BEARING_ASSEMBLY_DEVELOPMENT_EXPOSURE`, making an append-only
pre-observation amendment eligible.

## Preserved M2-02 authority

The Amendment does not alter the architecture, C0–C4, configuration hashes,
mechanism parameters, selection tree, datasets, comparisons, economic metrics
or execution/cost assumptions.

The original M2-02 Protocol Hash remains
`a873246a549ffccb0703a1837acb2633ee2e3548c915044fba75a4c85a172ac0`.

## Warning 1: excessive latch dependence

For each C4 Instrument:

`latch_dependence_ratio = latched_exit_execution_count / final_exit_transition_count`

A latched exit execution is a final OFF transition executed from an earlier
latched exit request once H2 holding eligibility is reached.

If there are no final exits, the ratio is zero. Counts must be non-negative and
latched executions cannot exceed final exits.

`EXCESSIVE_LATCH_DEPENDENCE = YES` exactly when the ratio is greater than
`0.50`. Equality at `0.50` is NO.

## Warning 2: duplicate suppression

For each C4 Instrument:

`DUPLICATE_SUPPRESSION = YES` exactly when
`duplicate_transition_request_count > 0`.

Zero is NO. A positive count is also a hard integrity failure, so
`ASSEMBLY_CANDIDATE_INVALID` takes precedence over warning-based selection.

## Warning 3: near-duplicate H1/H4 behavior

For each Instrument, C1 and C2 are compared for exact equality of:

- complete final-state sequence;
- complete target sequence;
- final transition locations.

The program-level warning is YES only when all three Instruments have exact
path identity. A 0/3, 1/3 or 2/3 match is reported descriptively but is NO.
“Small difference” or approximate equality cannot trigger this warning.

## Warning 4: pathological holding extension

For each Instrument:

`component_reference_holding = max(C2 average holding, C3 average holding)`

`holding_extension_ratio = C4 average holding / component_reference_holding`

If both the reference and C4 are zero, the ratio is one. If the reference is
zero and C4 is positive, the ratio is positive infinity.

`PATHOLOGICAL_HOLDING_EXTENSION = YES` exactly when the ratio is greater than
`2.00`. Equality at `2.00` is NO.

## Frozen threshold registry

| Rule | Frozen value |
|---|---:|
| excessive latch dependence | > 0.50 |
| pathological holding extension | > 2.00 |
| near-duplicate exact Instruments | 3 |
| duplicate transition request | > 0 |

These values were chosen structurally before any Assembly Development
observation. M2-05 cannot tune them from instrument distributions, quantiles,
means, standard deviations or performance.

## Aggregation

Excessive latch dependence, duplicate suppression and pathological holding
extension are Instrument-level warnings. Near-duplicate H1/H4 behavior is a
single program-level warning.

`C4_REDUNDANCY_WARNING = YES` when any Instrument-level warning or the
program-level warning is YES. There is no majority vote.

## Priority and selection

Priority is frozen as:

`IMPLEMENTATION / INTEGRITY INVALIDITY > REDUNDANCY WARNING > SELECTION > DESCRIPTIVE ECONOMICS`

Selection clarification:

- acceptable C4 with no warning selects C4;
- acceptable C4 with any warning requires `ASSEMBLY_REDESIGN_REQUIRED`;
- invalid/not-acceptable C4 with acceptable C2 and C3 requires redesign;
- only acceptable C2 selects C2;
- only acceptable C3 selects C3;
- no acceptable candidate selects `NONE`.

The four redundancy warnings block only automatic C4 selection. C2 and C3 must
still pass semantic and integrity requirements, but receive no new post-hoc
redundancy thresholds.

## Forbidden inputs

Redundancy decisions cannot read total return, CAGR, Sharpe, max drawdown,
ending equity, dividend income, Benchmark return, PnL, turnover or execution
cost. These rules are structural, not performance thresholds or statistical
tests.

## Effective Protocol

The Effective Protocol Hash is deterministically derived from exactly:

- the original M2-02 Protocol Hash;
- the M2-04 Amendment Hash.

Its state is
`ASSEMBLY_DEVELOPMENT_RESERVED_WITH_REDUNDANCY_AMENDMENT`.

M2-05 must bind and validate all three authorities: original Protocol,
Amendment and Effective Protocol.

## Zero-execution and protection audit

M2-04 has:

- Development and Validation bar access: 0
- performance access: 0
- Strategy runs, Backtests, Replays and Metrics: 0
- Provider calls and Snapshot delta: 0
- StrategyVersion and approval delta: 0
- PAPER/LIVE delta: 0
- logical Assembly Development observations: 0
- 2027 access: 0

The Assembly Development state remains `ASSEMBLY_DEVELOPMENT_NOT_OBSERVED`.
The next eligible task is M2-05 Strategy Assembly Development Execution; this
document does not execute or authorize it.
