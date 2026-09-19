"""Immutable M1-29 Hypothesis 2 closure and Hypothesis 3 readiness contracts."""

from __future__ import annotations

import hashlib
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes

HOLDING_CONSTRAINT_CLOSURE_VERSION: Literal[1] = 1
EXPOSURE_CONTROL_READINESS_VERSION: Literal[1] = 1
CLOSURE_NAMESPACE = UUID("73634146-a536-4e95-a85e-aa598773249e")
READINESS_NAMESPACE = UUID("c6614030-85a0-450c-8285-16be961f3bb5")

M1_28_SYNTHESIS_HASH = (
    "76e933107a8fce23e72769fc5c3028f2b1ebee1bf9ab9115e52fd059becff043"
)
HYPOTHESIS_2_HASH = (
    "a383114b7db79f2c4bcb95066665b9437087da8f11b23386bf4afedcc784c6a2"
)
HYPOTHESIS_3_HASH = (
    "1a9a9fdee69fad4b484184c3c1568588c425128b9a663b355d85d422d7c99085"
)
LEDGER_HASH = (
    "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
)
CANDIDATE_2_PARAMETER_HASH = (
    "bdda49a2cfbd8f9c0ffb7f7f7879d1e7429f6cb1ad2c8e5bcd57fcf4c9bbf88a"
)
DEVELOPMENT_SNAPSHOT_HASH = (
    "9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60"
)
VALIDATION_SNAPSHOT_HASH = (
    "1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6"
)
HOLDING_STRATEGY_VERSION_ID = UUID("18f5c6e1-7c79-45d1-a973-75feeaf8b9ac")
ORIGINAL_HYPOTHESIS_STATEMENT = (
    "A predeclared exposure-control mechanism may preserve some risk reduction "
    "while making the opportunity cost of cash explicit."
)
ORIGINAL_MECHANISM_DESCRIPTION = "Exposure Control"
ORIGINAL_FALSIFIABLE_PREDICTION = (
    "On predeclared independent data, an exposure-control-only variant changes "
    "time invested and average capital deployed in its declared direction; "
    "absent that exposure change, the mechanism is falsified."
)
UNRESOLVED_FIELDS = (
    "exposure_control_variable",
    "fixed_or_dynamic_exposure",
    "on_state_target_behavior",
    "off_state_target_behavior",
    "volatility_dependency",
    "entry_exit_signal_effect",
)
CANDIDATE_DESIGN_CONSTRAINTS = (
    "define exactly one exposure-control variable before Development",
    "declare whether exposure is fixed or dynamic",
    "declare ON-state and OFF-state target behavior",
    "declare whether entry, exit, or signal semantics change",
    "do not select candidate values from observed performance",
    "freeze any small bounded candidate set only in a future protocol",
)

ReadinessState = Literal["READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE", "NOT_READY"]
ConditionName = Literal[
    "HYPOTHESIS_3_IDENTITY_VERIFIED",
    "ORIGINAL_LEDGER_STATUS_VALID",
    "INDEPENDENT_FROM_HYPOTHESES_1_AND_2",
    "BASELINE_IDENTITY_EXPLICIT",
    "ONLY_CHANGED_DIMENSION_EXPLICIT",
    "ENTRY_SEMANTICS_RESOLVABLE",
    "EXIT_SEMANTICS_RESOLVABLE",
    "EXPOSURE_SEMANTICS_RESOLVABLE",
    "NO_PERFORMANCE_SELECTED_CANDIDATES",
    "DATASET_CONTAMINATION_EXPLICIT",
    "NO_REAL_MARKET_EXECUTION",
    "FUTURE_2027_UNTOUCHED",
]


class HoldingConstraintResearchClosure(DomainModel):
    closure_version: Literal[1] = HOLDING_CONSTRAINT_CLOSURE_VERSION
    closure_id: UUID
    hypothesis_hash: Sha256Hex
    m1_28_synthesis_hash: Sha256Hex
    development_supported_count: Literal[3]
    validation_supported_count: Literal[3]
    replication_state: Literal["REPLICATED"]
    economic_state: Literal["ECONOMICALLY_MIXED"]
    benchmark_higher_return_count: Literal[6]
    transaction_cost_burden: Literal["MATERIAL"]
    future_holdout_readiness_decision: Literal[
        "DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION"
    ]
    closure_state: Literal[
        "MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED"
    ]
    candidate_2_minimum_holding_bars: Literal[2]
    candidate_2_parameter_hash: Sha256Hex
    candidate_2_freeze_state: Literal[
        "FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION"
    ]
    candidate_3_status: Literal["NOT_AUTHORIZED"]
    strategy_version_id: UUID
    strategy_version_status: Literal["TESTING"]
    approval_count: Literal[0]
    prohibited_future_actions: tuple[str, ...] = Field(min_length=1)
    allowed_future_actions: tuple[str, ...] = Field(min_length=1)
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    code_provenance: str = Field(min_length=1)
    closure_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_closure(self) -> Self:
        if (
            self.hypothesis_hash != HYPOTHESIS_2_HASH
            or self.m1_28_synthesis_hash != M1_28_SYNTHESIS_HASH
            or self.candidate_2_parameter_hash != CANDIDATE_2_PARAMETER_HASH
            or self.strategy_version_id != HOLDING_STRATEGY_VERSION_ID
            or not any(
                "tune Candidate 2" in item
                for item in self.prohibited_future_actions
            )
            or not any(
                "Candidate 3" in item for item in self.prohibited_future_actions
            )
            or not any(
                "Hypothesis 3 readiness" in item
                for item in self.allowed_future_actions
            )
        ):
            raise ValueError("Holding Constraint closure identity or freeze differs.")
        expected_hash = compute_closure_hash(self)
        if self.closure_hash != expected_hash:
            raise ValueError("Holding Constraint closure hash is inconsistent.")
        if self.closure_id != uuid5(CLOSURE_NAMESPACE, expected_hash):
            raise ValueError("Holding Constraint closure ID is inconsistent.")
        return self


class MultiHypothesisDatasetStatus(DomainModel):
    role: Literal["DEVELOPMENT", "VALIDATION"]
    dataset_snapshot_hash: Sha256Hex
    evaluation_range: str = Field(min_length=1)
    state: Literal[
        "MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET",
        "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
    ]
    observed_by_hypotheses: tuple[Literal["HYPOTHESIS_1"], Literal["HYPOTHESIS_2"]]
    hypothesis_3_executed: Literal[False]
    globally_unseen: Literal[False]
    reuse_requires_prior_protocol_freeze: Literal[True]

    @model_validator(mode="after")
    def validate_dataset(self) -> Self:
        expected = (
            (
                DEVELOPMENT_SNAPSHOT_HASH,
                "[2010-01-01, 2018-01-01)",
                "MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET",
            )
            if self.role == "DEVELOPMENT"
            else (
                VALIDATION_SNAPSHOT_HASH,
                "[2018-01-01, 2022-01-01)",
                "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
            )
        )
        if (
            self.dataset_snapshot_hash,
            self.evaluation_range,
            self.state,
        ) != expected:
            raise ValueError("Exposure Control dataset identity differs.")
        return self


class CrossHypothesisContaminationStatus(DomainModel):
    interval: str = Field(min_length=1)
    state: str = Field(min_length=1)
    observed_by: tuple[str, ...]
    hypothesis_3_executed: bool
    implication: str = Field(min_length=1)


class ExposureControlReadinessCondition(DomainModel):
    condition: ConditionName
    satisfied: bool
    evidence: str = Field(min_length=1)


class ReadinessSideEffects(DomainModel):
    provider_calls: Literal[0] = 0
    strategy_runs: Literal[0] = 0
    benchmark_runs: Literal[0] = 0
    backtest_delta: Literal[0] = 0
    metrics_delta: Literal[0] = 0
    snapshot_delta: Literal[0] = 0
    strategy_version_delta: Literal[0] = 0
    approval_delta: Literal[0] = 0
    production_delta: Literal[0] = 0
    bars_delta: Literal[0] = 0
    corporate_actions_delta: Literal[0] = 0


class ExposureControlResearchReadiness(DomainModel):
    readiness_version: Literal[1] = EXPOSURE_CONTROL_READINESS_VERSION
    readiness_id: UUID
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    ledger_status: Literal["PROPOSED"]
    exact_name: Literal["Exposure Control"]
    original_intended_order: Literal[3]
    original_hypothesis_statement: str = Field(min_length=1)
    original_mechanism_description: str = Field(min_length=1)
    original_falsifiable_prediction: str = Field(min_length=1)
    independent_from_signal_persistence: Literal[True]
    independent_from_holding_constraint: Literal[True]
    combination_authorized: Literal[False]
    baseline_identity: Literal["simple_trend_filter_target_percent@1.0.0"]
    baseline_sma_period: Literal[5]
    baseline_target_percent: Literal["1"]
    baseline_signal_persistence: Literal[False]
    baseline_holding_constraint: Literal[False]
    allowed_changed_dimension: str = Field(min_length=1)
    entry_semantics: str = Field(min_length=1)
    exit_semantics: str = Field(min_length=1)
    exposure_semantics: str = Field(min_length=1)
    unresolved_semantic_fields: tuple[str, ...]
    candidate_design_constraints: tuple[str, ...] = Field(min_length=1)
    candidate_values_selected: Literal[False]
    candidate_values: tuple[str, ...] = Field(max_length=0)
    development_dataset: MultiHypothesisDatasetStatus
    validation_dataset: MultiHypothesisDatasetStatus
    contamination_map: tuple[CrossHypothesisContaminationStatus, ...] = Field(
        min_length=5, max_length=5
    )
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    readiness_conditions: tuple[ExposureControlReadinessCondition, ...] = Field(
        min_length=12, max_length=12
    )
    readiness_state: ReadinessState
    readiness_rationale: tuple[str, ...] = Field(min_length=1)
    side_effects: ReadinessSideEffects
    code_provenance: str = Field(min_length=1)
    readiness_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_readiness(self) -> Self:
        required: set[ConditionName] = {
            "HYPOTHESIS_3_IDENTITY_VERIFIED",
            "ORIGINAL_LEDGER_STATUS_VALID",
            "INDEPENDENT_FROM_HYPOTHESES_1_AND_2",
            "BASELINE_IDENTITY_EXPLICIT",
            "ONLY_CHANGED_DIMENSION_EXPLICIT",
            "ENTRY_SEMANTICS_RESOLVABLE",
            "EXIT_SEMANTICS_RESOLVABLE",
            "EXPOSURE_SEMANTICS_RESOLVABLE",
            "NO_PERFORMANCE_SELECTED_CANDIDATES",
            "DATASET_CONTAMINATION_EXPLICIT",
            "NO_REAL_MARKET_EXECUTION",
            "FUTURE_2027_UNTOUCHED",
        }
        contamination = {item.interval: item.state for item in self.contamination_map}
        expected_contamination = {
            "2010-2017": "OBSERVED_BY_HYPOTHESIS_1_AND_HYPOTHESIS_2",
            "2018-2021": "OBSERVED_BY_HYPOTHESIS_1_AND_HYPOTHESIS_2",
            "2025": "EVALUATED / STRICT_HOLDOUT_CONSUMED",
            "2026": "CONTAMINATED / PARTIALLY_EVALUATED",
            "2027": "NOT_FETCHED / NOT_OBSERVED",
        }
        conditions = {item.condition for item in self.readiness_conditions}
        expected_state: ReadinessState = (
            "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
            if conditions == required
            and all(item.satisfied for item in self.readiness_conditions)
            and not self.unresolved_semantic_fields
            else "NOT_READY"
        )
        if (
            self.hypothesis_hash != HYPOTHESIS_3_HASH
            or self.ledger_hash != LEDGER_HASH
            or self.original_hypothesis_statement != ORIGINAL_HYPOTHESIS_STATEMENT
            or self.original_mechanism_description
            != ORIGINAL_MECHANISM_DESCRIPTION
            or self.original_falsifiable_prediction
            != ORIGINAL_FALSIFIABLE_PREDICTION
            or self.candidate_design_constraints != CANDIDATE_DESIGN_CONSTRAINTS
            or contamination != expected_contamination
            or self.readiness_state != expected_state
        ):
            raise ValueError("Exposure Control readiness identity or decision differs.")
        expected_hash = compute_readiness_hash(self)
        if self.readiness_hash != expected_hash:
            raise ValueError("Exposure Control readiness hash is inconsistent.")
        if self.readiness_id != uuid5(READINESS_NAMESPACE, expected_hash):
            raise ValueError("Exposure Control readiness ID is inconsistent.")
        return self


class ExposureControlReadinessGuard:
    """Reject execution and semantic invention outside M1-29."""

    @staticmethod
    def reject(action: str, *, year: int | None = None) -> None:
        prohibited = {
            "PROVIDER_ACCESS",
            "PRICE_READ",
            "SNAPSHOT_CREATION",
            "STRATEGY_RUN",
            "BENCHMARK_RUN",
            "BACKTEST_RUN",
            "METRICS_RUN",
            "CANDIDATE_SELECTION",
            "CANDIDATE_3_RUN",
            "SIGNAL_PERSISTENCE_INHERITANCE",
            "HOLDING_CONSTRAINT_INHERITANCE",
            "COMBINATION",
            "NEW_STRATEGY_VERSION",
            "STRATEGY_APPROVAL",
        }
        if action in prohibited or year == 2027:
            raise ValueError("M1-29 permits closure and readiness assessment only.")


def closure_document(closure: HoldingConstraintResearchClosure) -> dict[str, object]:
    return closure.model_dump(mode="json", exclude={"closure_id", "closure_hash"})


def compute_closure_hash(closure: HoldingConstraintResearchClosure) -> str:
    return _sha256(closure_document(closure))


def finalize_closure(values: dict[str, object]) -> HoldingConstraintResearchClosure:
    provisional = HoldingConstraintResearchClosure.model_construct(
        **cast(Any, values), closure_id=UUID(int=0), closure_hash="0" * 64
    )
    closure_hash = compute_closure_hash(provisional)
    return HoldingConstraintResearchClosure.model_validate(
        {
            **values,
            "closure_id": uuid5(CLOSURE_NAMESPACE, closure_hash),
            "closure_hash": closure_hash,
        }
    )


def readiness_document(
    readiness: ExposureControlResearchReadiness,
) -> dict[str, object]:
    return readiness.model_dump(
        mode="json", exclude={"readiness_id", "readiness_hash"}
    )


def compute_readiness_hash(readiness: ExposureControlResearchReadiness) -> str:
    return _sha256(readiness_document(readiness))


def finalize_readiness(values: dict[str, object]) -> ExposureControlResearchReadiness:
    conditions = cast(
        tuple[ExposureControlReadinessCondition, ...], values["readiness_conditions"]
    )
    unresolved = cast(tuple[str, ...], values["unresolved_semantic_fields"])
    state: ReadinessState = (
        "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
        if len(conditions) == 12
        and all(item.satisfied for item in conditions)
        and not unresolved
        else "NOT_READY"
    )
    complete = {**values, "readiness_state": state}
    provisional = ExposureControlResearchReadiness.model_construct(
        **cast(Any, complete), readiness_id=UUID(int=0), readiness_hash="0" * 64
    )
    readiness_hash = compute_readiness_hash(provisional)
    return ExposureControlResearchReadiness.model_validate(
        {
            **complete,
            "readiness_id": uuid5(READINESS_NAMESPACE, readiness_hash),
            "readiness_hash": readiness_hash,
        }
    )


def _sha256(document: object) -> str:
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()
