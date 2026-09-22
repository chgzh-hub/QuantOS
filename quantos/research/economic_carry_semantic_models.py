"""Immutable M1-41 Economic Carry semantic and readiness contracts."""

from __future__ import annotations

import hashlib
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.turnover_control_closure_hypothesis5_readiness_models import (
    Hypothesis5ContaminationStatus,
    Hypothesis5DatasetStatus,
)

ECONOMIC_CARRY_SEMANTIC_SPECIFICATION_VERSION: Literal[1] = 1
ECONOMIC_CARRY_READINESS_AMENDMENT_VERSION: Literal[1] = 1
SPECIFICATION_NAMESPACE = UUID("b37e1a90-3cc2-5f7f-8d09-85b9ec43b2a1")
AMENDMENT_NAMESPACE = UUID("a1f6d707-0abc-5d78-a9ad-37f63ea7fdbc")

M1_40_READINESS_HASH = (
    "9d48ed42ca63a29548503708b7283e94d1ce2a55fa23db9236c58ad977b96010"
)
M1_40_H4_CLOSURE_HASH = (
    "ca59c2fbbbe1d769b2814eef4f71cc3fc46add68fc30d0170715ae11cd7239c1"
)
M1_39_SYNTHESIS_HASH = (
    "85c5b4ef36c46483f99fed83b30a909dec51d586f5744300aa92c39bac9988ad"
)
LEDGER_HASH = "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
HYPOTHESIS_5_HASH = "5d0c3dfb7037f001ee7279428bb102716467b168f8cf087a4bfbc93d01791749"
DEVELOPMENT_SNAPSHOT_HASH = (
    "9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60"
)
VALIDATION_SNAPSHOT_HASH = (
    "1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6"
)
CORPORATE_ACTION_QUALIFICATION_HASH = (
    "2cb5b9b61fe6e3bfc07b6bb352808389491ed746c93c569cc5872c6a6bbb6329"
)
CORPORATE_ACTION_BINDING_HASH = (
    "1164e98a0f4caea70ad3994999a82e968bbe2edd909a05ba74daba5df7f892d3"
)

ORIGINAL_HYPOTHESIS_STATEMENT = (
    "Holding continuity may increase incidental dividend entitlement, but "
    "economic carry should remain an accounting outcome rather than a "
    "return-optimization target."
)
ORIGINAL_FALSIFIABLE_PREDICTION = (
    "On predeclared independent data, a continuity-only variant increases "
    "entitlement continuity without any post hoc ex-date targeting; no increase "
    "in continuity falsifies the mechanism claim."
)
SEMANTIC_SUPPLEMENT_PROVENANCE = "M1-41_ARCHITECTURE_APPROVED_SEMANTIC_SUPPLEMENT"
MECHANISM_TYPE = "EXIT_ONLY_CONTINUITY_GRACE"
CHANGED_DIMENSION = "exit_continuity_grace_bars"
CONTROLLED_LAYER = "STATEFUL_EXIT_TRANSITION_LAYER"
BASELINE_IDENTITY = "simple_trend_filter_target_percent@1.0.0"
RAW_REGIME_DEFINITION = (
    "close > visible_SMA5 => RAW_ON; close <= visible_SMA5 => RAW_OFF"
)
ENTRY_SEMANTICS = "UNCHANGED_BASELINE_IMMEDIATE_ENTRY"
EXIT_SEMANTICS = "EXIT_AFTER_CONSECUTIVE_RAW_OFF_COUNT_EXCEEDS_GRACE"
TARGET_MAPPING = "UNCHANGED_ON_1_OFF_0"
TIME_DEPENDENCE = "EXIT_SIDE_CONSECUTIVE_RAW_OFF_COUNT_DEPENDENCE"
BASELINE_EQUIVALENCE = "GRACE_ZERO_REPRODUCES_COMPLETE_BASELINE_REGIME_SEQUENCE"
POINT_IN_TIME_RULE = "DECISION_USES_ONLY_INFORMATION_VISIBLE_AT_CURRENT_BAR"
LOOKAHEAD_PROTECTION = "RUNTIME_BLIND_TO_ALL_DIVIDEND_CORPORATE_ACTION_FACTS"
ACCOUNTING_DEPENDENCY = "POST_STRATEGY_ACCOUNTING_ONLY"
PRIMARY_MECHANISM_METRIC = "dividend_entitlement_event_count"
PRIMARY_MECHANISM_CRITERION = (
    "candidate.dividend_entitlement_event_count > "
    "baseline.dividend_entitlement_event_count"
)
EQUALITY_OUTCOME = "NO_INCREASE_IN_ENTITLEMENT_CONTINUITY"

RUNTIME_ALLOWED_INPUTS = (
    "point_in_time_price_bars",
    "visible_SMA5",
    "current_strategy_ON_OFF_state",
    "consecutive_raw_off_count",
    "frozen_exit_continuity_grace_bars",
)
FORBIDDEN_CORPORATE_ACTION_INPUTS = (
    "ex_date",
    "record_date",
    "payment_date",
    "dividend_amount",
    "dividend_yield",
    "future_corporate_actions",
    "known_upcoming_dividend",
    "previous_dividend_profitability",
)
ACCOUNTING_SEQUENCE = (
    "market_bars",
    "strategy_states_and_targets",
    "execution_and_positions",
    "frozen_position_history",
    "corporate_action_entitlement_accounting",
    "research_metrics",
)
ADDITIONAL_ENTITLEMENT_METRICS = (
    "dividend_entitlement_event_count",
    "dividend_entitled_share_quantity",
    "dividend_income",
)
CONTINUITY_DIAGNOSTICS = (
    "exit_deferral_count",
    "deferred_exit_bar_count",
    "continuous_invested_bar_count",
    "time_invested",
    "average_holding_duration",
    "raw_regime_transitions",
    "executed_position_transitions",
)
ECONOMIC_METRICS = (
    "total_return",
    "CAGR",
    "max_drawdown",
    "volatility",
    "Sharpe",
    "dividend_income",
    "ending_equity",
    "turnover",
    "execution_cost",
)
FUTURE_CANDIDATE_CONSTRAINTS = (
    "include baseline exit_continuity_grace_bars=0",
    "positive candidates must be small and bounded",
    "candidate values must be non-negative integers",
    "candidate values must be interpretable",
    "broad-grid parameter search is prohibited",
    "candidate values must not use dividend-event alignment",
    "candidate values must be frozen before Development performance access",
)

RESOLVED_SEMANTIC_FIELDS = (
    ("CHANGED_DIMENSION", CHANGED_DIMENSION),
    ("CONTROLLED_LAYER", CONTROLLED_LAYER),
    ("ENTRY_SEMANTICS", ENTRY_SEMANTICS),
    ("EXIT_SEMANTICS", EXIT_SEMANTICS),
    ("TARGET_SEMANTICS", TARGET_MAPPING),
    ("HOLDING_AGE_DEPENDENCY", "NONE"),
    ("DIVIDEND_RUNTIME_DEPENDENCY", "NONE"),
    ("CORPORATE_ACTION_ACCOUNTING_DEPENDENCY", ACCOUNTING_DEPENDENCY),
    ("LOOKAHEAD_PROTECTION", LOOKAHEAD_PROTECTION),
    ("TIME_DEPENDENCE", TIME_DEPENDENCE),
)

ReadinessState = Literal["READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE", "NOT_READY"]
SemanticFieldName = Literal[
    "CHANGED_DIMENSION",
    "CONTROLLED_LAYER",
    "ENTRY_SEMANTICS",
    "EXIT_SEMANTICS",
    "TARGET_SEMANTICS",
    "HOLDING_AGE_DEPENDENCY",
    "DIVIDEND_RUNTIME_DEPENDENCY",
    "CORPORATE_ACTION_ACCOUNTING_DEPENDENCY",
    "LOOKAHEAD_PROTECTION",
    "TIME_DEPENDENCE",
]
ReadinessConditionName = Literal[
    "EXACT_H5_IDENTITY_VERIFIED",
    "ORIGINAL_LEDGER_TEXT_PRESERVED",
    "EXIT_ONLY_CONTINUITY_GRACE_EXPLICIT",
    "SINGLE_VARIABLE_EXPLICIT",
    "BASELINE_ZERO_EXPLICIT",
    "ENTRY_UNCHANGED",
    "EXIT_RULE_EXPLICIT",
    "RESET_SEMANTICS_EXPLICIT",
    "TARGET_MAPPING_UNCHANGED",
    "H1_INDEPENDENCE_EXPLICIT",
    "H2_INDEPENDENCE_EXPLICIT",
    "H3_INDEPENDENCE_EXPLICIT",
    "H4_INDEPENDENCE_EXPLICIT",
    "CORPORATE_ACTIONS_ABSENT_FROM_RUNTIME",
    "ENTITLEMENT_ACCOUNTING_POST_STRATEGY_ONLY",
    "PRIMARY_ENTITLEMENT_METRIC_EXPLICIT",
    "POINT_IN_TIME_PROTECTION_EXPLICIT",
    "CANDIDATE_VALUES_NOT_SELECTED",
    "FROZEN_CORPORATE_ACTION_IDENTITY_CONFIRMED",
    "NO_REAL_RESEARCH_EXECUTION",
    "FUTURE_2027_UNTOUCHED",
]

REQUIRED_READINESS_CONDITIONS: set[ReadinessConditionName] = {
    "EXACT_H5_IDENTITY_VERIFIED",
    "ORIGINAL_LEDGER_TEXT_PRESERVED",
    "EXIT_ONLY_CONTINUITY_GRACE_EXPLICIT",
    "SINGLE_VARIABLE_EXPLICIT",
    "BASELINE_ZERO_EXPLICIT",
    "ENTRY_UNCHANGED",
    "EXIT_RULE_EXPLICIT",
    "RESET_SEMANTICS_EXPLICIT",
    "TARGET_MAPPING_UNCHANGED",
    "H1_INDEPENDENCE_EXPLICIT",
    "H2_INDEPENDENCE_EXPLICIT",
    "H3_INDEPENDENCE_EXPLICIT",
    "H4_INDEPENDENCE_EXPLICIT",
    "CORPORATE_ACTIONS_ABSENT_FROM_RUNTIME",
    "ENTITLEMENT_ACCOUNTING_POST_STRATEGY_ONLY",
    "PRIMARY_ENTITLEMENT_METRIC_EXPLICIT",
    "POINT_IN_TIME_PROTECTION_EXPLICIT",
    "CANDIDATE_VALUES_NOT_SELECTED",
    "FROZEN_CORPORATE_ACTION_IDENTITY_CONFIRMED",
    "NO_REAL_RESEARCH_EXECUTION",
    "FUTURE_2027_UNTOUCHED",
}


class ExitContinuityGraceValue(DomainModel):
    """Semantic validation only; M1-41 selects no positive candidate."""

    role: Literal["BASELINE", "FUTURE_POSITIVE_CANDIDATE"]
    bars: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_role(self) -> Self:
        if self.role == "BASELINE" and self.bars != 0:
            raise ValueError("Economic Carry baseline grace must equal zero bars.")
        if self.role == "FUTURE_POSITIVE_CANDIDATE" and self.bars <= 0:
            raise ValueError("A future Economic Carry candidate must be positive.")
        return self


class CorporateActionSourceIdentity(DomainModel):
    symbol: Literal["SPY", "QQQ", "IWM"]
    exchange: Literal["ARCX", "XNAS"]
    source: Literal["tiingo:eod:v1"]
    content_hash: Sha256Hex
    accounting_expressible: Literal[True]


class ResolvedEconomicCarrySemanticField(DomainModel):
    field_name: SemanticFieldName
    resolved_value: str = Field(min_length=1)


class M141SideEffects(DomainModel):
    provider_calls: Literal[0] = 0
    strategy_runs: Literal[0] = 0
    benchmark_runs: Literal[0] = 0
    backtest_delta: Literal[0] = 0
    replay_runs: Literal[0] = 0
    metrics_delta: Literal[0] = 0
    snapshot_delta: Literal[0] = 0
    strategy_version_delta: Literal[0] = 0
    approval_delta: Literal[0] = 0
    production_side_effects: Literal[0] = 0


class EconomicCarrySemanticSpecification(DomainModel):
    specification_version: Literal[1] = ECONOMIC_CARRY_SEMANTIC_SPECIFICATION_VERSION
    specification_id: UUID
    hypothesis_name: Literal["Economic Carry"]
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    ledger_status: Literal["PROPOSED"]
    original_priority: Literal[5]
    original_ledger_statement: str = Field(min_length=1)
    original_falsifiable_prediction: str = Field(min_length=1)
    semantic_supplement_provenance: Literal[
        "M1-41_ARCHITECTURE_APPROVED_SEMANTIC_SUPPLEMENT"
    ]
    previous_readiness_hash: Sha256Hex
    previous_readiness_state: Literal["NOT_READY"]
    h4_closure_hash: Sha256Hex
    h4_synthesis_hash: Sha256Hex
    mechanism_type: Literal["EXIT_ONLY_CONTINUITY_GRACE"]
    changed_dimension: Literal["exit_continuity_grace_bars"]
    variable_type: Literal["NON_NEGATIVE_INTEGER"]
    baseline_value_bars: Literal[0]
    baseline_identity: Literal["simple_trend_filter_target_percent@1.0.0"]
    sma_period: Literal[5]
    raw_regime_definition: str = Field(min_length=1)
    controlled_layer: Literal["STATEFUL_EXIT_TRANSITION_LAYER"]
    initial_strategy_state: Literal["OFF"]
    initial_consecutive_raw_off_count: Literal[0]
    entry_semantics: Literal["UNCHANGED_BASELINE_IMMEDIATE_ENTRY"]
    exit_semantics: Literal[
        "EXIT_AFTER_CONSECUTIVE_RAW_OFF_COUNT_EXCEEDS_GRACE"
    ]
    raw_on_semantics: Literal["RESET_COUNT_TO_ZERO_AND_KEEP_ON"]
    raw_off_semantics: Literal["INCREMENT_COUNT_BY_ONE"]
    exit_condition: Literal[
        "consecutive_raw_off_count > exit_continuity_grace_bars"
    ]
    non_exit_semantics: Literal["KEEP_ON_WHILE_COUNT_DOES_NOT_EXCEED_GRACE"]
    exit_reset_semantics: Literal["SET_OFF_AND_RESET_COUNT_TO_ZERO"]
    baseline_equivalence: str = Field(min_length=1)
    target_mapping: Literal["UNCHANGED_ON_1_OFF_0"]
    on_target_percent: Literal[1]
    off_target_percent: Literal[0]
    allowed_strategy_states: tuple[Literal["ON", "OFF"], Literal["ON", "OFF"]]
    allowed_additional_state: tuple[Literal["consecutive_raw_off_count"]]
    explicit_time_dependence: Literal[
        "EXIT_SIDE_CONSECUTIVE_RAW_OFF_COUNT_DEPENDENCE"
    ]
    holding_age_dependency: Literal["NONE"]
    entry_confirmation: Literal["DISABLED"]
    signal_persistence_runtime: Literal["DISABLED"]
    minimum_holding_period: Literal["DISABLED"]
    hysteresis_band: Literal["DISABLED"]
    partial_exposure_floor: Literal["DISABLED"]
    independent_from_signal_persistence: Literal[True]
    independent_from_holding_constraint: Literal[True]
    independent_from_exposure_control: Literal[True]
    independent_from_turnover_control: Literal[True]
    combination_authorized: Literal[False]
    runtime_allowed_inputs: tuple[str, ...] = Field(min_length=5, max_length=5)
    forbidden_corporate_action_inputs: tuple[str, ...] = Field(
        min_length=8, max_length=8
    )
    point_in_time_rule: Literal[
        "DECISION_USES_ONLY_INFORMATION_VISIBLE_AT_CURRENT_BAR"
    ]
    lookahead_protection: Literal[
        "RUNTIME_BLIND_TO_ALL_DIVIDEND_CORPORATE_ACTION_FACTS"
    ]
    ex_date_targeting: Literal["PROHIBITED"]
    dividend_aware_entry: Literal["PROHIBITED"]
    dividend_aware_exit: Literal["PROHIBITED"]
    dividend_aware_candidate_selection: Literal["PROHIBITED"]
    accounting_dependency: Literal["POST_STRATEGY_ACCOUNTING_ONLY"]
    accounting_version: Literal[1]
    accounting_sequence: tuple[str, ...] = Field(min_length=6, max_length=6)
    entitlement_continuity_definition: str = Field(min_length=1)
    primary_mechanism_metric: Literal["dividend_entitlement_event_count"]
    primary_mechanism_criterion: str = Field(min_length=1)
    equality_outcome: Literal["NO_INCREASE_IN_ENTITLEMENT_CONTINUITY"]
    additional_entitlement_metrics: tuple[str, ...] = Field(
        min_length=3, max_length=3
    )
    dividend_income_role: Literal["DESCRIPTIVE_ONLY"]
    continuity_diagnostics: tuple[str, ...] = Field(min_length=7, max_length=7)
    economic_metrics: tuple[str, ...] = Field(min_length=9, max_length=9)
    economic_metrics_can_override_mechanism: Literal[False]
    future_candidate_constraints: tuple[str, ...] = Field(
        min_length=7, max_length=7
    )
    candidate_values_selected: Literal[False]
    candidate_values_frozen: Literal[False]
    candidate_values: tuple[int, ...] = Field(max_length=0)
    development_dataset: Hypothesis5DatasetStatus
    validation_dataset: Hypothesis5DatasetStatus
    corporate_action_qualification_hash: Sha256Hex
    corporate_action_binding_hash: Sha256Hex
    corporate_action_sources: tuple[
        CorporateActionSourceIdentity,
        CorporateActionSourceIdentity,
        CorporateActionSourceIdentity,
    ]
    contamination_map: tuple[Hypothesis5ContaminationStatus, ...] = Field(
        min_length=5, max_length=5
    )
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    provider_calls: Literal[0]
    formal_runtime_created: Literal[False]
    code_provenance: str = Field(min_length=1)
    specification_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_specification(self) -> Self:
        contamination = {item.interval: item.state for item in self.contamination_map}
        expected_contamination = {
            "2010-2017": "OBSERVED_BY_HYPOTHESES_1_2_3_4",
            "2018-2021": "OBSERVED_BY_HYPOTHESES_1_2_4",
            "2025": "EVALUATED / STRICT_HOLDOUT_CONSUMED",
            "2026": "CONTAMINATED / PARTIALLY_EVALUATED",
            "2027": "NOT_FETCHED / NOT_OBSERVED",
        }
        sources = tuple(
            (item.symbol, item.exchange, item.source, item.content_hash)
            for item in self.corporate_action_sources
        )
        expected_sources = (
            (
                "SPY",
                "ARCX",
                "tiingo:eod:v1",
                "28c467c3e704388fe2701b491c8f3dd9b4cbffa18a37d0091c3d8da83213ab09",
            ),
            (
                "QQQ",
                "XNAS",
                "tiingo:eod:v1",
                "0f71a71a7619aa35f749f91a9e74f9154c1b66d74d8c2ec27120b8b56000ae09",
            ),
            (
                "IWM",
                "ARCX",
                "tiingo:eod:v1",
                "2335a4135d43390a0cb9a287faec90d92d2be0fad4790a3b5e8037940f423de6",
            ),
        )
        if (
            self.hypothesis_hash != HYPOTHESIS_5_HASH
            or self.ledger_hash != LEDGER_HASH
            or self.original_ledger_statement != ORIGINAL_HYPOTHESIS_STATEMENT
            or self.original_falsifiable_prediction
            != ORIGINAL_FALSIFIABLE_PREDICTION
            or self.semantic_supplement_provenance
            != SEMANTIC_SUPPLEMENT_PROVENANCE
            or self.previous_readiness_hash != M1_40_READINESS_HASH
            or self.h4_closure_hash != M1_40_H4_CLOSURE_HASH
            or self.h4_synthesis_hash != M1_39_SYNTHESIS_HASH
            or self.raw_regime_definition != RAW_REGIME_DEFINITION
            or self.baseline_equivalence != BASELINE_EQUIVALENCE
            or self.runtime_allowed_inputs != RUNTIME_ALLOWED_INPUTS
            or self.forbidden_corporate_action_inputs
            != FORBIDDEN_CORPORATE_ACTION_INPUTS
            or self.accounting_sequence != ACCOUNTING_SEQUENCE
            or self.primary_mechanism_criterion != PRIMARY_MECHANISM_CRITERION
            or self.additional_entitlement_metrics
            != ADDITIONAL_ENTITLEMENT_METRICS
            or self.continuity_diagnostics != CONTINUITY_DIAGNOSTICS
            or self.economic_metrics != ECONOMIC_METRICS
            or self.future_candidate_constraints != FUTURE_CANDIDATE_CONSTRAINTS
            or self.corporate_action_qualification_hash
            != CORPORATE_ACTION_QUALIFICATION_HASH
            or self.corporate_action_binding_hash != CORPORATE_ACTION_BINDING_HASH
            or sources != expected_sources
            or contamination != expected_contamination
        ):
            raise ValueError("Economic Carry semantic specification differs.")
        expected_hash = compute_specification_hash(self)
        if self.specification_hash != expected_hash:
            raise ValueError("Economic Carry specification hash is inconsistent.")
        if self.specification_id != uuid5(SPECIFICATION_NAMESPACE, expected_hash):
            raise ValueError("Economic Carry specification ID is inconsistent.")
        return self


class EconomicCarryReadinessCondition(DomainModel):
    condition: ReadinessConditionName
    satisfied: bool
    evidence: str = Field(min_length=1)


class EconomicCarryReadinessAmendment(DomainModel):
    amendment_version: Literal[1] = ECONOMIC_CARRY_READINESS_AMENDMENT_VERSION
    amendment_id: UUID
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    previous_readiness_hash: Sha256Hex
    previous_readiness_state: Literal["NOT_READY"]
    historical_readiness_preserved: Literal[True]
    semantic_specification_hash: Sha256Hex
    resolved_semantic_fields: tuple[ResolvedEconomicCarrySemanticField, ...] = Field(
        min_length=10, max_length=10
    )
    unresolved_semantic_fields: tuple[str, ...] = Field(max_length=0)
    independent_from_signal_persistence: Literal[True]
    independent_from_holding_constraint: Literal[True]
    independent_from_exposure_control: Literal[True]
    independent_from_turnover_control: Literal[True]
    combination_authorized: Literal[False]
    candidate_values_selected: Literal[False]
    candidate_values_frozen: Literal[False]
    candidate_values: tuple[int, ...] = Field(max_length=0)
    frozen_corporate_action_identity_confirmed: bool
    corporate_action_qualification_hash: Sha256Hex
    corporate_action_binding_hash: Sha256Hex
    real_research_executed: Literal[False]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    readiness_conditions: tuple[EconomicCarryReadinessCondition, ...] = Field(
        min_length=21, max_length=21
    )
    side_effects: M141SideEffects
    new_readiness_state: ReadinessState
    readiness_rationale: tuple[str, ...] = Field(min_length=1)
    required_next_step: Literal[
        "M1-42_ECONOMIC_CARRY_DEVELOPMENT_PROTOCOL_FREEZE",
        "M1-41_SEMANTIC_RESOLUTION_REMAINS_BLOCKED",
    ]
    code_provenance: str = Field(min_length=1)
    amendment_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_amendment(self) -> Self:
        resolved = tuple(
            (item.field_name, item.resolved_value)
            for item in self.resolved_semantic_fields
        )
        conditions = {item.condition for item in self.readiness_conditions}
        expected_state = _readiness_state(
            resolved=resolved,
            unresolved=self.unresolved_semantic_fields,
            conditions=self.readiness_conditions,
            condition_names=conditions,
            candidate_values_selected=self.candidate_values_selected,
            candidate_values_frozen=self.candidate_values_frozen,
            candidate_values=self.candidate_values,
            corporate_action_identity_confirmed=(
                self.frozen_corporate_action_identity_confirmed
            ),
            corporate_action_qualification_hash=(
                self.corporate_action_qualification_hash
            ),
            corporate_action_binding_hash=self.corporate_action_binding_hash,
            real_research_executed=self.real_research_executed,
            year_2027_metadata_count=self.year_2027_metadata_count,
        )
        expected_next = (
            "M1-42_ECONOMIC_CARRY_DEVELOPMENT_PROTOCOL_FREEZE"
            if expected_state == "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
            else "M1-41_SEMANTIC_RESOLUTION_REMAINS_BLOCKED"
        )
        if (
            self.hypothesis_hash != HYPOTHESIS_5_HASH
            or self.ledger_hash != LEDGER_HASH
            or self.previous_readiness_hash != M1_40_READINESS_HASH
            or resolved != RESOLVED_SEMANTIC_FIELDS
            or conditions != REQUIRED_READINESS_CONDITIONS
            or self.new_readiness_state != expected_state
            or self.required_next_step != expected_next
        ):
            raise ValueError("Economic Carry readiness amendment differs.")
        expected_hash = compute_amendment_hash(self)
        if self.amendment_hash != expected_hash:
            raise ValueError("Economic Carry amendment hash is inconsistent.")
        if self.amendment_id != uuid5(AMENDMENT_NAMESPACE, expected_hash):
            raise ValueError("Economic Carry amendment ID is inconsistent.")
        return self


class M141ResearchGuard:
    @staticmethod
    def reject(action: str, *, year: int | None = None) -> None:
        prohibited = {
            "STRATEGY_RUN",
            "BENCHMARK_RUN",
            "BACKTEST_RUN",
            "REPLAY_RUN",
            "METRICS_RUN",
            "PROVIDER_ACCESS",
            "SNAPSHOT_CREATION",
            "CANDIDATE_SELECTION",
            "PROTOCOL_FREEZE",
            "RUNTIME_CREATION",
            "STRATEGY_VERSION_CREATION",
            "APPROVAL",
            "PAPER",
            "LIVE",
            "PRODUCTION_WRITE",
        }
        if action in prohibited or year == 2027:
            raise ResearchProtocolError(f"M1-41 prohibits {action}.")


def entitlement_continuity_supports_mechanism(
    *, candidate_event_count: int, baseline_event_count: int
) -> bool:
    """Apply the preregistered strict event-count criterion only."""
    if candidate_event_count < 0 or baseline_event_count < 0:
        raise ValueError("Entitlement event counts must be non-negative.")
    return candidate_event_count > baseline_event_count


def specification_document(
    specification: EconomicCarrySemanticSpecification,
) -> dict[str, object]:
    return specification.model_dump(
        mode="json", exclude={"specification_id", "specification_hash"}
    )


def compute_specification_hash(
    specification: EconomicCarrySemanticSpecification,
) -> str:
    return _sha256(specification_document(specification))


def finalize_specification(
    values: dict[str, object],
) -> EconomicCarrySemanticSpecification:
    provisional = EconomicCarrySemanticSpecification.model_construct(
        **cast(Any, values),
        specification_id=UUID(int=0),
        specification_hash="0" * 64,
    )
    specification_hash = compute_specification_hash(provisional)
    return EconomicCarrySemanticSpecification.model_validate(
        {
            **values,
            "specification_id": uuid5(SPECIFICATION_NAMESPACE, specification_hash),
            "specification_hash": specification_hash,
        }
    )


def amendment_document(
    amendment: EconomicCarryReadinessAmendment,
) -> dict[str, object]:
    return amendment.model_dump(mode="json", exclude={"amendment_id", "amendment_hash"})


def compute_amendment_hash(amendment: EconomicCarryReadinessAmendment) -> str:
    return _sha256(amendment_document(amendment))


def finalize_amendment(
    values: dict[str, object],
) -> EconomicCarryReadinessAmendment:
    conditions = cast(
        tuple[EconomicCarryReadinessCondition, ...], values["readiness_conditions"]
    )
    resolved_items = cast(
        tuple[ResolvedEconomicCarrySemanticField, ...],
        values["resolved_semantic_fields"],
    )
    resolved = tuple((item.field_name, item.resolved_value) for item in resolved_items)
    state = _readiness_state(
        resolved=resolved,
        unresolved=cast(tuple[str, ...], values["unresolved_semantic_fields"]),
        conditions=conditions,
        condition_names={item.condition for item in conditions},
        candidate_values_selected=cast(bool, values["candidate_values_selected"]),
        candidate_values_frozen=cast(bool, values["candidate_values_frozen"]),
        candidate_values=cast(tuple[int, ...], values["candidate_values"]),
        corporate_action_identity_confirmed=cast(
            bool, values["frozen_corporate_action_identity_confirmed"]
        ),
        corporate_action_qualification_hash=cast(
            str, values["corporate_action_qualification_hash"]
        ),
        corporate_action_binding_hash=cast(
            str, values["corporate_action_binding_hash"]
        ),
        real_research_executed=cast(bool, values["real_research_executed"]),
        year_2027_metadata_count=cast(int, values["year_2027_metadata_count"]),
    )
    next_step = (
        "M1-42_ECONOMIC_CARRY_DEVELOPMENT_PROTOCOL_FREEZE"
        if state == "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
        else "M1-41_SEMANTIC_RESOLUTION_REMAINS_BLOCKED"
    )
    complete = {
        **values,
        "new_readiness_state": state,
        "required_next_step": next_step,
    }
    provisional = EconomicCarryReadinessAmendment.model_construct(
        **cast(Any, complete),
        amendment_id=UUID(int=0),
        amendment_hash="0" * 64,
    )
    amendment_hash = compute_amendment_hash(provisional)
    return EconomicCarryReadinessAmendment.model_validate(
        {
            **complete,
            "amendment_id": uuid5(AMENDMENT_NAMESPACE, amendment_hash),
            "amendment_hash": amendment_hash,
        }
    )


def _readiness_state(
    *,
    resolved: tuple[tuple[str, str], ...],
    unresolved: tuple[str, ...],
    conditions: tuple[EconomicCarryReadinessCondition, ...],
    condition_names: set[ReadinessConditionName],
    candidate_values_selected: bool,
    candidate_values_frozen: bool,
    candidate_values: tuple[int, ...],
    corporate_action_identity_confirmed: bool,
    corporate_action_qualification_hash: str,
    corporate_action_binding_hash: str,
    real_research_executed: bool,
    year_2027_metadata_count: int,
) -> ReadinessState:
    return (
        "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
        if resolved == RESOLVED_SEMANTIC_FIELDS
        and not unresolved
        and condition_names == REQUIRED_READINESS_CONDITIONS
        and all(item.satisfied for item in conditions)
        and not candidate_values_selected
        and not candidate_values_frozen
        and not candidate_values
        and corporate_action_identity_confirmed
        and corporate_action_qualification_hash
        == CORPORATE_ACTION_QUALIFICATION_HASH
        and corporate_action_binding_hash == CORPORATE_ACTION_BINDING_HASH
        and not real_research_executed
        and year_2027_metadata_count == 0
        else "NOT_READY"
    )


def _sha256(document: object) -> str:
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()
