# M1 to M2 Handoff

M2 inherits the immutable M1 research registry; it does not inherit a validated
combined strategy.

## Assembly inputs

Default assembly consideration is limited to:

- H1 Signal Persistence: `confirmation_bars = 2`
- H2 Holding Constraint: `minimum_holding_bars = 2`
- H4 Turnover Control: `turnover_hysteresis_band_bps = 25`

H3 Exposure Control is excluded. H5 Economic Carry remains a research-only
reference because its Validation was invalidated; it is not a default assembly
dimension.

The baseline remains `simple_trend_filter_target_percent@1.0.0`. Execution is
`NEXT_BAR_CLOSE`; sizing is `TARGET_PERCENT v1`; commission is 0.001
proportional; slippage is 5 bps adverse; adjustment is `NONE`; corporate-action
accounting is v1; the portfolio remains long-only, cash-only, without leverage
or shorting. Any change requires a new explicit protocol.

## Combination governance

`validated(H1)+validated(H2)+validated(H4)!=validated(H1+H2+H4)`

M2 must define Strategy Assembly Design and interaction semantics before any
evaluation. It must characterize mechanism interaction, transition ordering,
conflicting delays, turnover, costs, exposure, and risk. Automatic full
combination and broad combination grid search are prohibited.

## Dataset governance

- 2010–2017: `MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET`
- 2018–2021: `MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET`, including the H5
  failed result-bearing exposure
- 2024: existing authoritative `OBSERVED / OOS` state
- 2025: `EVALUATED / STRICT_HOLDOUT_CONSUMED`
- 2026: `CONTAMINATED / PARTIALLY_EVALUATED`
- 2027: `NOT_FETCHED / NOT_OBSERVED`

Observed datasets may support assembly design, interaction analysis, and
engineering verification. Their outputs may not be called globally unseen,
strict holdout, or final out-of-sample proof.

2027 is a `SCARCE_FUTURE_STRATEGY_LEVEL_HOLDOUT_CANDIDATE`, not an automatic
next test set. It requires separate preregistration before any use.

## Objective and next milestone

The M2 objective is
`ASSEMBLE_AND_CHARACTERIZE_INTERACTIONS_AMONG_REPLICATED_MECHANISMS_WITHOUT_OVERFITTING`.
The 15% annualized-return target is aspirational only and cannot become a
selection, grid-search, approval, or holdout-rescue target.

The reserved next milestone is `M2-01 Strategy Assembly Architecture &
Interaction Semantics`. M1-48 does not execute it.
