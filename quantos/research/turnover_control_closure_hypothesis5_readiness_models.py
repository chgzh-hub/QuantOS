"""Immutable M1-40 H4 closure and H5 readiness contracts."""

from __future__ import annotations

import hashlib
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.turnover_control_evidence_synthesis_models import (
    EconomicState,
    FutureHoldoutDecision,
    MechanismEvidence,
    MechanismState,
)

CLOSURE_VERSION: Literal[1] = 1
READINESS_VERSION: Literal[1] = 1
CLOSURE_NAMESPACE = UUID("3180fbca-a13f-5d96-8689-b3d37c826405")
READINESS_NAMESPACE = UUID("df99b3b3-1ad3-562c-aadf-deb268dcc1f6")

LEDGER_HASH = "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
HYPOTHESIS_4_HASH = "a63b046fbf587a0a9f2aa6fbd9214397a2e869b863306bc80017a7a4c06c92e8"
HYPOTHESIS_5_HASH = "5d0c3dfb7037f001ee7279428bb102716467b168f8cf087a4bfbc93d01791749"
DEVELOPMENT_PROTOCOL_HASH = (
    "b7813f6549d535e7e3f13dde778fda9694999ceb29286eee0d789c1815b8dd9b"
)
DEVELOPMENT_EVALUATION_HASH = (
    "bb268dd473fe35816dbe6dc50f65e18505ffc75053004f9bc07545b417844166"
)
VALIDATION_PROTOCOL_HASH = (
    "0b96383df8ee4e613d059ef3daa7a6f1c6757d27b3b19c48cf923f14a58e01c4"
)
VALIDATION_SEAL_HASH = (
    "6727545dcedc57e8a1f5962547e219f692707b4d194a3fdade800fecf3232bb8"
)
VALIDATION_EVALUATION_HASH = (
    "db52fb23a54f3231bf900b55e86d489b9e5e87b04d0fdc5a11c4a07f5b9baeeb"
)
SYNTHESIS_HASH = "85c5b4ef36c46483f99fed83b30a909dec51d586f5744300aa92c39bac9988ad"
DEVELOPMENT_SNAPSHOT_HASH = (
    "9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60"
)
VALIDATION_SNAPSHOT_HASH = (
    "1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6"
)
HYPOTHESIS_5_STATEMENT = (
    "Holding continuity may increase incidental dividend entitlement, but "
    "economic carry should remain an accounting outcome rather than a "
    "return-optimization target."
)
HYPOTHESIS_5_MECHANISM = "Economic Carry"
HYPOTHESIS_5_PREDICTION = (
    "On predeclared independent data, a continuity-only variant increases "
    "entitlement continuity without any post hoc ex-date targeting; no increase "
    "in continuity falsifies the mechanism claim."
)
BASELINE_IDENTITY = "simple_trend_filter_target_percent@1.0.0"
UNRESOLVED_CHANGED_DIMENSION = "UNRESOLVED_HYPOTHESIS5_CHANGED_DIMENSION"
UNRESOLVED_CONTROLLED_LAYER = "UNRESOLVED_HYPOTHESIS5_CONTROLLED_LAYER"

H4_CLOSURE_STATE = "MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED"
H4_CANDIDATE_25_STATE = "FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION"
H4_CANDIDATE_50_STATE = "DEVELOPMENT_SUPPORTED_NOT_SELECTED_VALIDATION_NOT_AUTHORIZED"
H4_PROHIBITED_ACTIONS = (
    "rescue Candidate 50 within Hypothesis 4",
    "add Candidate 75, Candidate 100, or another hysteresis band within H4",
    "modify Candidate 25 hysteresis band within H4",
    "change H4 selection or Validation criteria post hoc",
    "rerun H4 Development or Validation",
)

H5_DATA_REQUIREMENTS = (
    "predeclared 2010-2017 development and 2018-2021 validation ranges",
    "SPY, QQQ, and IWM declared together before performance observation",
    "multiple market regimes without selecting dates by observed regime",
    "2025 and 2027 excluded from development and validation",
    "authoritative frozen corporate-action facts",
)

QuestionName = Literal[
    "CHANGED_DIMENSION",
    "CONTROLLED_LAYER",
    "CARRY_ECONOMIC_SOURCE",
    "CORPORATE_ACTION_DEPENDENCY",
    "TARGET_EXPOSURE_SEMANTICS",
    "ENTRY_SEMANTICS",
    "EXIT_SEMANTICS",
    "HOLDING_PERIOD_SEMANTICS",
    "RETURN_PRICE_CASHFLOW_COST_DEPENDENCE",
    "PORTFOLIO_STATE_DEPENDENCE",
    "FUTURE_INFORMATION_DEPENDENCE",
    "LOOKAHEAD_PREVENTION",
    "INDEPENDENCE_FROM_H1_H4",
    "EXISTING_DATA_ACCOUNTING_SUPPORT",
    "REMAINING_LEDGER_AMBIGUITY",
]
ReadinessState = Literal["READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE", "NOT_READY"]


class M140SideEffects(DomainModel):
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


class TurnoverControlResearchClosure(DomainModel):
    closure_version: Literal[1] = CLOSURE_VERSION
    closure_id: UUID
    hypothesis_name: Literal["Turnover Control"]
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    development_protocol_hash: Sha256Hex
    development_evaluation_hash: Sha256Hex
    validation_protocol_hash: Sha256Hex
    validation_seal_hash: Sha256Hex
    validation_evaluation_hash: Sha256Hex
    synthesis_hash: Sha256Hex
    frozen_candidate_bps: Literal[25]
    candidate_25_state: Literal["FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION"]
    candidate_50_state: Literal[
        "DEVELOPMENT_SUPPORTED_NOT_SELECTED_VALIDATION_NOT_AUTHORIZED"
    ]
    development_evidence: tuple[MechanismEvidence, MechanismEvidence, MechanismEvidence]
    validation_evidence: tuple[MechanismEvidence, MechanismEvidence, MechanismEvidence]
    development_supported_count: Literal[3]
    validation_supported_count: Literal[3]
    validation_classification: Literal["HYPOTHESIS_SPECIFIC_VALIDATION"]
    mechanism_state: MechanismState
    economic_state: EconomicState
    benchmark_context: Literal[
        "FULLY_INVESTED_BENCHMARK_RETURN_HIGHER_ON_ALL_SIX_COMPARISONS"
    ]
    future_holdout_decision: FutureHoldoutDecision
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    prohibited_future_actions: tuple[str, ...] = Field(min_length=1)
    closure_state: Literal["MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED"]
    side_effects: M140SideEffects
    code_provenance: str = Field(min_length=1)
    closure_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_closure(self) -> Self:
        if (
            self.hypothesis_hash != HYPOTHESIS_4_HASH
            or self.ledger_hash != LEDGER_HASH
            or self.development_protocol_hash != DEVELOPMENT_PROTOCOL_HASH
            or self.development_evaluation_hash != DEVELOPMENT_EVALUATION_HASH
            or self.validation_protocol_hash != VALIDATION_PROTOCOL_HASH
            or self.validation_seal_hash != VALIDATION_SEAL_HASH
            or self.validation_evaluation_hash != VALIDATION_EVALUATION_HASH
            or self.synthesis_hash != SYNTHESIS_HASH
            or self.candidate_25_state != H4_CANDIDATE_25_STATE
            or self.candidate_50_state != H4_CANDIDATE_50_STATE
            or self.prohibited_future_actions != H4_PROHIBITED_ACTIONS
        ):
            raise ValueError("Turnover Control closure authority or freeze differs.")
        if any(
            item.period != "DEVELOPMENT" or not item.supported
            for item in self.development_evidence
        ) or any(
            item.period != "VALIDATION" or not item.supported
            for item in self.validation_evidence
        ):
            raise ValueError("Turnover Control closure evidence differs.")
        expected_hash = compute_closure_hash(self)
        if self.closure_hash != expected_hash:
            raise ValueError("Turnover Control closure hash is inconsistent.")
        if self.closure_id != uuid5(CLOSURE_NAMESPACE, expected_hash):
            raise ValueError("Turnover Control closure ID is inconsistent.")
        return self


class Hypothesis5DatasetStatus(DomainModel):
    role: Literal["DEVELOPMENT", "VALIDATION"]
    dataset_snapshot_hash: Sha256Hex
    evaluation_range: str = Field(min_length=1)
    state: Literal[
        "MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET",
        "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
    ]
    observed_by_hypotheses: tuple[str, ...]
    hypothesis_5_executed: Literal[False]
    globally_unseen: Literal[False]
    reuse_requires_prior_protocol_freeze: Literal[True]

    @model_validator(mode="after")
    def validate_dataset(self) -> Self:
        expected = (
            (
                DEVELOPMENT_SNAPSHOT_HASH,
                "[2010-01-01, 2018-01-01)",
                "MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET",
                ("HYPOTHESIS_1", "HYPOTHESIS_2", "HYPOTHESIS_3", "HYPOTHESIS_4"),
            )
            if self.role == "DEVELOPMENT"
            else (
                VALIDATION_SNAPSHOT_HASH,
                "[2018-01-01, 2022-01-01)",
                "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
                ("HYPOTHESIS_1", "HYPOTHESIS_2", "HYPOTHESIS_4"),
            )
        )
        if (
            self.dataset_snapshot_hash,
            self.evaluation_range,
            self.state,
            self.observed_by_hypotheses,
        ) != expected:
            raise ValueError("Hypothesis 5 dataset identity differs.")
        return self


class Hypothesis5ContaminationStatus(DomainModel):
    interval: str = Field(min_length=1)
    state: str = Field(min_length=1)
    observed_by: tuple[str, ...]
    hypothesis_5_executed: Literal[False]
    implication: str = Field(min_length=1)


class Hypothesis5SemanticQuestion(DomainModel):
    question: QuestionName
    resolved: bool
    evidence: str = Field(min_length=1)


class EconomicCarryResearchReadiness(DomainModel):
    readiness_version: Literal[1] = READINESS_VERSION
    readiness_id: UUID
    hypothesis_4_closure_hash: Sha256Hex
    hypothesis_name: Literal["Economic Carry"]
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    ledger_status: Literal["PROPOSED"]
    original_priority: Literal[5]
    original_statement: str = Field(min_length=1)
    original_mechanism_description: str = Field(min_length=1)
    original_falsifiable_prediction: str = Field(min_length=1)
    baseline_identity: Literal["simple_trend_filter_target_percent@1.0.0"]
    baseline_source: Literal["M1_16_LEDGER_EXPERIMENT_FIXED_VARIABLES"]
    independent_from_signal_persistence: Literal[True]
    independent_from_holding_constraint: Literal[True]
    independent_from_exposure_control: Literal[True]
    independent_from_turnover_control: Literal[True]
    combination_authorized: Literal[False]
    single_changed_dimension: str = Field(min_length=1)
    controlled_layer: str = Field(min_length=1)
    economic_carry_source: Literal[
        "INCIDENTAL_DIVIDEND_ENTITLEMENT_FROM_HOLDING_CONTINUITY"
    ]
    corporate_action_dependency: Literal[
        "AUTHORITATIVE_FROZEN_CORPORATE_ACTION_FACTS_REQUIRED"
    ]
    semantic_questions: tuple[Hypothesis5SemanticQuestion, ...] = Field(
        min_length=15, max_length=15
    )
    unresolved_semantic_fields: tuple[str, ...]
    data_requirements: tuple[str, ...] = Field(min_length=1)
    candidate_values_selected: Literal[False]
    candidate_values: tuple[str, ...] = Field(max_length=0)
    development_dataset: Hypothesis5DatasetStatus
    validation_dataset: Hypothesis5DatasetStatus
    contamination_map: tuple[Hypothesis5ContaminationStatus, ...] = Field(
        min_length=5, max_length=5
    )
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    readiness_state: ReadinessState
    readiness_rationale: tuple[str, ...] = Field(min_length=1)
    required_next_action: Literal[
        "HYPOTHESIS_5_SEMANTIC_RESOLUTION_AND_READINESS_AMENDMENT",
        "HYPOTHESIS_5_DEVELOPMENT_PROTOCOL_FREEZE",
    ]
    side_effects: M140SideEffects
    code_provenance: str = Field(min_length=1)
    readiness_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_readiness(self) -> Self:
        expected_questions: set[QuestionName] = {
            "CHANGED_DIMENSION",
            "CONTROLLED_LAYER",
            "CARRY_ECONOMIC_SOURCE",
            "CORPORATE_ACTION_DEPENDENCY",
            "TARGET_EXPOSURE_SEMANTICS",
            "ENTRY_SEMANTICS",
            "EXIT_SEMANTICS",
            "HOLDING_PERIOD_SEMANTICS",
            "RETURN_PRICE_CASHFLOW_COST_DEPENDENCE",
            "PORTFOLIO_STATE_DEPENDENCE",
            "FUTURE_INFORMATION_DEPENDENCE",
            "LOOKAHEAD_PREVENTION",
            "INDEPENDENCE_FROM_H1_H4",
            "EXISTING_DATA_ACCOUNTING_SUPPORT",
            "REMAINING_LEDGER_AMBIGUITY",
        }
        if {item.question for item in self.semantic_questions} != expected_questions:
            raise ValueError("Hypothesis 5 semantic questions are incomplete.")
        unresolved = tuple(
            item.question for item in self.semantic_questions if not item.resolved
        )
        expected_state: ReadinessState = (
            "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
            if not unresolved
            and self.single_changed_dimension != UNRESOLVED_CHANGED_DIMENSION
            and self.controlled_layer != UNRESOLVED_CONTROLLED_LAYER
            else "NOT_READY"
        )
        expected_action = (
            "HYPOTHESIS_5_DEVELOPMENT_PROTOCOL_FREEZE"
            if expected_state == "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
            else "HYPOTHESIS_5_SEMANTIC_RESOLUTION_AND_READINESS_AMENDMENT"
        )
        contamination = {item.interval: item.state for item in self.contamination_map}
        expected_contamination = {
            "2010-2017": "OBSERVED_BY_HYPOTHESES_1_2_3_4",
            "2018-2021": "OBSERVED_BY_HYPOTHESES_1_2_4",
            "2025": "EVALUATED / STRICT_HOLDOUT_CONSUMED",
            "2026": "CONTAMINATED / PARTIALLY_EVALUATED",
            "2027": "NOT_FETCHED / NOT_OBSERVED",
        }
        if (
            self.hypothesis_hash != HYPOTHESIS_5_HASH
            or self.ledger_hash != LEDGER_HASH
            or self.original_statement != HYPOTHESIS_5_STATEMENT
            or self.original_mechanism_description != HYPOTHESIS_5_MECHANISM
            or self.original_falsifiable_prediction != HYPOTHESIS_5_PREDICTION
            or self.baseline_identity != BASELINE_IDENTITY
            or self.unresolved_semantic_fields != unresolved
            or self.data_requirements != H5_DATA_REQUIREMENTS
            or contamination != expected_contamination
            or self.readiness_state != expected_state
            or self.required_next_action != expected_action
        ):
            raise ValueError("Hypothesis 5 readiness identity or decision differs.")
        expected_hash = compute_readiness_hash(self)
        if self.readiness_hash != expected_hash:
            raise ValueError("Hypothesis 5 readiness hash is inconsistent.")
        if self.readiness_id != uuid5(READINESS_NAMESPACE, expected_hash):
            raise ValueError("Hypothesis 5 readiness ID is inconsistent.")
        return self


class M140ResearchGuard:
    @staticmethod
    def reject(action: str, *, year: int | None = None) -> None:
        prohibited = {
            "PROVIDER_ACCESS",
            "STRATEGY_RUN",
            "BENCHMARK_RUN",
            "BACKTEST_RUN",
            "REPLAY_RUN",
            "METRICS_RUN",
            "SNAPSHOT_CREATION",
            "STRATEGY_VERSION_CREATION",
            "CANDIDATE_SELECTION",
            "H4_RERUN",
            "H4_CANDIDATE_RESCUE",
            "APPROVAL",
            "PAPER",
            "LIVE",
            "PRODUCTION_WRITE",
        }
        if action in prohibited or year == 2027:
            raise ValueError("M1-40 permits governance closure and readiness only.")


def closure_document(value: TurnoverControlResearchClosure) -> dict[str, object]:
    return value.model_dump(mode="json", exclude={"closure_id", "closure_hash"})


def compute_closure_hash(value: TurnoverControlResearchClosure) -> str:
    return hashlib.sha256(canonical_json_bytes(closure_document(value))).hexdigest()


def finalize_closure(values: dict[str, object]) -> TurnoverControlResearchClosure:
    provisional = TurnoverControlResearchClosure.model_construct(
        **cast(Any, values), closure_id=UUID(int=0), closure_hash="0" * 64
    )
    closure_hash = compute_closure_hash(provisional)
    return TurnoverControlResearchClosure.model_validate(
        {
            **values,
            "closure_id": uuid5(CLOSURE_NAMESPACE, closure_hash),
            "closure_hash": closure_hash,
        }
    )


def readiness_document(value: EconomicCarryResearchReadiness) -> dict[str, object]:
    return value.model_dump(mode="json", exclude={"readiness_id", "readiness_hash"})


def compute_readiness_hash(value: EconomicCarryResearchReadiness) -> str:
    return hashlib.sha256(canonical_json_bytes(readiness_document(value))).hexdigest()


def finalize_readiness(values: dict[str, object]) -> EconomicCarryResearchReadiness:
    questions = cast(
        tuple[Hypothesis5SemanticQuestion, ...], values["semantic_questions"]
    )
    unresolved = tuple(item.question for item in questions if not item.resolved)
    state: ReadinessState = (
        "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
        if not unresolved
        and values["single_changed_dimension"] != UNRESOLVED_CHANGED_DIMENSION
        and values["controlled_layer"] != UNRESOLVED_CONTROLLED_LAYER
        else "NOT_READY"
    )
    payload = {
        **values,
        "unresolved_semantic_fields": unresolved,
        "readiness_state": state,
        "required_next_action": (
            "HYPOTHESIS_5_DEVELOPMENT_PROTOCOL_FREEZE"
            if state == "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
            else "HYPOTHESIS_5_SEMANTIC_RESOLUTION_AND_READINESS_AMENDMENT"
        ),
    }
    provisional = EconomicCarryResearchReadiness.model_construct(
        **cast(Any, payload), readiness_id=UUID(int=0), readiness_hash="0" * 64
    )
    readiness_hash = compute_readiness_hash(provisional)
    return EconomicCarryResearchReadiness.model_validate(
        {
            **payload,
            "readiness_id": uuid5(READINESS_NAMESPACE, readiness_hash),
            "readiness_hash": readiness_hash,
        }
    )
