# M1 Research Program Synthesis

M1-47 synthesizes the frozen H1–H5 research records without running a Strategy,
Benchmark, Backtest, Replay, accounting path, metric calculation, Provider, or
Snapshot operation. The authority is the immutable Research Ledger and each
hypothesis's persisted synthesis and closure—not README summaries.

## Evidence taxonomy

| Class | Meaning |
|---|---|
| `REPLICATED_ACROSS_DEVELOPMENT_AND_HYPOTHESIS_SPECIFIC_VALIDATION` | Valid Development and valid hypothesis-specific Validation both support the mechanism. |
| `DEVELOPMENT_SUPPORTED_ONLY` | Development support exists without legal Validation confirmation. |
| `DEVELOPMENT_EVIDENCE_INSUFFICIENT_FOR_VALIDATION` | No candidate qualified for Validation. |
| `VALIDATION_INVALIDATED` | Validation was attempted but cannot yield a legal conclusion. |
| `UNSUPPORTED` | Reserved for explicit ordinary falsification or non-support. |

Engineering invalidation is not ordinary hypothesis falsification.

## H1–H5 final evidence matrix

| H | Mechanism | Frozen candidate | Development | Validation | Evidence class | Assembly status |
|---|---|---|---|---|---|---|
| H1 | Signal Persistence | `confirmation_bars=2` | 3/3 supported | 3/3 supported | `REPLICATED_ACROSS_DEVELOPMENT_AND_HYPOTHESIS_SPECIFIC_VALIDATION` | `ELIGIBLE_FOR_ASSEMBLY_CONSIDERATION` |
| H2 | Holding Constraint | `minimum_holding_bars=2` | 3/3 supported | 3/3 supported | `REPLICATED_ACROSS_DEVELOPMENT_AND_HYPOTHESIS_SPECIFIC_VALIDATION` | `ELIGIBLE_FOR_ASSEMBLY_CONSIDERATION` |
| H3 | Exposure Control | `NONE` | Opportunity direction supported; risk-preservation tradeoff insufficient | Not executed | `DEVELOPMENT_EVIDENCE_INSUFFICIENT_FOR_VALIDATION` | `INELIGIBLE_FOR_ASSEMBLY` |
| H4 | Turnover Control | `turnover_hysteresis_band_bps=25` | 3/3 supported | 3/3 `HYPOTHESIS_SPECIFIC_VALIDATION` | `REPLICATED_ACROSS_DEVELOPMENT_AND_HYPOTHESIS_SPECIFIC_VALIDATION` | `ELIGIBLE_FOR_ASSEMBLY_CONSIDERATION` |
| H5 | Economic Carry | `exit_continuity_grace_bars=1` | 3/3 supported | Invalidated after result-bearing exposure; conclusion `NONE` | `DEVELOPMENT_SUPPORTED_ONLY` + `VALIDATION_INVALIDATED` | `RESEARCH_ONLY_NOT_VALIDATED` |

Assembly eligibility is only permission for future M2 design consideration. It
is not Strategy Approval, and it does not require that any mechanisms be
combined.

## Anti-combination rule

```text
validated(H1)+validated(H2)+validated(H4)
!=
validated(H1+H2+H4)
```

Independent mechanism evidence is not additive combination evidence. Before
any combination run, M2 must freeze a separate Strategy Assembly Protocol and
evaluate interaction effects, overlapping statefulness, transition
interactions, turnover and cost, exposure changes, and risk profile.

## Economic evidence matrix

| H | Economic state | Benchmark context | Risk context | Cost context |
|---|---|---|---|---|
| H1 | `ECONOMICALLY_MIXED` | `DESCRIPTIVE_ONLY` | Mixed directional evidence | Transaction-cost evidence recorded |
| H2 | `ECONOMICALLY_MIXED` | `DESCRIPTIVE_ONLY` | Mixed directional evidence | Transaction-cost burden recorded |
| H3 | Opportunity supported; risk preservation insufficient | Fully invested Benchmark risk boundaries | Formal risk criterion not met | Descriptive, not a tradeoff pass condition |
| H4 | `ECONOMICALLY_POSITIVE_VS_BASELINE_BUT_BENCHMARK_LAGGING` | Fully invested Benchmark return higher in all six comparisons | Not a mechanism criterion | Turnover and execution cost strictly reduced |
| H5 | `DESCRIPTIVE_ONLY` | No new formal Benchmark runs | Not a mechanism criterion | Descriptive only |

Economic evidence does not change a frozen mechanism evidence class. Relative
improvement does not establish Benchmark superiority, a 15% return, future
profitability, or production suitability. Approximately 15% annualized return
remains an `ASPIRATIONAL_RESEARCH_TARGET`, not an acceptance criterion,
approval threshold, guarantee, or parameter-selection target.

## Dataset governance matrix

| Period | Role | Current state | Observed by |
|---|---|---|---|
| 2010–2017 | Development | `MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET` | H1, H2, H3, H4, H5 Development |
| 2018–2021 | Validation | `MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET` | H1, H2, H4 valid Validation; H5 failed-attempt exposure; H3 not executed |
| 2022 | Development | `OBSERVED / DEVELOPMENT` | M1-10 Development evidence |
| 2023 | Validation | `OBSERVED / VALIDATION` | M1-10 Validation evidence |
| 2024 | OOS | `OBSERVED / OOS` | M1-10 observed OOS evidence |
| 2025 | Strict holdout | `EVALUATED / STRICT_HOLDOUT_CONSUMED` | M1-14 and M1-15 |
| 2026 | Contaminated | `CONTAMINATED / PARTIALLY_EVALUATED` | M1-07 real-market smoke provenance |
| 2027 | Future candidate | `NOT_FETCHED / NOT_OBSERVED` | None |

Future unseen data is a `SCARCE_RESEARCH_RESOURCE`. The program decision is
`PRESERVE_2027_FOR_FUTURE_PREREGISTERED_STRATEGY_LEVEL_EVALUATION`. M1-47 does
not define a 2027 protocol and does not access 2027 data or metadata.

## M2 input registry

Eligible for consideration:

- H1 Signal Persistence: `confirmation_bars=2`
- H2 Holding Constraint: `minimum_holding_bars=2`
- H4 Turnover Control: `turnover_hysteresis_band_bps=25`

Excluded or research-only:

- H3 Exposure Control: ineligible
- H5 Economic Carry: research-only, not validated

The handoff also preserves baseline
`simple_trend_filter_target_percent@1.0.0`, execution-cost identity
`62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133`,
Corporate Action accounting v1, dataset contamination, and future-holdout
restrictions.
