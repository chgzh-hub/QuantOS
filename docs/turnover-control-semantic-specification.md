# Turnover Control Semantic Specification

M1-34 freezes the architecture-approved meaning of Hypothesis 4 without
running market research. It does not rewrite the M1-16 Ledger or replace the
M1-33 `NOT_READY` Artifact.

## Ledger-Sourced Authority

The authoritative fourth hypothesis remains `Turnover Control`, hash
`a63b046fbf587a0a9f2aa6fbd9214397a2e869b863306bc80017a7a4c06c92e8`,
priority 4, status `PROPOSED`. The M1-16 Ledger statement remains verbatim:

> A structural turnover-control mechanism may reduce the economic drag of
> repeated transitions under unchanged cost assumptions.

The original falsifiable prediction also remains verbatim:

> Under identical commission and slippage assumptions on predeclared
> independent data, a turnover-control-only variant lowers both turnover and
> execution cost; failure on either falsifies the claim.

The Ledger hash is
`5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb`.

## Architecture-Approved Semantic Supplement

The details below are introduced by
`M1-34_ARCHITECTURE_APPROVED_SEMANTIC_SUPPLEMENT`. They were not present in
the M1-16 Ledger.

Turnover Control v1 is `SYMMETRIC_SMA_HYSTERESIS_BAND`. Its only changed
dimension is `turnover_hysteresis_band_bps`: a non-negative integer number
of basis points defining a symmetric transition threshold around visible
SMA5. Baseline is exactly 0 bps. M1-34 selects no nonzero candidate.

The controlled object is `RAW_REGIME_TRANSITION_ELIGIBILITY`. The mechanism
belongs to the `STATEFUL_SIGNAL_REGIME_LAYER`; the execution engine,
position sizing, portfolio risk, and cost-aware order layers are unchanged.

## Decimal Threshold Contract

Financial comparisons use Decimal semantics:

```text
band_ratio = turnover_hysteresis_band_bps / 10000
upper_threshold = visible_SMA5 * (1 + band_ratio)
lower_threshold = visible_SMA5 * (1 - band_ratio)
```

Float-driven regime decisions are prohibited.

## Regime Transition Contract

For current regime `OFF`:

```text
close > upper_threshold  => ON
close <= upper_threshold => OFF
```

For current regime `ON`:

```text
close <= lower_threshold => OFF
close > lower_threshold  => ON
```

Upper-threshold equality remains OFF. Lower-threshold equality transitions to
OFF. With a positive band, the interval
`lower_threshold < close <= upper_threshold` is a deadband in which the
previous regime can be preserved.

## Baseline Equivalence

At 0 bps, upper and lower thresholds both equal visible SMA5. Both prior
states therefore reduce to the original rule:

```text
close > visible SMA5  => ON
close <= visible SMA5 => OFF
```

The contract requires equality of the complete raw regime sequence, not only
of final return. Synthetic Decimal sequence tests verify this bar by bar.

## Initial State and Warmup

Formal evaluation begins with `regime_state=OFF`. Warmup computes SMA history
only. It cannot create formal transitions, positions, intents, trades, strategy
state advancement, or formal metrics. The first formal evaluation bar applies
the OFF-state rule.

## Target, Entry, and Exit Semantics

Target mapping remains:

- `ON -> TARGET_PERCENT=1`
- `OFF -> TARGET_PERCENT=0`

Entry remains OFF-to-ON followed by target 1. Exit remains ON-to-OFF followed
by target 0. Turnover Control changes only the distance required for the raw
regime transition; partial exposure and dynamic targets are prohibited.

## State and Dependency Boundary

The sole strategy-state dependency is the previous `ON` or `OFF` regime.
There are no counters, timers, confirmations, pending regimes, holding age,
cooldowns, schedules, PnL state, volatility state, turnover budget, cost
budget, or portfolio-state input.

Runtime cost dependency is `NONE`; costs are future evaluation outputs only.
Explicit time dependency and portfolio-state dependency are also `NONE`.

Signal Persistence, Holding Constraint, Exposure Control, cooldown control,
rebalance-frequency control, order-size thresholds, and cost-aware execution
gates are all disabled.

## Future Metrics and Candidate Boundary

A future protocol may consider raw transition counts, OFF-to-ON and ON-to-OFF
counts, round trips, turnover, execution cost, average holding duration, time
invested, and average capital deployed. Economic metrics may be recorded, but
M1-34 creates no performance threshold.

A later Development Protocol Freeze must include baseline 0 and only a small,
bounded, symmetric, interpretable set of positive integer candidates. Values
must be selected from mechanism considerations and frozen before real
Development. Broad grids and selection from prior return or cost results are
prohibited.

## Dataset and Future-Data Status

Development Snapshot
`9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60`
is observed by Hypotheses 1, 2, and 3. Validation Snapshot
`1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6`
is observed by Hypotheses 1 and 2. Neither is globally unseen, and Hypothesis 4
has not executed.

2025 is consumed, 2026 is contaminated/partially evaluated, and 2027 remains
`NOT_FETCHED / NOT_OBSERVED` with zero metadata and no Provider access.

M1-34 performs no Strategy, Benchmark, Backtest, Metrics, Snapshot,
StrategyVersion, Approval, or production operation.

The immutable specification hash is
`128c0e40988fcb88c0a7e25654ac29d2538d868aa01a9bbb3794aaed8aa49cc1`.
