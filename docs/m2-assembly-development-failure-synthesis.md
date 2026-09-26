# M2 Assembly Development Failure Synthesis

## Closure Decision

M2-05 remains `FAILED_CLOSED`. M2-05R established uncertain Development
exposure and no clean-retry eligibility. M2-06 therefore freezes:

`ASSEMBLY_DEVELOPMENT_EMPIRICAL_EVIDENCE_INVALIDATED_BY_UNCERTAIN_EXPOSURE`

and closes the first cycle as:

`M2_ASSEMBLY_DEVELOPMENT_CYCLE_1_CLOSED_WITHOUT_VALID_EMPIRICAL_SELECTION`

The cycle will not be reopened. There is no legitimate M2-05 Evaluation,
Replay, candidate result, or recovered hidden result.

## Authority Chain

The synthesis binds the immutable M1-to-M2 handoff, M2-01 architecture and
semantic specification, M2-02 original protocol, M2-04 amendment and effective
protocol, M2-05 code provenance, and all three M2-05R artifacts.

The M2-05R classification remains:

- exposure: `ASSEMBLY_DEVELOPMENT_EXPOSURE_UNCERTAIN`
- logical state: `ASSEMBLY_DEVELOPMENT_ATTEMPT_EXPOSED`
- clean retry: `NOT_ELIGIBLE_FOR_CLEAN_RETRY`
- TypeError: `UNRESOLVED_ENGINEERING_DEFECT`

## Evidence Boundary

`EMPIRICALLY_SELECTED_ASSEMBLY_CANDIDATE = NONE`

No C2, C3, or C4 configuration is selected, empirically supported, validated,
ranked, or preferred by performance. The absence of a valid Development
Evaluation also does not falsify the frozen architecture.

M2-01's `H4_THEN_H1_THEN_H2` remains an
`ARCHITECTURE_SEMANTIC_DECISION`; it is not an empirically validated assembly.
The individual H1, H2, and H4 evidence remains intact, subject to:

```text
validated(H1) + validated(H2) + validated(H4)
!= validated(H1+H2+H4)
```

## Dataset Governance

| Period | Authoritative state | Assembly use |
| --- | --- | --- |
| 2010–2017 | `MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET` | `ASSEMBLY_FAILED_ATTEMPT_EXPOSED_OR_UNCERTAIN`; engineering only |
| 2018–2021 | `MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET` | no clean Assembly Validation; engineering only |
| 2022 | `OBSERVED / DEVELOPMENT` | observed; engineering only |
| 2023 | `OBSERVED / VALIDATION` | observed; engineering only |
| 2024 | `OBSERVED / OOS` | observed; engineering only |
| 2025 | `EVALUATED / STRICT_HOLDOUT_CONSUMED` | consumed; engineering only |
| 2026 | `CONTAMINATED / PARTIALLY_EVALUATED` | contaminated; engineering only |
| 2027 | `NOT_FETCHED / NOT_OBSERVED` | protected; unavailable for M2-05 repair |

The current availability assessment is:

`NO_CLEAN_EXISTING_DATASET_AVAILABLE_FOR_NEW_ASSEMBLY_EMPIRICAL_SELECTION`

Observed data may support debugging, deterministic reproduction, correctness,
equivalence, and integration testing under the label
`ENGINEERING_ONLY_OBSERVED_DATA`. Such use cannot produce Development,
Validation, candidate-support, or economic-selection evidence.

No period may be manufactured into a holdout by slicing 2010–2017, renaming
2018–2021, reusing 2024–2026, changing the instrument subset, or moving period
boundaries after the failed attempt.

## Research and Engineering Tracks

Assembly Research is:

`BLOCKED_PENDING_NEW_PREREGISTERED_EVIDENCE_OPPORTUNITY`

Assembly Engineering may continue without performance evidence. Runtime
correctness, state ownership, latch semantics, baseline/H4 equivalence,
determinism, serialization, restart/recovery, and integration APIs may be
developed and tested. This work must not generate strategy-performance claims.

## Engineering Configuration Registry

| Config | Research state | Engineering state |
| --- | --- | --- |
| C0 | `NOT_A_CANDIDATE` | `BASELINE_REFERENCE` |
| C1 | `NOT_SELECTED` | `H4_REFERENCE` |
| C2 | `NOT_EVALUATED_VALIDLY` | `COMPONENT_REFERENCE` |
| C3 | `NOT_EVALUATED_VALIDLY` | `COMPONENT_REFERENCE` |
| C4 | `NOT_EVALUATED_VALIDLY` | `ENGINEERING_REFERENCE_ONLY` |

C4 is permitted solely as `MAXIMAL_INTEGRATION_SURFACE_REFERENCE`. It covers
H4 state, H1 pending confirmation, H2 holding age, latch, cancellation, and
final target mapping. Return, Sharpe, cost, and all other economic values play
no role in this engineering designation.

## StrategyVersion Governance

`simple_trend_filter_assembled_target_percent@1.0.0` and its `TESTING`
StrategyVersion remain present with
`FAILED_DEVELOPMENT_ATTEMPT_PROVENANCE`. M2-06 neither deletes nor changes the
version and does not decide whether a future non-semantic fix keeps the version
or receives an engineering patch identity.

## Protection and Side Effects

2027 remains `NOT_FETCHED / NOT_OBSERVED` under:

`DO_NOT_CONSUME_2027_TO_REPAIR_M2-05_ENGINEERING_FAILURE`

M2-06 executes zero Strategy runs, Backtests, Metrics, Replay, Provider calls,
Snapshot changes, Approval actions, PAPER/LIVE actions, Validation performance
accesses, and 2027 accesses.
