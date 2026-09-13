# Holding Constraint Research Readiness

M1-23 activates only the research-readiness boundary for Hypothesis 2. It does
not implement Holding Constraint strategy behavior, choose candidate values,
create a StrategyVersion, or execute Development research.

## Identity and readiness

- Mechanism: `Holding Constraint`
- M1-16 hypothesis hash:
  `a383114b7db79f2c4bcb95066665b9437087da8f11b23386bf4afedcc784c6a2`
- Ledger hash:
  `5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb`
- Ledger status: `PROPOSED`
- Readiness state: `READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE`
- Readiness hash:
  `6edfe58c0f101ad25c9c3f6c414126c62a2191fe7d801ec67cd9119ed523f48f`

Readiness means only that the next milestone may freeze an independent
Development protocol. It does not mean the mechanism has been executed,
validated, approved, or made eligible for trading.

## Independent mechanism

The mechanism starts from
`simple_trend_filter_target_percent@1.0.0`: SMA period 5, target percent 1,
no Signal Persistence, baseline entry behavior, `NEXT_BAR_CLOSE`, the same
accounting, and execution-cost hash
`62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133`.

Only exit eligibility may change. Once LONG, a raw SMA regime transition to OFF
cannot produce an exit target while the position has fewer than the
preregistered minimum number of held formal evaluation bars. Once the minimum
has elapsed, the unchanged baseline exit rule resumes if the raw regime is
still OFF. The constraint never forces entry or permanent holding. Corporate
actions continue through the existing accounting path.

Holding Constraint must not be added to Candidate 2. A combination of
confirmation persistence and minimum holding would be a separate future
combination hypothesis requiring its own preregistration.

## Holding counter

The unit is one formal evaluation bar while the position is held. Counting
starts on the first formal evaluation bar after entry execution completes. The
entry execution bar does not count. Warmup bars, calendar days, and execution
delay do not add to the holding period.

The existing whipsaw definition remains a closed cycle exiting within five
evaluation bars after entry.

## Future candidate-design constraints

M1-23 deliberately does not freeze a candidate set. A later protocol must:

- include the baseline with no holding constraint;
- use a very small, bounded, mechanistically justified set;
- avoid a 1–20 grid;
- link choices to the existing five-evaluation-bar whipsaw definition;
- avoid choosing values from SPY, QQQ, or IWM historical returns; and
- freeze all candidates before Development execution.

## Dataset contamination

The Development Snapshot
`9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60`
is `REUSED_OBSERVED_RESEARCH_DATASET` for 2010–2017. The Validation Snapshot
`1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`
is `CROSS_HYPOTHESIS_OBSERVED_VALIDATION_DATASET` for 2018–2021. Both were
observed under Hypothesis 1 and are not globally unseen.

Reuse is permissible only after the Holding Constraint protocol is frozen and
only with this contamination disclosure. 2025 is
`EVALUATED / STRICT_HOLDOUT_CONSUMED`; 2026 is
`CONTAMINATED / PARTIALLY_EVALUATED`. 2027 remains the only globally
untouched future candidate at `NOT_FETCHED / NOT_OBSERVED`, with no local
price metadata and no access authorized.

## Zero-execution result

Provider calls, Strategy runs, Benchmark runs, Backtest delta, Metrics delta,
Snapshot delta, StrategyVersion delta, approval delta, and production side
effects are all zero.
