"""Immutable M1-34 Turnover Control semantic and readiness contracts."""

from __future__ import annotations

import hashlib
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.hypothesis3_closure_hypothesis4_readiness_models import (
    Hypothesis4ContaminationStatus,
    Hypothesis4DatasetStatus,
)

TURNOVER_CONTROL_SEMANTIC_SPECIFICATION_VERSION: Literal[1] = 1
TURNOVER_CONTROL_READINESS_AMENDMENT_VERSION: Literal[1] = 1
SPECIFICATION_NAMESPACE = UUID("42867973-ce77-5e6d-b6ef-41548fa05545")
AMENDMENT_NAMESPACE = UUID("57a4371e-8986-5d63-81c1-576580c023b9")

M1_33_READINESS_HASH = (
    "43fb54ce0d01acef6183b6cda7caf83d742375ba8054b82f6d600c1ad28c9c3f"
)
M1_33_EXPOSURE_CLOSURE_HASH = (
    "2df91cd8a4708d52b0633a1e241f3c3b160b15cb76848827c1eedc694b4c9b97"
)
M1_32_EVALUATION_HASH = (
    "89fb167ac7afe3ecde5fdf486c4265a1a4c048a72306d478b6cf57bfa505820d"
)
M1_32_PROVENANCE_AMENDMENT_HASH = (
    "52db9c01a8a28decc4800cade3c42470fa5404fe07ebabac9cf3270fb4595632"
)
LEDGER_HASH = "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
HYPOTHESIS_4_HASH = "a63b046fbf587a0a9f2aa6fbd9214397a2e869b863306bc80017a7a4c06c92e8"
ORIGINAL_HYPOTHESIS_STATEMENT = (
    "A structural turnover-control mechanism may reduce the economic drag of "
    "repeated transitions under unchanged cost assumptions."
)
ORIGINAL_FALSIFIABLE_PREDICTION = (
    "Under identical commission and slippage assumptions on predeclared "
    "independent data, a turnover-control-only variant lowers both turnover "
    "and execution cost; failure on either falsifies the claim."
)
SEMANTIC_SUPPLEMENT_PROVENANCE = "M1-34_ARCHITECTURE_APPROVED_SEMANTIC_SUPPLEMENT"
MECHANISM_TYPE = "SYMMETRIC_SMA_HYSTERESIS_BAND"
CHANGED_DIMENSION = "turnover_hysteresis_band_bps"
CONTROLLED_OBJECT = "RAW_REGIME_TRANSITION_ELIGIBILITY"
LAYER_BOUNDARY = "STATEFUL_SIGNAL_REGIME_LAYER_EXECUTION_UNCHANGED"
UPPER_THRESHOLD_FORMULA = "visible_SMA5 * (1 + turnover_hysteresis_band_bps / 10000)"
LOWER_THRESHOLD_FORMULA = "visible_SMA5 * (1 - turnover_hysteresis_band_bps / 10000)"
OFF_STATE_RULE = "CLOSE_STRICTLY_ABOVE_UPPER_THRESHOLD_TRANSITIONS_TO_ON"
ON_STATE_RULE = "CLOSE_AT_OR_BELOW_LOWER_THRESHOLD_TRANSITIONS_TO_OFF"
EQUALITY_SEMANTICS = "UPPER_EQUALITY_STAYS_OFF_LOWER_EQUALITY_TRANSITIONS_TO_OFF"
DEADBAND_SEMANTICS = (
    "LOWER_THRESHOLD_LESS_THAN_CLOSE_LESS_THAN_OR_EQUAL_TO_UPPER_THRESHOLD_"
    "PRESERVES_PREVIOUS_REGIME"
)
BASELINE_EQUIVALENCE = "ZERO_BAND_REPRODUCES_COMPLETE_BASELINE_RAW_REGIME_SEQUENCE"

RESOLVED_SEMANTIC_FIELDS = (
    ("UNIQUE_CONTROL_VARIABLE", CHANGED_DIMENSION),
    ("CONTROLLED_OBJECT", CONTROLLED_OBJECT),
    (
        "ENTRY_SEMANTICS",
        "OFF_TO_ON_ONLY_ABOVE_UPPER_SMA_HYSTERESIS_THRESHOLD",
    ),
    (
        "EXIT_SEMANTICS",
        "ON_TO_OFF_AT_OR_BELOW_LOWER_SMA_HYSTERESIS_THRESHOLD",
    ),
    ("TARGET_EXPOSURE_SEMANTICS", "UNCHANGED_ON_1_OFF_0"),
    ("TIME_DEPENDENCE", "NO_EXPLICIT_TIME_DEPENDENCE"),
    ("COST_DEPENDENCE", "NONE"),
    ("PORTFOLIO_STATE_DEPENDENCE", "NONE"),
    (
        "SIGNAL_EXECUTION_LAYER_BOUNDARY",
        "STATEFUL_SIGNAL_REGIME_LAYER_EXECUTION_UNCHANGED",
    ),
)

WARMUP_SEMANTICS = (
    "COMPUTE_SMA_HISTORY_ONLY",
    "NO_FORMAL_REGIME_TRANSITION",
    "NO_POSITION",
    "NO_INTENT",
    "NO_TRADE",
    "NO_STRATEGY_STATE_ADVANCE",
    "NO_FORMAL_METRICS",
)

ANTI_COMBINATION_RULES = (
    "signal_persistence=DISABLED",
    "holding_constraint=DISABLED",
    "exposure_control=DISABLED",
    "cooldown=DISABLED",
    "rebalance_frequency_control=DISABLED",
    "order_size_threshold=DISABLED",
    "cost_aware_execution_gate=DISABLED",
)

CANDIDATE_DESIGN_CONSTRAINTS = (
    "include baseline turnover_hysteresis_band_bps=0",
    "future nonzero candidates must be positive integer basis points",
    "keep the candidate set small, bounded, symmetric, and interpretable",
    "prohibit broad-grid parameter search",
    "select values from mechanism considerations, not observed performance",
    "freeze candidates before real Hypothesis 4 Development",
    "do not select any nonzero candidate during M1-34",
)

PRIMARY_MECHANISM_METRICS = (
    "raw_regime_transition_count",
    "OFF_to_ON_transition_count",
    "ON_to_OFF_transition_count",
    "round_trip_count",
    "turnover",
    "execution_cost",
    "average_holding_duration",
    "time_invested",
    "average_capital_deployed",
)

ECONOMIC_METRICS = (
    "total_return",
    "CAGR",
    "max_drawdown",
    "annualized_volatility",
    "Sharpe",
    "dividend_income",
    "ending_equity",
)

ReadinessState = Literal["READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE", "NOT_READY"]
SemanticFieldName = Literal[
    "UNIQUE_CONTROL_VARIABLE",
    "CONTROLLED_OBJECT",
    "ENTRY_SEMANTICS",
    "EXIT_SEMANTICS",
    "TARGET_EXPOSURE_SEMANTICS",
    "TIME_DEPENDENCE",
    "COST_DEPENDENCE",
    "PORTFOLIO_STATE_DEPENDENCE",
    "SIGNAL_EXECUTION_LAYER_BOUNDARY",
]
ReadinessConditionName = Literal[
    "EXACT_H4_IDENTITY_VERIFIED",
    "ORIGINAL_LEDGER_TEXT_PRESERVED",
    "HYSTERESIS_MECHANISM_EXPLICIT",
    "SINGLE_VARIABLE_EXPLICIT",
    "BASELINE_ZERO_EXPLICIT",
    "BASELINE_EQUIVALENCE_EXPLICIT",
    "ENTRY_THRESHOLD_EXPLICIT",
    "EXIT_THRESHOLD_EXPLICIT",
    "EQUALITY_BOUNDARY_EXPLICIT",
    "TARGET_MAPPING_UNCHANGED",
    "INITIAL_STATE_EXPLICIT",
    "LAYER_BOUNDARY_EXPLICIT",
    "TIME_DEPENDENCE_EXPLICIT",
    "COST_DEPENDENCE_EXPLICIT",
    "PORTFOLIO_DEPENDENCE_EXPLICIT",
    "INDEPENDENT_FROM_PRIOR_HYPOTHESES",
    "CANDIDATE_VALUES_NOT_SELECTED",
    "CONTAMINATION_EXPLICIT",
    "NO_REAL_RESEARCH_EXECUTION",
    "FUTURE_2027_UNTOUCHED",
]

REQUIRED_READINESS_CONDITIONS: set[ReadinessConditionName] = {
    "EXACT_H4_IDENTITY_VERIFIED",
    "ORIGINAL_LEDGER_TEXT_PRESERVED",
    "HYSTERESIS_MECHANISM_EXPLICIT",
    "SINGLE_VARIABLE_EXPLICIT",
    "BASELINE_ZERO_EXPLICIT",
    "BASELINE_EQUIVALENCE_EXPLICIT",
    "ENTRY_THRESHOLD_EXPLICIT",
    "EXIT_THRESHOLD_EXPLICIT",
    "EQUALITY_BOUNDARY_EXPLICIT",
    "TARGET_MAPPING_UNCHANGED",
    "INITIAL_STATE_EXPLICIT",
    "LAYER_BOUNDARY_EXPLICIT",
    "TIME_DEPENDENCE_EXPLICIT",
    "COST_DEPENDENCE_EXPLICIT",
    "PORTFOLIO_DEPENDENCE_EXPLICIT",
    "INDEPENDENT_FROM_PRIOR_HYPOTHESES",
    "CANDIDATE_VALUES_NOT_SELECTED",
    "CONTAMINATION_EXPLICIT",
    "NO_REAL_RESEARCH_EXECUTION",
    "FUTURE_2027_UNTOUCHED",
}


class TurnoverHysteresisBandValue(DomainModel):
    """Validation contract only; M1-34 selects no nonzero values."""

    role: Literal["BASELINE", "FUTURE_NONBASELINE"]
    basis_points: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_role(self) -> Self:
        if self.role == "BASELINE" and self.basis_points != 0:
            raise ValueError("Turnover Control baseline must equal zero bps.")
        if self.role == "FUTURE_NONBASELINE" and self.basis_points <= 0:
            raise ValueError("A future nonbaseline band must exceed zero bps.")
        return self


class ResolvedTurnoverSemanticField(DomainModel):
    field_name: SemanticFieldName
    resolved_value: str = Field(min_length=1)


class M134SideEffects(DomainModel):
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


class TurnoverControlSemanticSpecification(DomainModel):
    specification_version: Literal[1] = TURNOVER_CONTROL_SEMANTIC_SPECIFICATION_VERSION
    specification_id: UUID
    hypothesis_name: Literal["Turnover Control"]
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    ledger_status: Literal["PROPOSED"]
    original_priority: Literal[4]
    original_ledger_statement: str = Field(min_length=1)
    original_falsifiable_prediction: str = Field(min_length=1)
    semantic_supplement_provenance: Literal[
        "M1-34_ARCHITECTURE_APPROVED_SEMANTIC_SUPPLEMENT"
    ]
    previous_readiness_hash: Sha256Hex
    exposure_control_closure_hash: Sha256Hex
    exposure_control_evaluation_hash: Sha256Hex
    exposure_control_provenance_hash: Sha256Hex
    mechanism_type: Literal["SYMMETRIC_SMA_HYSTERESIS_BAND"]
    changed_dimension: Literal["turnover_hysteresis_band_bps"]
    variable_type: Literal["NON_NEGATIVE_INTEGER_BASIS_POINTS"]
    baseline_value_bps: Literal[0]
    baseline_identity: Literal["simple_trend_filter_target_percent@1.0.0"]
    controlled_object: Literal["RAW_REGIME_TRANSITION_ELIGIBILITY"]
    layer_boundary: Literal["STATEFUL_SIGNAL_REGIME_LAYER_EXECUTION_UNCHANGED"]
    band_ratio_formula: Literal["turnover_hysteresis_band_bps / 10000"]
    upper_threshold_formula: str = Field(min_length=1)
    lower_threshold_formula: str = Field(min_length=1)
    off_state_rule: str = Field(min_length=1)
    on_state_rule: str = Field(min_length=1)
    equality_semantics: str = Field(min_length=1)
    deadband_semantics: str = Field(min_length=1)
    baseline_equivalence: str = Field(min_length=1)
    initial_regime_state: Literal["OFF"]
    first_evaluation_bar_rule: Literal["APPLY_OFF_STATE_RULE"]
    warmup_semantics: tuple[str, ...] = Field(min_length=7, max_length=7)
    on_target_percent: Literal[1]
    off_target_percent: Literal[0]
    entry_semantics: Literal["OFF_TO_ON_ONLY_ABOVE_UPPER_SMA_HYSTERESIS_THRESHOLD"]
    exit_semantics: Literal["ON_TO_OFF_AT_OR_BELOW_LOWER_SMA_HYSTERESIS_THRESHOLD"]
    previous_regime_state_dependence: Literal["PREVIOUS_REGIME_STATE_DEPENDENCE"]
    allowed_regime_states: tuple[Literal["ON", "OFF"], Literal["ON", "OFF"]]
    explicit_time_dependence: Literal["NONE"]
    cost_dependence: Literal["NONE"]
    portfolio_state_dependence: Literal["NONE"]
    signal_persistence: Literal["DISABLED"]
    holding_constraint: Literal["DISABLED"]
    exposure_control: Literal["DISABLED"]
    cooldown: Literal["DISABLED"]
    rebalance_frequency_control: Literal["DISABLED"]
    order_size_threshold: Literal["DISABLED"]
    cost_aware_execution_gate: Literal["DISABLED"]
    execution_engine_unchanged: Literal[True]
    anti_combination_rules: tuple[str, ...] = Field(min_length=7, max_length=7)
    candidate_design_constraints: tuple[str, ...] = Field(min_length=1)
    candidate_values_frozen: Literal[False]
    candidate_values: tuple[int, ...] = Field(max_length=0)
    primary_mechanism_metrics: tuple[str, ...] = Field(min_length=1)
    economic_metrics: tuple[str, ...] = Field(min_length=1)
    performance_thresholds_created: Literal[False]
    development_dataset: Hypothesis4DatasetStatus
    validation_dataset: Hypothesis4DatasetStatus
    contamination_map: tuple[Hypothesis4ContaminationStatus, ...] = Field(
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
            "2010-2017": "OBSERVED_BY_HYPOTHESES_1_2_3",
            "2018-2021": "OBSERVED_BY_HYPOTHESES_1_2",
            "2025": "EVALUATED / STRICT_HOLDOUT_CONSUMED",
            "2026": "CONTAMINATED / PARTIALLY_EVALUATED",
            "2027": "NOT_FETCHED / NOT_OBSERVED",
        }
        if (
            self.hypothesis_hash != HYPOTHESIS_4_HASH
            or self.ledger_hash != LEDGER_HASH
            or self.original_ledger_statement != ORIGINAL_HYPOTHESIS_STATEMENT
            or self.original_falsifiable_prediction != ORIGINAL_FALSIFIABLE_PREDICTION
            or self.semantic_supplement_provenance != SEMANTIC_SUPPLEMENT_PROVENANCE
            or self.previous_readiness_hash != M1_33_READINESS_HASH
            or self.exposure_control_closure_hash != M1_33_EXPOSURE_CLOSURE_HASH
            or self.exposure_control_evaluation_hash != M1_32_EVALUATION_HASH
            or self.exposure_control_provenance_hash != M1_32_PROVENANCE_AMENDMENT_HASH
            or self.upper_threshold_formula != UPPER_THRESHOLD_FORMULA
            or self.lower_threshold_formula != LOWER_THRESHOLD_FORMULA
            or self.off_state_rule != OFF_STATE_RULE
            or self.on_state_rule != ON_STATE_RULE
            or self.equality_semantics != EQUALITY_SEMANTICS
            or self.deadband_semantics != DEADBAND_SEMANTICS
            or self.baseline_equivalence != BASELINE_EQUIVALENCE
            or self.warmup_semantics != WARMUP_SEMANTICS
            or self.allowed_regime_states != ("ON", "OFF")
            or self.anti_combination_rules != ANTI_COMBINATION_RULES
            or self.candidate_design_constraints != CANDIDATE_DESIGN_CONSTRAINTS
            or self.primary_mechanism_metrics != PRIMARY_MECHANISM_METRICS
            or self.economic_metrics != ECONOMIC_METRICS
            or contamination != expected_contamination
        ):
            raise ValueError("Turnover Control semantic specification differs.")
        expected_hash = compute_specification_hash(self)
        if self.specification_hash != expected_hash:
            raise ValueError("Turnover Control specification hash is inconsistent.")
        if self.specification_id != uuid5(SPECIFICATION_NAMESPACE, expected_hash):
            raise ValueError("Turnover Control specification ID is inconsistent.")
        return self


class TurnoverControlReadinessCondition(DomainModel):
    condition: ReadinessConditionName
    satisfied: bool
    evidence: str = Field(min_length=1)


class TurnoverControlReadinessAmendment(DomainModel):
    amendment_version: Literal[1] = TURNOVER_CONTROL_READINESS_AMENDMENT_VERSION
    amendment_id: UUID
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    previous_readiness_hash: Sha256Hex
    previous_readiness_state: Literal["NOT_READY"]
    historical_readiness_preserved: Literal[True]
    semantic_specification_hash: Sha256Hex
    resolved_semantic_fields: tuple[ResolvedTurnoverSemanticField, ...] = Field(
        min_length=9, max_length=9
    )
    unresolved_semantic_fields: tuple[str, ...] = Field(max_length=0)
    independent_from_signal_persistence: Literal[True]
    independent_from_holding_constraint: Literal[True]
    independent_from_exposure_control: Literal[True]
    combination_authorized: Literal[False]
    candidate_values_selected: Literal[False]
    candidate_values_frozen: Literal[False]
    candidate_values: tuple[int, ...] = Field(max_length=0)
    dataset_contamination_explicit: Literal[True]
    real_research_executed: Literal[False]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    readiness_conditions: tuple[TurnoverControlReadinessCondition, ...] = Field(
        min_length=20, max_length=20
    )
    side_effects: M134SideEffects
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
        conditions = {item.condition for item in self.readiness_conditions}
        expected_state: ReadinessState = (
            "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
            if resolved == RESOLVED_SEMANTIC_FIELDS
            and not self.unresolved_semantic_fields
            and conditions == REQUIRED_READINESS_CONDITIONS
            and all(item.satisfied for item in self.readiness_conditions)
            and not self.candidate_values_selected
            and not self.candidate_values_frozen
            and not self.candidate_values
            and not self.real_research_executed
            and self.year_2027_metadata_count == 0
            else "NOT_READY"
        )
        if (
            self.hypothesis_hash != HYPOTHESIS_4_HASH
            or self.ledger_hash != LEDGER_HASH
            or self.previous_readiness_hash != M1_33_READINESS_HASH
            or resolved != RESOLVED_SEMANTIC_FIELDS
            or self.new_readiness_state != expected_state
        ):
            raise ValueError("Turnover Control readiness amendment differs.")
        expected_hash = compute_amendment_hash(self)
        if self.amendment_hash != expected_hash:
            raise ValueError("Turnover Control amendment hash is inconsistent.")
        if self.amendment_id != uuid5(AMENDMENT_NAMESPACE, expected_hash):
            raise ValueError("Turnover Control amendment ID is inconsistent.")
        return self


class M134ResearchGuard:
    @staticmethod
    def reject(action: str, *, year: int | None = None) -> None:
        prohibited = {
            "STRATEGY_RUN",
            "BENCHMARK_RUN",
            "BACKTEST_RUN",
            "METRICS_RUN",
            "PROVIDER_ACCESS",
            "MARKET_PERFORMANCE_READ",
            "CANDIDATE_SELECTION",
            "RUNTIME_CREATION",
            "STRATEGY_VERSION_CREATION",
            "APPROVAL",
            "PRODUCTION_WRITE",
        }
        if action in prohibited or year == 2027:
            raise ResearchProtocolError(f"M1-34 prohibits {action}.")


def specification_document(
    specification: TurnoverControlSemanticSpecification,
) -> dict[str, object]:
    return specification.model_dump(
        mode="json", exclude={"specification_id", "specification_hash"}
    )


def compute_specification_hash(
    specification: TurnoverControlSemanticSpecification,
) -> str:
    return _sha256(specification_document(specification))


def finalize_specification(
    values: dict[str, object],
) -> TurnoverControlSemanticSpecification:
    provisional = TurnoverControlSemanticSpecification.model_construct(
        **cast(Any, values),
        specification_id=UUID(int=0),
        specification_hash="0" * 64,
    )
    specification_hash = compute_specification_hash(provisional)
    return TurnoverControlSemanticSpecification.model_validate(
        {
            **values,
            "specification_id": uuid5(SPECIFICATION_NAMESPACE, specification_hash),
            "specification_hash": specification_hash,
        }
    )


def amendment_document(
    amendment: TurnoverControlReadinessAmendment,
) -> dict[str, object]:
    return amendment.model_dump(mode="json", exclude={"amendment_id", "amendment_hash"})


def compute_amendment_hash(amendment: TurnoverControlReadinessAmendment) -> str:
    return _sha256(amendment_document(amendment))


def finalize_amendment(
    values: dict[str, object],
) -> TurnoverControlReadinessAmendment:
    conditions = cast(
        tuple[TurnoverControlReadinessCondition, ...],
        values["readiness_conditions"],
    )
    resolved = cast(
        tuple[ResolvedTurnoverSemanticField, ...],
        values["resolved_semantic_fields"],
    )
    condition_names = {item.condition for item in conditions}
    state: ReadinessState = (
        "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
        if tuple((item.field_name, item.resolved_value) for item in resolved)
        == RESOLVED_SEMANTIC_FIELDS
        and not cast(tuple[str, ...], values["unresolved_semantic_fields"])
        and condition_names == REQUIRED_READINESS_CONDITIONS
        and all(item.satisfied for item in conditions)
        and not values["candidate_values_selected"]
        and not values["candidate_values_frozen"]
        and not values["candidate_values"]
        and not values["real_research_executed"]
        and values["year_2027_metadata_count"] == 0
        else "NOT_READY"
    )
    complete = {**values, "new_readiness_state": state}
    provisional = TurnoverControlReadinessAmendment.model_construct(
        **cast(Any, complete),
        amendment_id=UUID(int=0),
        amendment_hash="0" * 64,
    )
    amendment_hash = compute_amendment_hash(provisional)
    return TurnoverControlReadinessAmendment.model_validate(
        {
            **complete,
            "amendment_id": uuid5(AMENDMENT_NAMESPACE, amendment_hash),
            "amendment_hash": amendment_hash,
        }
    )


def _sha256(document: object) -> str:
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()
