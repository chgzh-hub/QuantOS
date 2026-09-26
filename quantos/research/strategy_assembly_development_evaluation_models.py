"""Immutable M2-05 Assembly Development evaluation and replay facts."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.strategy_assembly_development_protocol_models import (
    DEVELOPMENT_SNAPSHOT_HASH,
)
from quantos.research.strategy_assembly_redundancy_amendment_models import (
    ORIGINAL_PROTOCOL_HASH,
)

BLOCKED_ATTEMPT_HASH = (
    "d6600ac1b8b65d09da760bc7632fd74e7840f6b4d495541e87c849f620d55713"
)
AMENDMENT_HASH = "04a5553451ba5238ca64e5112a29d3a121f604503a835bd0be84185ef9b9cac9"
EFFECTIVE_PROTOCOL_HASH = (
    "5841f7a389601933e97e5f96f76b07c65e4c190c4cf8a85b3dca8cd5e0199474"
)
EVALUATION_NAMESPACE = UUID("c12b3423-fc8a-554e-8e34-19d506e34438")
REPLAY_NAMESPACE = UUID("771a67b6-6ab9-57b6-b22f-940d864f3d99")
Instrument = Literal["SPY", "QQQ", "IWM"]
ConfigurationCode = Literal["C0", "C1", "C2", "C3", "C4"]
SelectionOutcome = Literal[
    "C2",
    "C3",
    "C4",
    "NONE",
    "ASSEMBLY_REDESIGN_REQUIRED",
    "ASSEMBLY_IMPLEMENTATION_ANOMALY",
]
AcceptabilityState = Literal[
    "ASSEMBLY_INTERACTION_ACCEPTABLE",
    "ASSEMBLY_INTERACTION_NOT_ACCEPTABLE",
    "ASSEMBLY_CANDIDATE_INVALID",
]
CONFIGURATION_HASHES: dict[ConfigurationCode, str] = {
    "C0": "84f07c3fb1a92dc3a6999d0fca6057362ae2fb65b79f8b71f5247f07a913fd61",
    "C1": "2eb352fc77936b22fc02a1caee33bf281ff01fcd64844880ed3f94662d678575",
    "C2": "a3c2c745b7f18f7092a4503c253937fccb6286672fb3771fcfd15391db298921",
    "C3": "07f63ca3c453f15adab649cd2e9034f13c460a541a4523ac882c5cea07ee65ec",
    "C4": "43139c84d135bf84f70d25ee32723b46ae9df440b34370cb2ee3ea6a8fede059",
}


class AssemblyTransitionDiagnostics(DomainModel):
    raw_transition_count: int = Field(ge=0)
    h4_transition_count: int = Field(ge=0)
    h1_confirmed_transition_count: int = Field(ge=0)
    h2_blocked_exit_count: int = Field(ge=0)
    latched_exit_count: int = Field(ge=0)
    latched_exit_execution_count: int = Field(ge=0)
    cancelled_latched_exit_count: int = Field(ge=0)
    final_exit_transition_count: int = Field(ge=0)
    final_strategy_transition_count: int = Field(ge=0)
    average_holding_duration: Decimal = Field(ge=0)
    time_invested: Decimal = Field(ge=0, le=1)
    turnover: Decimal = Field(ge=0)
    execution_cost: Decimal = Field(ge=0)
    final_state_sequence_hash: Sha256Hex
    target_sequence_hash: Sha256Hex
    transition_locations_hash: Sha256Hex
    final_state: Literal["ON", "OFF"]


class AssemblyIntegrityMetrics(DomainModel):
    impossible_transition_count: int = Field(ge=0)
    stale_latch_count: int = Field(ge=0)
    invalid_holding_age_transition_count: int = Field(ge=0)
    duplicate_transition_request_count: int = Field(ge=0)
    target_state_desync_count: int = Field(ge=0)
    state_reset_anomaly_count: int = Field(ge=0)

    @property
    def total(self) -> int:
        return sum(
            (
                self.impossible_transition_count,
                self.stale_latch_count,
                self.invalid_holding_age_transition_count,
                self.duplicate_transition_request_count,
                self.target_state_desync_count,
                self.state_reset_anomaly_count,
            )
        )


class AssemblyEconomicMetrics(DomainModel):
    total_return: Decimal
    cagr: Decimal | None
    max_drawdown: Decimal
    annualized_volatility: Decimal
    sharpe_ratio: Decimal | None
    ending_equity: Decimal
    dividend_income: Decimal


class AssemblyStrategyRunFacts(DomainModel):
    instrument: Instrument
    exchange: Literal["ARCX", "XNAS"]
    configuration: ConfigurationCode
    configuration_hash: Sha256Hex
    runtime_parameter_hash: Sha256Hex
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    diagnostics: AssemblyTransitionDiagnostics
    integrity: AssemblyIntegrityMetrics
    economic: AssemblyEconomicMetrics

    @model_validator(mode="after")
    def validate_configuration(self) -> Self:
        if self.configuration_hash != CONFIGURATION_HASHES[self.configuration]:
            raise ValueError("Assembly run configuration identity differs.")
        return self


class AssemblyEquivalenceEvidence(DomainModel):
    instrument: Instrument
    configuration: Literal["C0", "C1"]
    expected_state_sequence_hash: Sha256Hex
    actual_state_sequence_hash: Sha256Hex
    expected_target_sequence_hash: Sha256Hex
    actual_target_sequence_hash: Sha256Hex
    expected_transition_locations_hash: Sha256Hex
    actual_transition_locations_hash: Sha256Hex
    expected_transition_count: int = Field(ge=0)
    actual_transition_count: int = Field(ge=0)
    expected_final_state: Literal["ON", "OFF"]
    actual_final_state: Literal["ON", "OFF"]
    passed: bool

    @model_validator(mode="after")
    def validate_decision(self) -> Self:
        expected = (
            self.expected_state_sequence_hash == self.actual_state_sequence_hash
            and self.expected_target_sequence_hash == self.actual_target_sequence_hash
            and self.expected_transition_locations_hash
            == self.actual_transition_locations_hash
            and self.expected_transition_count == self.actual_transition_count
            and self.expected_final_state == self.actual_final_state
        )
        if self.passed != expected:
            raise ValueError("Assembly equivalence decision is inconsistent.")
        return self


class AssemblyComparison(DomainModel):
    instrument: Instrument
    candidate: ConfigurationCode
    comparator: ConfigurationCode
    final_transition_delta: int
    turnover_delta: Decimal
    execution_cost_delta: Decimal
    average_holding_duration_delta: Decimal
    time_invested_delta: Decimal


class InstrumentRedundancyMetrics(DomainModel):
    instrument: Instrument
    latch_dependence_ratio: Decimal
    excessive_latch_dependence_warning: bool
    duplicate_suppression_warning: bool
    holding_extension_ratio: Decimal | Literal["INFINITY"]
    pathological_holding_extension_warning: bool


class AssemblyRedundancyAssessment(DomainModel):
    instrument_metrics: tuple[
        InstrumentRedundancyMetrics,
        InstrumentRedundancyMetrics,
        InstrumentRedundancyMetrics,
    ]
    h1_h4_exact_identity_count: int = Field(ge=0, le=3)
    near_duplicate_h1_h4_warning: bool
    c4_redundancy_warning: bool

    @model_validator(mode="after")
    def validate_aggregation(self) -> Self:
        expected_near = self.h1_h4_exact_identity_count == 3
        expected_global = expected_near or any(
            item.excessive_latch_dependence_warning
            or item.duplicate_suppression_warning
            or item.pathological_holding_extension_warning
            for item in self.instrument_metrics
        )
        if (
            self.near_duplicate_h1_h4_warning != expected_near
            or self.c4_redundancy_warning != expected_global
        ):
            raise ValueError("Assembly redundancy aggregation differs.")
        return self


class AssemblyConfigurationAcceptability(DomainModel):
    configuration: Literal["C2", "C3", "C4"]
    instrument_integrity_pass: tuple[bool, bool, bool]
    frozen_semantics_preserved: bool
    forbidden_dependency_count: Literal[0]
    target_state_synchronized: bool
    deterministic_replay_required: Literal[True]
    state: AcceptabilityState

    @model_validator(mode="after")
    def validate_state(self) -> Self:
        hard_invalid = not all(self.instrument_integrity_pass)
        acceptable = (
            not hard_invalid
            and self.frozen_semantics_preserved
            and self.target_state_synchronized
            and self.forbidden_dependency_count == 0
        )
        expected: AcceptabilityState
        if hard_invalid:
            expected = "ASSEMBLY_CANDIDATE_INVALID"
        elif acceptable:
            expected = "ASSEMBLY_INTERACTION_ACCEPTABLE"
        else:
            expected = "ASSEMBLY_INTERACTION_NOT_ACCEPTABLE"
        if self.state != expected:
            raise ValueError("Assembly acceptability state is inconsistent.")
        return self


class AssemblyInteractionConclusion(DomainModel):
    question_id: Literal["Q1", "Q2", "Q3", "Q4"]
    comparisons: tuple[str, ...]
    conclusion: str = Field(min_length=1)
    economics_used_for_decision: Literal[False]


class StrategyAssemblyDevelopmentEvaluation(DomainModel):
    evaluation_version: Literal[1] = 1
    evaluation_id: UUID
    m1_to_m2_handoff_hash: Sha256Hex
    architecture_decision_hash: Sha256Hex
    semantic_specification_hash: Sha256Hex
    original_protocol_hash: Sha256Hex
    blocked_attempt_hash: Sha256Hex
    amendment_hash: Sha256Hex
    effective_protocol_hash: Sha256Hex
    code_provenance_hash: Sha256Hex
    runtime_identity: Literal["simple_trend_filter_assembled_target_percent@1.0.0"]
    strategy_version_id: UUID
    strategy_version_status: Literal["TESTING"]
    strategy_code_hash: Sha256Hex
    strategy_spec_hash: Sha256Hex
    configuration_hashes: tuple[Sha256Hex, ...]
    development_snapshot_hash: Sha256Hex
    dataset_classification: Literal["MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET"]
    evidence_classification: Literal["ASSEMBLY_DEVELOPMENT_EVIDENCE"]
    formal_strategy_runs: tuple[AssemblyStrategyRunFacts, ...]
    c0_equivalence: tuple[
        AssemblyEquivalenceEvidence,
        AssemblyEquivalenceEvidence,
        AssemblyEquivalenceEvidence,
    ]
    c1_equivalence: tuple[
        AssemblyEquivalenceEvidence,
        AssemblyEquivalenceEvidence,
        AssemblyEquivalenceEvidence,
    ]
    comparisons: tuple[AssemblyComparison, ...]
    interaction_conclusions: tuple[
        AssemblyInteractionConclusion,
        AssemblyInteractionConclusion,
        AssemblyInteractionConclusion,
        AssemblyInteractionConclusion,
    ]
    redundancy: AssemblyRedundancyAssessment
    acceptability: tuple[
        AssemblyConfigurationAcceptability,
        AssemblyConfigurationAcceptability,
        AssemblyConfigurationAcceptability,
    ]
    selected_candidate: SelectionOutcome
    selection_rationale: str = Field(min_length=1)
    economic_metrics_role: Literal["DESCRIPTIVE_ONLY"]
    no_grid_no_rescue: Literal[True]
    formal_strategy_run_count: Literal[15]
    formal_benchmark_run_count: Literal[0]
    development_state: Literal["OBSERVED_FOR_ASSEMBLY_DEVELOPMENT"]
    logical_observations: Literal[1]
    validation_performance_access: Literal[0]
    validation_strategy_runs: Literal[0]
    validation_metrics: Literal[0]
    future_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    future_2027_access: Literal[0]
    provider_calls: Literal[0]
    snapshot_delta: Literal[0]
    bar_mutation_delta: Literal[0]
    corporate_action_mutation_delta: Literal[0]
    approval_delta: Literal[0]
    paper_live_delta: Literal[0]
    production_side_effect_delta: Literal[0]
    evaluation_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        expected_matrix = tuple(
            (instrument, configuration)
            for instrument in ("SPY", "QQQ", "IWM")
            for configuration in ("C0", "C1", "C2", "C3", "C4")
        )
        actual_matrix = tuple(
            (item.instrument, item.configuration) for item in self.formal_strategy_runs
        )
        if actual_matrix != expected_matrix:
            raise ValueError("Formal Assembly matrix is not exact.")
        expected_comparisons = tuple(
            (instrument, candidate, comparator)
            for candidate, comparator in (
                ("C1", "C0"),
                ("C2", "C1"),
                ("C3", "C1"),
                ("C4", "C1"),
                ("C4", "C2"),
                ("C4", "C3"),
            )
            for instrument in ("SPY", "QQQ", "IWM")
        )
        actual_comparisons = tuple(
            (item.instrument, item.candidate, item.comparator)
            for item in self.comparisons
        )
        if actual_comparisons != expected_comparisons:
            raise ValueError("Frozen Assembly comparisons are not exact.")
        for configuration, evidence in (
            ("C0", self.c0_equivalence),
            ("C1", self.c1_equivalence),
        ):
            if tuple(
                (item.instrument, item.configuration) for item in evidence
            ) != tuple(
                (instrument, configuration) for instrument in ("SPY", "QQQ", "IWM")
            ):
                raise ValueError("Assembly equivalence evidence matrix differs.")
        if self.configuration_hashes != tuple(CONFIGURATION_HASHES.values()):
            raise ValueError("Assembly configuration registry differs.")
        if (
            self.original_protocol_hash != ORIGINAL_PROTOCOL_HASH
            or self.blocked_attempt_hash != BLOCKED_ATTEMPT_HASH
            or self.amendment_hash != AMENDMENT_HASH
            or self.effective_protocol_hash != EFFECTIVE_PROTOCOL_HASH
            or self.development_snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH
        ):
            raise ValueError("Assembly Development authority differs.")
        if tuple(item.configuration for item in self.acceptability) != (
            "C2",
            "C3",
            "C4",
        ):
            raise ValueError("Assembly acceptability registry differs.")
        invalid = any(
            item.state == "ASSEMBLY_CANDIDATE_INVALID" for item in self.acceptability
        ) or not all(
            item.passed for item in (*self.c0_equivalence, *self.c1_equivalence)
        )
        acceptable = {
            item.configuration: item.state == "ASSEMBLY_INTERACTION_ACCEPTABLE"
            for item in self.acceptability
        }
        if invalid:
            expected_selection: SelectionOutcome = "ASSEMBLY_IMPLEMENTATION_ANOMALY"
        elif acceptable["C4"]:
            expected_selection = (
                "ASSEMBLY_REDESIGN_REQUIRED"
                if self.redundancy.c4_redundancy_warning
                else "C4"
            )
        elif acceptable["C2"] and acceptable["C3"]:
            expected_selection = "ASSEMBLY_REDESIGN_REQUIRED"
        elif acceptable["C2"]:
            expected_selection = "C2"
        elif acceptable["C3"]:
            expected_selection = "C3"
        else:
            expected_selection = "NONE"
        if self.selected_candidate != expected_selection:
            raise ValueError(
                "Assembly selection differs from the frozen decision tree."
            )
        expected_hash = compute_evaluation_hash(self)
        if self.evaluation_hash != expected_hash or self.evaluation_id != uuid5(
            EVALUATION_NAMESPACE, expected_hash
        ):
            raise ValueError("Assembly evaluation identity differs.")
        return self


class StrategyAssemblyReplayVerification(DomainModel):
    replay_version: Literal[1] = 1
    replay_id: UUID
    evaluation_hash: Sha256Hex
    formal_strategy_runs: tuple[AssemblyStrategyRunFacts, ...]
    replay_strategy_runs: tuple[AssemblyStrategyRunFacts, ...]
    replayed_evaluation_hash: Sha256Hex
    result_hashes_equal: bool
    metrics_hashes_equal: bool
    diagnostics_equal: bool
    integrity_equal: bool
    redundancy_equal: bool
    conclusions_equal: bool
    acceptability_equal: bool
    selection_equal: bool
    logical_observation_delta: Literal[0]
    replay_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_replay(self) -> Self:
        exact = self.formal_strategy_runs == self.replay_strategy_runs
        result_equal = tuple(
            item.result_hash for item in self.formal_strategy_runs
        ) == tuple(item.result_hash for item in self.replay_strategy_runs)
        metrics_equal = tuple(
            item.metrics_hash for item in self.formal_strategy_runs
        ) == tuple(item.metrics_hash for item in self.replay_strategy_runs)
        diagnostics_equal = tuple(
            item.diagnostics for item in self.formal_strategy_runs
        ) == tuple(item.diagnostics for item in self.replay_strategy_runs)
        integrity_equal = tuple(
            item.integrity for item in self.formal_strategy_runs
        ) == tuple(item.integrity for item in self.replay_strategy_runs)
        if not (
            exact
            and result_equal == self.result_hashes_equal
            and metrics_equal == self.metrics_hashes_equal
            and diagnostics_equal == self.diagnostics_equal
            and integrity_equal == self.integrity_equal
            and self.replayed_evaluation_hash == self.evaluation_hash
            and self.redundancy_equal
            and self.conclusions_equal
            and self.acceptability_equal
            and self.selection_equal
        ):
            raise ValueError("Assembly replay differs from formal evaluation.")
        expected_hash = compute_replay_hash(self)
        if self.replay_hash != expected_hash or self.replay_id != uuid5(
            REPLAY_NAMESPACE, expected_hash
        ):
            raise ValueError("Assembly replay identity differs.")
        return self


def evaluation_document(
    evaluation: StrategyAssemblyDevelopmentEvaluation,
) -> dict[str, object]:
    return evaluation.model_dump(
        mode="json",
        exclude={"evaluation_id", "evaluation_hash", "strategy_version_id"},
    )


def compute_evaluation_hash(
    evaluation: StrategyAssemblyDevelopmentEvaluation,
) -> str:
    return hashlib.sha256(
        canonical_json_bytes(evaluation_document(evaluation))
    ).hexdigest()


def finalize_evaluation(
    values: dict[str, object],
) -> StrategyAssemblyDevelopmentEvaluation:
    provisional = StrategyAssemblyDevelopmentEvaluation.model_construct(
        **cast(Any, values),
        evaluation_id=UUID(int=0),
        evaluation_hash="0" * 64,
    )
    value_hash = compute_evaluation_hash(provisional)
    return StrategyAssemblyDevelopmentEvaluation.model_validate(
        {
            **values,
            "evaluation_id": uuid5(EVALUATION_NAMESPACE, value_hash),
            "evaluation_hash": value_hash,
        }
    )


def replay_document(
    replay: StrategyAssemblyReplayVerification,
) -> dict[str, object]:
    return replay.model_dump(mode="json", exclude={"replay_id", "replay_hash"})


def compute_replay_hash(replay: StrategyAssemblyReplayVerification) -> str:
    return hashlib.sha256(canonical_json_bytes(replay_document(replay))).hexdigest()


def finalize_replay(
    values: dict[str, object],
) -> StrategyAssemblyReplayVerification:
    provisional = StrategyAssemblyReplayVerification.model_construct(
        **cast(Any, values),
        replay_id=UUID(int=0),
        replay_hash="0" * 64,
    )
    value_hash = compute_replay_hash(provisional)
    return StrategyAssemblyReplayVerification.model_validate(
        {
            **values,
            "replay_id": uuid5(REPLAY_NAMESPACE, value_hash),
            "replay_hash": value_hash,
        }
    )


def sequence_hash(values: tuple[object, ...]) -> str:
    canonical_values = tuple(
        str(value) if isinstance(value, Decimal) else value for value in values
    )
    return hashlib.sha256(canonical_json_bytes(canonical_values)).hexdigest()
