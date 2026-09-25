"""Immutable M2-04 redundancy-amendment contracts and pure warning rules."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Any, Literal, Self
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.strategy_assembly_development_protocol_models import (
    DECISION_HASH,
    HANDOFF_HASH,
    SPECIFICATION_HASH,
    AssemblyCandidateAssessment,
    StrategyAssemblyDevelopmentProtocol,
    select_next_stage_candidate,
)

ORIGINAL_PROTOCOL_HASH = (
    "a873246a549ffccb0703a1837acb2633ee2e3548c915044fba75a4c85a172ac0"
)
BLOCKED_NAMESPACE = UUID("f380189b-1f82-52ac-b27f-2f61f9277bdf")
AMENDMENT_NAMESPACE = UUID("4a27dbe4-1ad4-59d3-a23c-e907516865a3")
EFFECTIVE_NAMESPACE = UUID("328177ba-133b-5fca-9a08-6052cf77a759")

WarningName = Literal[
    "EXCESSIVE_LATCH_DEPENDENCE",
    "DUPLICATE_SUPPRESSION",
    "NEAR_DUPLICATE_H1_H4_BEHAVIOR",
    "PATHOLOGICAL_HOLDING_EXTENSION",
]
AmendedSelectionOutcome = Literal[
    "C2",
    "C3",
    "C4",
    "NONE",
    "ASSEMBLY_REDESIGN_REQUIRED",
    "ASSEMBLY_CANDIDATE_INVALID",
]


class RedundancyThresholdRegistry(DomainModel):
    excessive_latch_dependence_threshold: Decimal = Decimal("0.50")
    pathological_holding_extension_threshold: Decimal = Decimal("2.00")
    near_duplicate_required_exact_instruments: Literal[3] = 3
    duplicate_transition_request_threshold: Literal[0] = 0

    @model_validator(mode="after")
    def validate_frozen_values(self) -> Self:
        if (
            self.excessive_latch_dependence_threshold != Decimal("0.50")
            or self.pathological_holding_extension_threshold != Decimal("2.00")
            or self.near_duplicate_required_exact_instruments != 3
            or self.duplicate_transition_request_threshold != 0
        ):
            raise ValueError("M2-04 redundancy thresholds are immutable.")
        return self


class RedundancyWarningDefinition(DomainModel):
    name: WarningName
    scope: Literal["INSTRUMENT", "PROGRAM"]
    diagnostic_inputs: tuple[str, ...]
    formula: str
    yes_condition: str
    boundary_rule: str
    zero_denominator_rule: str | None
    economic_inputs_allowed: Literal[False]


class StrategyAssemblyDevelopmentBlockedAttempt(DomainModel):
    blocked_attempt_version: Literal[1] = 1
    blocked_attempt_id: UUID
    original_protocol_hash: Sha256Hex
    m1_to_m2_handoff_hash: Sha256Hex
    architecture_decision_hash: Sha256Hex
    semantic_specification_hash: Sha256Hex
    failure_stage: Literal["PRE_EXECUTION_REDUNDANCY_RULE_GATE"]
    failure_state: Literal[
        "ASSEMBLY_SELECTION_BLOCKED_BY_UNDERSPECIFIED_REDUNDANCY_RULE"
    ]
    runtime_created: Literal[False]
    strategy_version_created: Literal[False]
    development_bars_loaded: Literal[False]
    strategy_path_generated: Literal[False]
    backtest_executed: Literal[False]
    diagnostics_computed: Literal[False]
    performance_computed: Literal[False]
    result_object_exists: Literal[False]
    metrics_exist: Literal[False]
    development_data_accessed: Literal[False]
    formal_runs: Literal[0]
    economic_result_exposure: Literal[0]
    evaluation_state: Literal["NONE"]
    logical_observations: Literal[0]
    validation_access: Literal[0]
    future_2027_access: Literal[0]
    exposure_classification: Literal["NO_RESULT_BEARING_ASSEMBLY_DEVELOPMENT_EXPOSURE"]
    amendment_eligibility: Literal["ELIGIBLE_FOR_PRE_OBSERVATION_PROTOCOL_AMENDMENT"]
    blocked_attempt_hash: Sha256Hex

    @classmethod
    def create(
        cls, protocol: StrategyAssemblyDevelopmentProtocol
    ) -> StrategyAssemblyDevelopmentBlockedAttempt:
        _validate_original_protocol(protocol)
        values: dict[str, Any] = {
            "original_protocol_hash": protocol.protocol_hash,
            "m1_to_m2_handoff_hash": protocol.m1_to_m2_handoff_hash,
            "architecture_decision_hash": protocol.architecture_decision_hash,
            "semantic_specification_hash": protocol.semantic_specification_hash,
            "failure_stage": "PRE_EXECUTION_REDUNDANCY_RULE_GATE",
            "failure_state": (
                "ASSEMBLY_SELECTION_BLOCKED_BY_UNDERSPECIFIED_REDUNDANCY_RULE"
            ),
            "runtime_created": False,
            "strategy_version_created": False,
            "development_bars_loaded": False,
            "strategy_path_generated": False,
            "backtest_executed": False,
            "diagnostics_computed": False,
            "performance_computed": False,
            "result_object_exists": False,
            "metrics_exist": False,
            "development_data_accessed": False,
            "formal_runs": 0,
            "economic_result_exposure": 0,
            "evaluation_state": "NONE",
            "logical_observations": 0,
            "validation_access": 0,
            "future_2027_access": 0,
            "exposure_classification": (
                "NO_RESULT_BEARING_ASSEMBLY_DEVELOPMENT_EXPOSURE"
            ),
            "amendment_eligibility": (
                "ELIGIBLE_FOR_PRE_OBSERVATION_PROTOCOL_AMENDMENT"
            ),
        }
        return _finalize_blocked_attempt(values)

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        if (
            self.original_protocol_hash != ORIGINAL_PROTOCOL_HASH
            or self.m1_to_m2_handoff_hash != HANDOFF_HASH
            or self.architecture_decision_hash != DECISION_HASH
            or self.semantic_specification_hash != SPECIFICATION_HASH
            or self.blocked_attempt_hash != _blocked_attempt_hash(self)
            or self.blocked_attempt_id
            != uuid5(BLOCKED_NAMESPACE, self.blocked_attempt_hash)
        ):
            raise ValueError("M2-03 blocked-attempt identity changed.")
        return self


class StrategyAssemblyDevelopmentProtocolAmendment(DomainModel):
    amendment_version: Literal[1] = 1
    amendment_id: UUID
    original_protocol_hash: Sha256Hex
    blocked_attempt_hash: Sha256Hex
    exposure_classification: Literal["NO_RESULT_BEARING_ASSEMBLY_DEVELOPMENT_EXPOSURE"]
    amendment_eligibility: Literal["ELIGIBLE_FOR_PRE_OBSERVATION_PROTOCOL_AMENDMENT"]
    warning_definitions: tuple[
        RedundancyWarningDefinition,
        RedundancyWarningDefinition,
        RedundancyWarningDefinition,
        RedundancyWarningDefinition,
    ]
    threshold_registry: RedundancyThresholdRegistry
    instrument_level_warnings: tuple[str, str, str]
    program_level_warning: Literal["NEAR_DUPLICATE_H1_H4_BEHAVIOR"]
    c4_aggregation_rule: str
    integrity_priority: tuple[str, str, str, str]
    selection_clarification: tuple[str, ...]
    forbidden_warning_inputs: tuple[str, ...]
    no_statistical_tuning: Literal[True]
    original_configuration_hashes: tuple[Sha256Hex, ...]
    original_selection_tree_preserved: Literal[True]
    original_architecture_preserved: Literal[True]
    original_dataset_preserved: Literal[True]
    validation_performance_access: Literal[0]
    future_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    future_2027_access: Literal[0]
    strategy_runs: Literal[0]
    backtests: Literal[0]
    replay_runs: Literal[0]
    metrics_runs: Literal[0]
    provider_calls: Literal[0]
    snapshot_delta: Literal[0]
    strategy_version_delta: Literal[0]
    approval_delta: Literal[0]
    paper_live_delta: Literal[0]
    logical_observations: Literal[0]
    amendment_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        protocol: StrategyAssemblyDevelopmentProtocol,
        blocked_attempt: StrategyAssemblyDevelopmentBlockedAttempt,
    ) -> StrategyAssemblyDevelopmentProtocolAmendment:
        _validate_original_protocol(protocol)
        if blocked_attempt.original_protocol_hash != protocol.protocol_hash:
            raise ValueError("Blocked attempt references another protocol.")
        values: dict[str, Any] = {
            "original_protocol_hash": protocol.protocol_hash,
            "blocked_attempt_hash": blocked_attempt.blocked_attempt_hash,
            "exposure_classification": blocked_attempt.exposure_classification,
            "amendment_eligibility": blocked_attempt.amendment_eligibility,
            "warning_definitions": warning_definitions(),
            "threshold_registry": RedundancyThresholdRegistry(),
            "instrument_level_warnings": (
                "EXCESSIVE_LATCH_DEPENDENCE",
                "DUPLICATE_SUPPRESSION",
                "PATHOLOGICAL_HOLDING_EXTENSION",
            ),
            "program_level_warning": "NEAR_DUPLICATE_H1_H4_BEHAVIOR",
            "c4_aggregation_rule": (
                "C4_REDUNDANCY_WARNING is YES iff any instrument-level warning "
                "or the program-level warning is YES; no majority vote."
            ),
            "integrity_priority": (
                "IMPLEMENTATION / INTEGRITY INVALIDITY",
                "REDUNDANCY WARNING",
                "SELECTION",
                "DESCRIPTIVE ECONOMICS",
            ),
            "selection_clarification": (
                "acceptable C4 with no warning selects C4",
                "acceptable C4 with any warning requires redesign",
                "C4 invalid with acceptable C2 and C3 requires redesign",
                "only acceptable C2 selects C2",
                "only acceptable C3 selects C3",
                "no acceptable candidate selects NONE",
                "C2 and C3 receive no post-hoc redundancy thresholds",
            ),
            "forbidden_warning_inputs": (
                "total_return",
                "CAGR",
                "Sharpe",
                "max_drawdown",
                "ending_equity",
                "dividend_income",
                "benchmark_return",
                "profit_loss",
                "turnover",
                "execution_cost",
            ),
            "no_statistical_tuning": True,
            "original_configuration_hashes": tuple(
                item.configuration_hash for item in protocol.configurations
            ),
            "original_selection_tree_preserved": True,
            "original_architecture_preserved": True,
            "original_dataset_preserved": True,
            "validation_performance_access": 0,
            "future_2027_state": protocol.future_2027_state,
            "future_2027_access": 0,
            "strategy_runs": 0,
            "backtests": 0,
            "replay_runs": 0,
            "metrics_runs": 0,
            "provider_calls": 0,
            "snapshot_delta": 0,
            "strategy_version_delta": 0,
            "approval_delta": 0,
            "paper_live_delta": 0,
            "logical_observations": 0,
        }
        return _finalize_amendment(values)

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        if (
            self.original_protocol_hash != ORIGINAL_PROTOCOL_HASH
            or self.warning_definitions != warning_definitions()
            or self.threshold_registry != RedundancyThresholdRegistry()
            or self.amendment_hash != _amendment_hash(self)
            or self.amendment_id != uuid5(AMENDMENT_NAMESPACE, self.amendment_hash)
        ):
            raise ValueError("M2-04 protocol amendment identity changed.")
        return self


class StrategyAssemblyDevelopmentEffectiveProtocol(DomainModel):
    effective_protocol_version: Literal[1] = 1
    effective_protocol_id: UUID
    original_protocol_hash: Sha256Hex
    amendment_hash: Sha256Hex
    effective_protocol_state: Literal[
        "ASSEMBLY_DEVELOPMENT_RESERVED_WITH_REDUNDANCY_AMENDMENT"
    ]
    effective_protocol_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        protocol: StrategyAssemblyDevelopmentProtocol,
        amendment: StrategyAssemblyDevelopmentProtocolAmendment,
    ) -> StrategyAssemblyDevelopmentEffectiveProtocol:
        _validate_original_protocol(protocol)
        if amendment.original_protocol_hash != protocol.protocol_hash:
            raise ValueError("Amendment references another original protocol.")
        effective_hash = hashlib.sha256(
            canonical_json_bytes(
                {
                    "original_protocol_hash": protocol.protocol_hash,
                    "amendment_hash": amendment.amendment_hash,
                }
            )
        ).hexdigest()
        return cls(
            effective_protocol_id=uuid5(EFFECTIVE_NAMESPACE, effective_hash),
            original_protocol_hash=protocol.protocol_hash,
            amendment_hash=amendment.amendment_hash,
            effective_protocol_state=(
                "ASSEMBLY_DEVELOPMENT_RESERVED_WITH_REDUNDANCY_AMENDMENT"
            ),
            effective_protocol_hash=effective_hash,
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        expected = hashlib.sha256(
            canonical_json_bytes(
                {
                    "original_protocol_hash": self.original_protocol_hash,
                    "amendment_hash": self.amendment_hash,
                }
            )
        ).hexdigest()
        if (
            self.original_protocol_hash != ORIGINAL_PROTOCOL_HASH
            or self.effective_protocol_hash != expected
            or self.effective_protocol_id
            != uuid5(EFFECTIVE_NAMESPACE, self.effective_protocol_hash)
        ):
            raise ValueError("M2-04 effective protocol identity changed.")
        return self


def warning_definitions() -> tuple[
    RedundancyWarningDefinition,
    RedundancyWarningDefinition,
    RedundancyWarningDefinition,
    RedundancyWarningDefinition,
]:
    return (
        RedundancyWarningDefinition(
            name="EXCESSIVE_LATCH_DEPENDENCE",
            scope="INSTRUMENT",
            diagnostic_inputs=(
                "latched_exit_execution_count",
                "final_exit_transition_count",
            ),
            formula=("latched_exit_execution_count / final_exit_transition_count"),
            yes_condition="ratio > 0.50",
            boundary_rule="ratio = 0.50 is NO",
            zero_denominator_rule="zero final exits gives ratio 0",
            economic_inputs_allowed=False,
        ),
        RedundancyWarningDefinition(
            name="DUPLICATE_SUPPRESSION",
            scope="INSTRUMENT",
            diagnostic_inputs=("duplicate_transition_request_count",),
            formula="duplicate_transition_request_count",
            yes_condition="count > 0",
            boundary_rule="count = 0 is NO",
            zero_denominator_rule=None,
            economic_inputs_allowed=False,
        ),
        RedundancyWarningDefinition(
            name="NEAR_DUPLICATE_H1_H4_BEHAVIOR",
            scope="PROGRAM",
            diagnostic_inputs=(
                "C1 complete final state sequence",
                "C2 complete final state sequence",
                "C1 complete target sequence",
                "C2 complete target sequence",
                "C1 final transition locations",
                "C2 final transition locations",
            ),
            formula="exact C1/C2 path identity on all three instruments",
            yes_condition="exact identity = 3/3 instruments",
            boundary_rule="0/3, 1/3, or 2/3 is NO",
            zero_denominator_rule=None,
            economic_inputs_allowed=False,
        ),
        RedundancyWarningDefinition(
            name="PATHOLOGICAL_HOLDING_EXTENSION",
            scope="INSTRUMENT",
            diagnostic_inputs=(
                "C2 average_holding_duration",
                "C3 average_holding_duration",
                "C4 average_holding_duration",
            ),
            formula="C4 / max(C2, C3) average holding duration",
            yes_condition="ratio > 2.00",
            boundary_rule="ratio = 2.00 is NO",
            zero_denominator_rule=(
                "reference 0 and C4 0 gives 1; reference 0 and C4 > 0 "
                "gives positive infinity"
            ),
            economic_inputs_allowed=False,
        ),
    )


def latch_dependence_ratio(
    latched_exit_execution_count: int,
    final_exit_transition_count: int,
) -> Decimal:
    if (
        latched_exit_execution_count < 0
        or final_exit_transition_count < 0
        or latched_exit_execution_count > final_exit_transition_count
    ):
        raise ValueError("Latch counts are inconsistent.")
    if final_exit_transition_count == 0:
        return Decimal(0)
    return Decimal(latched_exit_execution_count) / Decimal(final_exit_transition_count)


def excessive_latch_dependence_warning(
    latched_exit_execution_count: int,
    final_exit_transition_count: int,
) -> bool:
    return latch_dependence_ratio(
        latched_exit_execution_count, final_exit_transition_count
    ) > Decimal("0.50")


def duplicate_suppression_warning(
    duplicate_transition_request_count: int,
) -> bool:
    if duplicate_transition_request_count < 0:
        raise ValueError("Duplicate-transition count cannot be negative.")
    return duplicate_transition_request_count > 0


def near_duplicate_h1_h4_warning(
    exact_path_identity: tuple[bool, bool, bool],
) -> bool:
    return sum(exact_path_identity) == 3


def holding_extension_ratio(
    c4_average_holding_duration: Decimal,
    c2_average_holding_duration: Decimal,
    c3_average_holding_duration: Decimal,
) -> Decimal:
    values = (
        c4_average_holding_duration,
        c2_average_holding_duration,
        c3_average_holding_duration,
    )
    if any(value < 0 for value in values):
        raise ValueError("Average holding duration cannot be negative.")
    reference = max(c2_average_holding_duration, c3_average_holding_duration)
    if reference == 0:
        return Decimal(1) if c4_average_holding_duration == 0 else Decimal("Infinity")
    return c4_average_holding_duration / reference


def pathological_holding_extension_warning(
    c4_average_holding_duration: Decimal,
    c2_average_holding_duration: Decimal,
    c3_average_holding_duration: Decimal,
) -> bool:
    return holding_extension_ratio(
        c4_average_holding_duration,
        c2_average_holding_duration,
        c3_average_holding_duration,
    ) > Decimal("2.00")


def aggregate_c4_redundancy_warning(
    excessive_latch_by_instrument: tuple[bool, bool, bool],
    duplicate_suppression_by_instrument: tuple[bool, bool, bool],
    near_duplicate_program_warning: bool,
    pathological_holding_by_instrument: tuple[bool, bool, bool],
) -> bool:
    return any(
        (
            *excessive_latch_by_instrument,
            *duplicate_suppression_by_instrument,
            near_duplicate_program_warning,
            *pathological_holding_by_instrument,
        )
    )


def select_candidate_with_redundancy(
    assessments: tuple[AssemblyCandidateAssessment, ...],
    *,
    c4_redundancy_warning: bool,
    c4_integrity_invalid: bool,
) -> AmendedSelectionOutcome:
    if c4_integrity_invalid:
        return "ASSEMBLY_CANDIDATE_INVALID"
    return select_next_stage_candidate(
        assessments, c4_redundancy_warning=c4_redundancy_warning
    )


def _validate_original_protocol(
    protocol: StrategyAssemblyDevelopmentProtocol,
) -> None:
    if (
        protocol.protocol_hash != ORIGINAL_PROTOCOL_HASH
        or protocol.protocol_state != "ASSEMBLY_DEVELOPMENT_RESERVED"
        or protocol.m1_to_m2_handoff_hash != HANDOFF_HASH
        or protocol.architecture_decision_hash != DECISION_HASH
        or protocol.semantic_specification_hash != SPECIFICATION_HASH
        or protocol.selected_architecture != "H4_THEN_H1_THEN_H2"
    ):
        raise ValueError("M2-04 original protocol authority differs.")


def _blocked_attempt_hash(
    value: StrategyAssemblyDevelopmentBlockedAttempt,
) -> str:
    payload = value.model_dump(
        mode="json", exclude={"blocked_attempt_id", "blocked_attempt_hash"}
    )
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def _amendment_hash(
    value: StrategyAssemblyDevelopmentProtocolAmendment,
) -> str:
    payload = value.model_dump(mode="json", exclude={"amendment_id", "amendment_hash"})
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def _finalize_blocked_attempt(
    values: dict[str, Any],
) -> StrategyAssemblyDevelopmentBlockedAttempt:
    provisional = StrategyAssemblyDevelopmentBlockedAttempt.model_construct(
        **values,
        blocked_attempt_id=UUID(int=0),
        blocked_attempt_hash="0" * 64,
    )
    value_hash = _blocked_attempt_hash(provisional)
    return StrategyAssemblyDevelopmentBlockedAttempt.model_validate(
        {
            **values,
            "blocked_attempt_id": uuid5(BLOCKED_NAMESPACE, value_hash),
            "blocked_attempt_hash": value_hash,
        }
    )


def _finalize_amendment(
    values: dict[str, Any],
) -> StrategyAssemblyDevelopmentProtocolAmendment:
    provisional = StrategyAssemblyDevelopmentProtocolAmendment.model_construct(
        **values,
        amendment_id=UUID(int=0),
        amendment_hash="0" * 64,
    )
    value_hash = _amendment_hash(provisional)
    return StrategyAssemblyDevelopmentProtocolAmendment.model_validate(
        {
            **values,
            "amendment_id": uuid5(AMENDMENT_NAMESPACE, value_hash),
            "amendment_hash": value_hash,
        }
    )
