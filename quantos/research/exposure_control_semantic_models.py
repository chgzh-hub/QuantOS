"""Immutable M1-30 Exposure Control semantic and readiness contracts."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.exposure_control_readiness_models import (
    CrossHypothesisContaminationStatus,
    MultiHypothesisDatasetStatus,
    ReadinessSideEffects,
)

EXPOSURE_CONTROL_SEMANTIC_SPECIFICATION_VERSION: Literal[1] = 1
EXPOSURE_CONTROL_READINESS_AMENDMENT_VERSION: Literal[1] = 1
SPECIFICATION_NAMESPACE = UUID("667b610b-251d-5c71-9898-d67c2ed97162")
AMENDMENT_NAMESPACE = UUID("b30f8d42-f3a5-5e38-8592-3c72dcb00c40")

M1_29_READINESS_HASH = (
    "c115da0d43eee6898c1570e29722af08342831b542d634de91e60942500521ba"
)
M1_29_HOLDING_CLOSURE_HASH = (
    "88686b9e90b33952afc0b349fb77ba22b946d3482dc315bfde4db68db931d52e"
)
M1_28_SYNTHESIS_HASH = (
    "76e933107a8fce23e72769fc5c3028f2b1ebee1bf9ab9115e52fd059becff043"
)
HYPOTHESIS_3_HASH = "1a9a9fdee69fad4b484184c3c1568588c425128b9a663b355d85d422d7c99085"
LEDGER_HASH = "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
EXECUTION_COST_HASH = "62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133"
ORIGINAL_HYPOTHESIS_STATEMENT = (
    "A predeclared exposure-control mechanism may preserve some risk reduction "
    "while making the opportunity cost of cash explicit."
)
ORIGINAL_FALSIFIABLE_PREDICTION = (
    "On predeclared independent data, an exposure-control-only variant changes "
    "time invested and average capital deployed in its declared direction; "
    "absent that exposure change, the mechanism is falsified."
)
RESOLVED_SEMANTIC_FIELDS = (
    ("exposure_control_variable", "off_state_target_percent"),
    ("fixed_or_dynamic_exposure", "FIXED"),
    ("on_state_target_behavior", "TARGET_PERCENT_1"),
    (
        "off_state_target_behavior",
        "TARGET_PERCENT_EQUALS_OFF_STATE_TARGET_PERCENT",
    ),
    ("volatility_dependency", "NONE"),
    (
        "entry_exit_signal_effect",
        "RAW_SMA5_REGIME_UNCHANGED_TARGET_MAPPING_ONLY",
    ),
)
FIXED_VARIABLES = (
    "baseline_runtime=simple_trend_filter_target_percent@1.0.0",
    "sma_period=5",
    "raw_regime_rule=close > visible SMA5",
    "on_state_target_percent=1",
    "position_sizing=TARGET_PERCENT_V1",
    "execution=NEXT_BAR_CLOSE",
    "commission=0.001 proportional",
    "slippage=5 bps adverse",
    f"execution_cost_hash={EXECUTION_COST_HASH}",
    "adjustment=NONE",
    "corporate_action_accounting=v1",
    "long-only, cash-only, no leverage, no short",
)
CANDIDATE_DESIGN_CONSTRAINTS = (
    "include baseline off_state_target_percent=0",
    "freeze only a very small bounded nonzero candidate set",
    "require 0 < nonbaseline off_state_target_percent < 1",
    "keep every candidate fixed within a run",
    "prohibit a 0-to-1 optimization grid",
    "prohibit market-performance-based candidate selection",
    "freeze candidates before Hypothesis 3 Development execution",
)

ReadinessState = Literal["READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE", "NOT_READY"]
ReadinessConditionName = Literal[
    "AUTHORITY_HASHES_VERIFIED",
    "SIX_SEMANTIC_FIELDS_RESOLVED",
    "MECHANISM_INDEPENDENT",
    "DATASET_CONTAMINATION_EXPLICIT",
    "CANDIDATES_NOT_SELECTED",
    "NO_REAL_RESEARCH_EXECUTION",
    "FUTURE_2027_UNTOUCHED",
]


class ExposureControlCandidateValue(DomainModel):
    """Validation contract for future values; M1-30 selects none."""

    role: Literal["BASELINE", "NONBASELINE"]
    off_state_target_percent: Decimal = Field(ge=Decimal("0"), lt=Decimal("1"))

    @model_validator(mode="after")
    def validate_role(self) -> Self:
        if self.role == "BASELINE" and self.off_state_target_percent != 0:
            raise ValueError("Exposure Control baseline must equal zero.")
        if self.role == "NONBASELINE" and self.off_state_target_percent <= 0:
            raise ValueError("A nonbaseline Exposure Control value must exceed zero.")
        return self


class ResolvedSemanticField(DomainModel):
    field_name: Literal[
        "exposure_control_variable",
        "fixed_or_dynamic_exposure",
        "on_state_target_behavior",
        "off_state_target_behavior",
        "volatility_dependency",
        "entry_exit_signal_effect",
    ]
    resolved_value: str = Field(min_length=1)


class ExposureControlSemanticSpecification(DomainModel):
    specification_version: Literal[1] = EXPOSURE_CONTROL_SEMANTIC_SPECIFICATION_VERSION
    specification_id: UUID
    hypothesis_name: Literal["Exposure Control"]
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    original_priority: Literal[3]
    original_ledger_statement: str = Field(min_length=1)
    original_falsifiable_prediction: str = Field(min_length=1)
    semantic_supplement_provenance: Literal[
        "M1-30_ARCHITECTURE_APPROVED_SEMANTIC_SUPPLEMENT"
    ]
    previous_readiness_hash: Sha256Hex
    holding_constraint_closure_hash: Sha256Hex
    holding_constraint_synthesis_hash: Sha256Hex
    changed_dimension: Literal["off_state_target_percent"]
    variable_type: Literal["DECIMAL_BOUNDED_RATIO_0_INCLUSIVE_1_EXCLUSIVE"]
    baseline_value: Decimal = Field(ge=Decimal("0"), lt=Decimal("1"))
    control_type: Literal["FIXED_TWO_STATE_EXPOSURE_MAPPING"]
    on_state_target: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    off_state_target: Literal["off_state_target_percent"]
    initial_off_behavior: Literal["TARGET_PERCENT_EQUALS_OFF_STATE_TARGET_PERCENT"]
    raw_sma5_regime_rule: Literal["CLOSE_GREATER_THAN_VISIBLE_SMA5_IS_ON_OTHERWISE_OFF"]
    signal_semantics: Literal["RAW_SMA5_REGIME_UNCHANGED"]
    entry_exit_interpretation: Literal["REGIME_TO_TARGET_MAPPING_NOT_BINARY_ENTRY_EXIT"]
    on_to_off_behavior: Literal[
        "TARGET_PERCENT_EQUALS_OFF_STATE_TARGET_PERCENT_PARTIAL_REDUCTION_IF_NONZERO"
    ]
    off_to_on_behavior: Literal["TARGET_PERCENT_1"]
    path_dependence: Literal["NONE"]
    volatility_dependency: Literal["NONE"]
    dynamic_control_prohibited: Literal[True]
    signal_persistence: Literal["DISABLED"]
    holding_constraint: Literal["DISABLED"]
    combination_authorized: Literal[False]
    position_sizing: Literal["TARGET_PERCENT_V1"]
    execution_mode: Literal["NEXT_BAR_CLOSE"]
    execution_cost_hash: Sha256Hex
    adjustment: Literal["NONE"]
    corporate_action_accounting: Literal["V1"]
    long_only: Literal[True]
    cash_only: Literal[True]
    leverage_allowed: Literal[False]
    short_allowed: Literal[False]
    fixed_variables: tuple[str, ...] = Field(min_length=1)
    candidate_design_constraints: tuple[str, ...] = Field(min_length=1)
    candidate_values_frozen: Literal[False]
    candidate_values: tuple[Decimal, ...] = Field(max_length=0)
    primary_mechanism_metrics: tuple[
        Literal["average_capital_deployed"],
        Literal["average_target_exposure"],
    ]
    development_dataset: MultiHypothesisDatasetStatus
    validation_dataset: MultiHypothesisDatasetStatus
    contamination_map: tuple[CrossHypothesisContaminationStatus, ...] = Field(
        min_length=5, max_length=5
    )
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    provider_calls: Literal[0]
    code_provenance: str = Field(min_length=1)
    specification_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_specification(self) -> Self:
        contamination = {item.interval: item.state for item in self.contamination_map}
        expected_contamination = {
            "2010-2017": "OBSERVED_BY_HYPOTHESIS_1_AND_HYPOTHESIS_2",
            "2018-2021": "OBSERVED_BY_HYPOTHESIS_1_AND_HYPOTHESIS_2",
            "2025": "EVALUATED / STRICT_HOLDOUT_CONSUMED",
            "2026": "CONTAMINATED / PARTIALLY_EVALUATED",
            "2027": "NOT_FETCHED / NOT_OBSERVED",
        }
        if (
            self.hypothesis_hash != HYPOTHESIS_3_HASH
            or self.ledger_hash != LEDGER_HASH
            or self.original_ledger_statement != ORIGINAL_HYPOTHESIS_STATEMENT
            or self.original_falsifiable_prediction != ORIGINAL_FALSIFIABLE_PREDICTION
            or self.previous_readiness_hash != M1_29_READINESS_HASH
            or self.holding_constraint_closure_hash != M1_29_HOLDING_CLOSURE_HASH
            or self.holding_constraint_synthesis_hash != M1_28_SYNTHESIS_HASH
            or self.baseline_value != 0
            or self.on_state_target != 1
            or self.execution_cost_hash != EXECUTION_COST_HASH
            or self.fixed_variables != FIXED_VARIABLES
            or self.candidate_design_constraints != CANDIDATE_DESIGN_CONSTRAINTS
            or contamination != expected_contamination
        ):
            raise ValueError("Exposure Control semantic specification differs.")
        expected_hash = compute_specification_hash(self)
        if self.specification_hash != expected_hash:
            raise ValueError("Exposure Control specification hash is inconsistent.")
        if self.specification_id != uuid5(SPECIFICATION_NAMESPACE, expected_hash):
            raise ValueError("Exposure Control specification ID is inconsistent.")
        return self


class ExposureControlReadinessCondition(DomainModel):
    condition: ReadinessConditionName
    satisfied: bool
    evidence: str = Field(min_length=1)


class ExposureControlReadinessAmendment(DomainModel):
    amendment_version: Literal[1] = EXPOSURE_CONTROL_READINESS_AMENDMENT_VERSION
    amendment_id: UUID
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    previous_readiness_hash: Sha256Hex
    previous_readiness_state: Literal["NOT_READY"]
    historical_readiness_preserved: Literal[True]
    semantic_specification_hash: Sha256Hex
    resolved_semantic_fields: tuple[
        ResolvedSemanticField,
        ResolvedSemanticField,
        ResolvedSemanticField,
        ResolvedSemanticField,
        ResolvedSemanticField,
        ResolvedSemanticField,
    ]
    unresolved_semantic_fields: tuple[str, ...] = Field(max_length=0)
    independent_from_signal_persistence: Literal[True]
    independent_from_holding_constraint: Literal[True]
    combination_authorized: Literal[False]
    candidate_values_selected: Literal[False]
    candidate_values: tuple[Decimal, ...] = Field(max_length=0)
    dataset_contamination_explicit: Literal[True]
    real_research_executed: Literal[False]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    readiness_conditions: tuple[
        ExposureControlReadinessCondition,
        ExposureControlReadinessCondition,
        ExposureControlReadinessCondition,
        ExposureControlReadinessCondition,
        ExposureControlReadinessCondition,
        ExposureControlReadinessCondition,
        ExposureControlReadinessCondition,
    ]
    side_effects: ReadinessSideEffects
    new_readiness_state: ReadinessState
    readiness_rationale: tuple[str, ...] = Field(min_length=1)
    code_provenance: str = Field(min_length=1)
    amendment_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_amendment(self) -> Self:
        resolved = tuple(
            (item.field_name, item.resolved_value)
            for item in self.resolved_semantic_fields
        )
        required_conditions: set[ReadinessConditionName] = {
            "AUTHORITY_HASHES_VERIFIED",
            "SIX_SEMANTIC_FIELDS_RESOLVED",
            "MECHANISM_INDEPENDENT",
            "DATASET_CONTAMINATION_EXPLICIT",
            "CANDIDATES_NOT_SELECTED",
            "NO_REAL_RESEARCH_EXECUTION",
            "FUTURE_2027_UNTOUCHED",
        }
        actual_conditions = {item.condition for item in self.readiness_conditions}
        expected_state: ReadinessState = (
            "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
            if resolved == RESOLVED_SEMANTIC_FIELDS
            and not self.unresolved_semantic_fields
            and actual_conditions == required_conditions
            and all(item.satisfied for item in self.readiness_conditions)
            and not self.candidate_values_selected
            and not self.candidate_values
            and not self.real_research_executed
            and self.year_2027_metadata_count == 0
            else "NOT_READY"
        )
        if (
            self.hypothesis_hash != HYPOTHESIS_3_HASH
            or self.ledger_hash != LEDGER_HASH
            or self.previous_readiness_hash != M1_29_READINESS_HASH
            or resolved != RESOLVED_SEMANTIC_FIELDS
            or self.new_readiness_state != expected_state
        ):
            raise ValueError("Exposure Control readiness amendment differs.")
        expected_hash = compute_amendment_hash(self)
        if self.amendment_hash != expected_hash:
            raise ValueError("Exposure Control amendment hash is inconsistent.")
        if self.amendment_id != uuid5(AMENDMENT_NAMESPACE, expected_hash):
            raise ValueError("Exposure Control amendment ID is inconsistent.")
        return self


def specification_document(
    specification: ExposureControlSemanticSpecification,
) -> dict[str, object]:
    return specification.model_dump(
        mode="json", exclude={"specification_id", "specification_hash"}
    )


def compute_specification_hash(
    specification: ExposureControlSemanticSpecification,
) -> str:
    return _sha256(specification_document(specification))


def finalize_specification(
    values: dict[str, object],
) -> ExposureControlSemanticSpecification:
    provisional = ExposureControlSemanticSpecification.model_construct(
        **cast(Any, values),
        specification_id=UUID(int=0),
        specification_hash="0" * 64,
    )
    specification_hash = compute_specification_hash(provisional)
    return ExposureControlSemanticSpecification.model_validate(
        {
            **values,
            "specification_id": uuid5(SPECIFICATION_NAMESPACE, specification_hash),
            "specification_hash": specification_hash,
        }
    )


def amendment_document(
    amendment: ExposureControlReadinessAmendment,
) -> dict[str, object]:
    return amendment.model_dump(mode="json", exclude={"amendment_id", "amendment_hash"})


def compute_amendment_hash(amendment: ExposureControlReadinessAmendment) -> str:
    return _sha256(amendment_document(amendment))


def finalize_amendment(
    values: dict[str, object],
) -> ExposureControlReadinessAmendment:
    conditions = cast(
        tuple[ExposureControlReadinessCondition, ...],
        values["readiness_conditions"],
    )
    resolved = cast(
        tuple[ResolvedSemanticField, ...], values["resolved_semantic_fields"]
    )
    expected_resolved = (
        tuple((item.field_name, item.resolved_value) for item in resolved)
        == RESOLVED_SEMANTIC_FIELDS
    )
    state: ReadinessState = (
        "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
        if expected_resolved
        and not cast(tuple[str, ...], values["unresolved_semantic_fields"])
        and len(conditions) == 7
        and all(item.satisfied for item in conditions)
        and not values["candidate_values_selected"]
        and not values["candidate_values"]
        and not values["real_research_executed"]
        and values["year_2027_metadata_count"] == 0
        else "NOT_READY"
    )
    complete = {**values, "new_readiness_state": state}
    provisional = ExposureControlReadinessAmendment.model_construct(
        **cast(Any, complete), amendment_id=UUID(int=0), amendment_hash="0" * 64
    )
    amendment_hash = compute_amendment_hash(provisional)
    return ExposureControlReadinessAmendment.model_validate(
        {
            **complete,
            "amendment_id": uuid5(AMENDMENT_NAMESPACE, amendment_hash),
            "amendment_hash": amendment_hash,
        }
    )


def _sha256(document: object) -> str:
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()
