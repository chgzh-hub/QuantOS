"""Immutable M1-33 Hypothesis 3 closure and Hypothesis 4 readiness facts."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.exceptions import ResearchProtocolError

CLOSURE_VERSION: Literal[1] = 1
READINESS_VERSION: Literal[1] = 1
CLOSURE_NAMESPACE = UUID("94cb9f78-a0b7-5b75-9a41-0ae40cb05569")
READINESS_NAMESPACE = UUID("13174710-bb31-5d20-af63-3833d932a226")

LEDGER_HASH = "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
HYPOTHESIS_3_HASH = "1a9a9fdee69fad4b484184c3c1568588c425128b9a663b355d85d422d7c99085"
HYPOTHESIS_4_HASH = "a63b046fbf587a0a9f2aa6fbd9214397a2e869b863306bc80017a7a4c06c92e8"
SEMANTIC_SPECIFICATION_HASH = (
    "8dd885e4b9042b10fe75a0ffc4d1e8ab0ba45f32b061414222a43f02f5ace62a"
)
READINESS_AMENDMENT_HASH = (
    "6a765eaad5fb32105985d4e8eb9443f33e6b831ef37d9e2b39505ba455232a3e"
)
DEVELOPMENT_PROTOCOL_HASH = (
    "9de9e7a593abf671cdfeca68b2db35290273c16d194464a482e1aa05b11336df"
)
DEVELOPMENT_EVALUATION_HASH = (
    "89fb167ac7afe3ecde5fdf486c4265a1a4c048a72306d478b6cf57bfa505820d"
)
PROVENANCE_AMENDMENT_HASH = (
    "52db9c01a8a28decc4800cade3c42470fa5404fe07ebabac9cf3270fb4595632"
)
DEVELOPMENT_SNAPSHOT_HASH = (
    "9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60"
)
VALIDATION_SNAPSHOT_HASH = (
    "1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6"
)
HYPOTHESIS_4_STATEMENT = (
    "A structural turnover-control mechanism may reduce the economic drag of "
    "repeated transitions under unchanged cost assumptions."
)
HYPOTHESIS_4_MECHANISM = "Turnover Control"
HYPOTHESIS_4_PREDICTION = (
    "Under identical commission and slippage assumptions on predeclared "
    "independent data, a turnover-control-only variant lowers both turnover "
    "and execution cost; failure on either falsifies the claim."
)
BASELINE_IDENTITY = "simple_trend_filter_target_percent@1.0.0"
UNRESOLVED_CHANGED_DIMENSION = "UNRESOLVED_HYPOTHESIS4_CHANGED_DIMENSION"
CANDIDATE_SET = (Decimal("0"), Decimal("0.25"), Decimal("0.50"))

DEVELOPMENT_OBSERVATION_STATE = "OBSERVED_FOR_EXPOSURE_CONTROL_DEVELOPMENT"
CLOSURE_STATE = "DEVELOPMENT_TRADEOFF_NOT_SUPPORTED_NO_VALIDATION_CANDIDATE"
VALIDATION_AUTHORIZATION = "NOT_AUTHORIZED_NO_DEVELOPMENT_CANDIDATE"
ALLOWED_NEXT_ACTION = "ASSESS_HYPOTHESIS_4_LEDGER_SEMANTICS_WITHOUT_EXECUTION"
DEVELOPMENT_CONTAMINATION = "DEVELOPMENT_OBSERVED_BY_HYPOTHESES_1_2_3"

PROHIBITED_EXPOSURE_ACTIONS = (
    "run Exposure Control Validation",
    "rerun Exposure Control Development",
    "tune Candidate 0.25 or Candidate 0.50",
    "add Candidate 0.75, Candidate 1.00, or another exposure floor",
    "relax the volatility and max-drawdown risk criterion",
    "change the two-of-three instrument threshold",
    "change the fully invested Benchmark boundary",
)
CANDIDATE_DESIGN_CONSTRAINTS = (
    "define exactly one turnover-control variable before protocol freeze",
    "declare whether the variable controls signal, target, order, or execution",
    "resolve entry, exit, target, time, cost, and portfolio-state semantics",
    "do not infer cooldown, no-trade band, threshold, frequency, or hysteresis",
    "do not select candidate values during readiness assessment",
    "do not use observed M1-32 turnover, cost, or return to design the mechanism",
    "keep Signal Persistence, Holding Constraint, and Exposure Control disabled",
)

QuestionName = Literal[
    "UNIQUE_CONTROL_VARIABLE",
    "CONTROLLED_OBJECT",
    "ENTRY_SEMANTICS",
    "EXIT_SEMANTICS",
    "TARGET_EXPOSURE_SEMANTICS",
    "TIME_DEPENDENCE",
    "COST_DEPENDENCE",
    "PORTFOLIO_STATE_DEPENDENCE",
    "SIGNAL_EXECUTION_LAYER_BOUNDARY",
    "INDEPENDENCE_FROM_PRIOR_HYPOTHESES",
]
ReadinessState = Literal["READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE", "NOT_READY"]


class ExposureCandidateClosureStatus(DomainModel):
    candidate: Decimal
    supported_instrument_count: int = Field(ge=0, le=3)
    multi_instrument_state: Literal["MULTI_INSTRUMENT_TRADEOFF_CRITERION_FAIL"]
    freeze_state: Literal["FROZEN_AFTER_DEVELOPMENT_NOT_SELECTED"]

    @model_validator(mode="after")
    def validate_candidate(self) -> Self:
        expected = {Decimal("0.25"): 0, Decimal("0.50"): 1}
        if expected.get(self.candidate) != self.supported_instrument_count:
            raise ValueError("Exposure candidate closure result differs.")
        return self


class OpportunityCostSummary(DomainModel):
    candidate: Decimal
    supported_instrument_count: Literal[3]
    state: Literal["OPPORTUNITY_COST_DIRECTION_SUPPORTED_ALL_INSTRUMENTS"]

    @model_validator(mode="after")
    def validate_candidate(self) -> Self:
        if self.candidate not in {Decimal("0.25"), Decimal("0.50")}:
            raise ValueError("Opportunity-cost summary candidate differs.")
        return self


class RiskPreservationSummary(DomainModel):
    candidate: Decimal
    spy_preserved: bool
    qqq_preserved: bool
    iwm_preserved: bool

    @model_validator(mode="after")
    def validate_evidence(self) -> Self:
        expected = {
            Decimal("0.25"): (False, False, False),
            Decimal("0.50"): (False, False, True),
        }
        if expected.get(self.candidate) != (
            self.spy_preserved,
            self.qqq_preserved,
            self.iwm_preserved,
        ):
            raise ValueError("Risk-preservation summary differs.")
        return self


class ExposureControlResearchClosure(DomainModel):
    closure_version: Literal[1] = CLOSURE_VERSION
    closure_id: UUID
    hypothesis_name: Literal["Exposure Control"]
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    semantic_specification_hash: Sha256Hex
    readiness_amendment_hash: Sha256Hex
    development_protocol_hash: Sha256Hex
    development_evaluation_hash: Sha256Hex
    provenance_amendment_hash: Sha256Hex
    development_observation_state: Literal["OBSERVED_FOR_EXPOSURE_CONTROL_DEVELOPMENT"]
    logical_observations: Literal[1]
    candidate_set: tuple[Decimal, Decimal, Decimal]
    candidates: tuple[ExposureCandidateClosureStatus, ExposureCandidateClosureStatus]
    selected_candidate: Literal["NONE"]
    implementation_anomaly_state: Literal["NO_IMPLEMENTATION_ANOMALY"]
    opportunity_cost_evidence: tuple[OpportunityCostSummary, OpportunityCostSummary]
    risk_preservation_evidence: tuple[RiskPreservationSummary, RiskPreservationSummary]
    closure_state: Literal["DEVELOPMENT_TRADEOFF_NOT_SUPPORTED_NO_VALIDATION_CANDIDATE"]
    validation_authorization: Literal["NOT_AUTHORIZED_NO_DEVELOPMENT_CANDIDATE"]
    validation_strategy_runs: Literal[0]
    accounting_fix_timing: Literal["BEFORE_SUCCESSFUL_FORMAL_DEVELOPMENT_EXECUTION"]
    accounting_semantics: Literal["CORPORATE_ACTION_ACCOUNTING_V1_UNCHANGED"]
    original_evaluation_preserved: Literal[True]
    formal_run_repeated_for_provenance: Literal[False]
    prohibited_future_actions: tuple[str, ...] = Field(min_length=1)
    allowed_next_action: Literal[
        "ASSESS_HYPOTHESIS_4_LEDGER_SEMANTICS_WITHOUT_EXECUTION"
    ]
    cross_hypothesis_contamination: Literal["DEVELOPMENT_OBSERVED_BY_HYPOTHESES_1_2_3"]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    provider_calls: Literal[0]
    code_provenance: str = Field(min_length=1)
    closure_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_closure(self) -> Self:
        if (
            self.hypothesis_hash != HYPOTHESIS_3_HASH
            or self.ledger_hash != LEDGER_HASH
            or self.semantic_specification_hash != SEMANTIC_SPECIFICATION_HASH
            or self.readiness_amendment_hash != READINESS_AMENDMENT_HASH
            or self.development_protocol_hash != DEVELOPMENT_PROTOCOL_HASH
            or self.development_evaluation_hash != DEVELOPMENT_EVALUATION_HASH
            or self.provenance_amendment_hash != PROVENANCE_AMENDMENT_HASH
            or self.candidate_set != CANDIDATE_SET
            or self.prohibited_future_actions != PROHIBITED_EXPOSURE_ACTIONS
        ):
            raise ValueError("Exposure Control closure identity or freeze differs.")
        expected_hash = compute_closure_hash(self)
        if self.closure_hash != expected_hash:
            raise ValueError("Exposure Control closure hash is inconsistent.")
        if self.closure_id != uuid5(CLOSURE_NAMESPACE, expected_hash):
            raise ValueError("Exposure Control closure ID is inconsistent.")
        return self


class Hypothesis4DatasetStatus(DomainModel):
    role: Literal["DEVELOPMENT", "VALIDATION"]
    dataset_snapshot_hash: Sha256Hex
    evaluation_range: str = Field(min_length=1)
    state: Literal[
        "MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET",
        "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
    ]
    observed_by_hypotheses: tuple[str, ...]
    hypothesis_4_executed: Literal[False]
    globally_unseen: Literal[False]
    reuse_requires_prior_protocol_freeze: Literal[True]

    @model_validator(mode="after")
    def validate_dataset(self) -> Self:
        expected = (
            (
                DEVELOPMENT_SNAPSHOT_HASH,
                "[2010-01-01, 2018-01-01)",
                "MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET",
                ("HYPOTHESIS_1", "HYPOTHESIS_2", "HYPOTHESIS_3"),
            )
            if self.role == "DEVELOPMENT"
            else (
                VALIDATION_SNAPSHOT_HASH,
                "[2018-01-01, 2022-01-01)",
                "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
                ("HYPOTHESIS_1", "HYPOTHESIS_2"),
            )
        )
        if (
            self.dataset_snapshot_hash,
            self.evaluation_range,
            self.state,
            self.observed_by_hypotheses,
        ) != expected:
            raise ValueError("Hypothesis 4 dataset identity differs.")
        return self


class Hypothesis4ContaminationStatus(DomainModel):
    interval: str = Field(min_length=1)
    state: str = Field(min_length=1)
    observed_by: tuple[str, ...]
    hypothesis_4_executed: Literal[False]
    implication: str = Field(min_length=1)


class Hypothesis4SemanticQuestion(DomainModel):
    question: QuestionName
    resolved: bool
    evidence: str = Field(min_length=1)


class M133SideEffects(DomainModel):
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


class TurnoverControlResearchReadiness(DomainModel):
    readiness_version: Literal[1] = READINESS_VERSION
    readiness_id: UUID
    hypothesis_3_closure_hash: Sha256Hex
    hypothesis_name: Literal["Turnover Control"]
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    ledger_status: Literal["PROPOSED"]
    original_priority: Literal[4]
    original_statement: str = Field(min_length=1)
    original_mechanism_description: str = Field(min_length=1)
    original_falsifiable_prediction: str = Field(min_length=1)
    baseline_identity: Literal["simple_trend_filter_target_percent@1.0.0"]
    baseline_source: Literal["M1_16_LEDGER_EXPERIMENT_FIXED_VARIABLES"]
    independent_from_signal_persistence: Literal[True]
    independent_from_holding_constraint: Literal[True]
    independent_from_exposure_control: Literal[True]
    combination_authorized: Literal[False]
    single_changed_dimension: str = Field(min_length=1)
    semantic_questions: tuple[Hypothesis4SemanticQuestion, ...] = Field(
        min_length=10, max_length=10
    )
    unresolved_semantic_fields: tuple[str, ...]
    candidate_design_constraints: tuple[str, ...] = Field(min_length=1)
    candidate_values_selected: Literal[False]
    candidate_values: tuple[str, ...] = Field(max_length=0)
    development_dataset: Hypothesis4DatasetStatus
    validation_dataset: Hypothesis4DatasetStatus
    contamination_map: tuple[Hypothesis4ContaminationStatus, ...] = Field(
        min_length=5, max_length=5
    )
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    readiness_state: ReadinessState
    readiness_rationale: tuple[str, ...] = Field(min_length=1)
    side_effects: M133SideEffects
    code_provenance: str = Field(min_length=1)
    readiness_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_readiness(self) -> Self:
        questions = {item.question: item for item in self.semantic_questions}
        expected_questions: set[QuestionName] = {
            "UNIQUE_CONTROL_VARIABLE",
            "CONTROLLED_OBJECT",
            "ENTRY_SEMANTICS",
            "EXIT_SEMANTICS",
            "TARGET_EXPOSURE_SEMANTICS",
            "TIME_DEPENDENCE",
            "COST_DEPENDENCE",
            "PORTFOLIO_STATE_DEPENDENCE",
            "SIGNAL_EXECUTION_LAYER_BOUNDARY",
            "INDEPENDENCE_FROM_PRIOR_HYPOTHESES",
        }
        if set(questions) != expected_questions:
            raise ValueError("Hypothesis 4 semantic questions are incomplete.")
        expected_unresolved = tuple(
            item.question for item in self.semantic_questions if not item.resolved
        )
        expected_state: ReadinessState = (
            "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
            if not expected_unresolved
            and self.single_changed_dimension != UNRESOLVED_CHANGED_DIMENSION
            else "NOT_READY"
        )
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
            or self.original_statement != HYPOTHESIS_4_STATEMENT
            or self.original_mechanism_description != HYPOTHESIS_4_MECHANISM
            or self.original_falsifiable_prediction != HYPOTHESIS_4_PREDICTION
            or self.baseline_identity != BASELINE_IDENTITY
            or self.unresolved_semantic_fields != expected_unresolved
            or self.candidate_design_constraints != CANDIDATE_DESIGN_CONSTRAINTS
            or contamination != expected_contamination
            or self.readiness_state != expected_state
        ):
            raise ValueError("Hypothesis 4 readiness identity or decision differs.")
        expected_hash = compute_readiness_hash(self)
        if self.readiness_hash != expected_hash:
            raise ValueError("Hypothesis 4 readiness hash is inconsistent.")
        if self.readiness_id != uuid5(READINESS_NAMESPACE, expected_hash):
            raise ValueError("Hypothesis 4 readiness ID is inconsistent.")
        return self


class M133ResearchGuard:
    @staticmethod
    def reject(action: str, *, year: int | None = None) -> None:
        prohibited = {
            "EXPOSURE_CONTROL_VALIDATION",
            "EXPOSURE_CONTROL_CANDIDATE_RESCUE",
            "PROVIDER_ACCESS",
            "STRATEGY_RUN",
            "BENCHMARK_RUN",
            "BACKTEST_RUN",
            "METRICS_RUN",
            "SNAPSHOT_CREATION",
            "STRATEGY_VERSION_CREATION",
            "APPROVAL",
            "PRODUCTION_WRITE",
        }
        if action in prohibited or year == 2027:
            raise ResearchProtocolError(f"M1-33 prohibits {action}.")


def closure_document(closure: ExposureControlResearchClosure) -> dict[str, object]:
    return closure.model_dump(mode="json", exclude={"closure_id", "closure_hash"})


def compute_closure_hash(closure: ExposureControlResearchClosure) -> str:
    return hashlib.sha256(canonical_json_bytes(closure_document(closure))).hexdigest()


def finalize_closure(values: dict[str, object]) -> ExposureControlResearchClosure:
    provisional = ExposureControlResearchClosure.model_construct(
        **cast(Any, values), closure_id=UUID(int=0), closure_hash="0" * 64
    )
    closure_hash = compute_closure_hash(provisional)
    return ExposureControlResearchClosure.model_validate(
        {
            **values,
            "closure_id": uuid5(CLOSURE_NAMESPACE, closure_hash),
            "closure_hash": closure_hash,
        }
    )


def readiness_document(
    readiness: TurnoverControlResearchReadiness,
) -> dict[str, object]:
    return readiness.model_dump(mode="json", exclude={"readiness_id", "readiness_hash"})


def compute_readiness_hash(readiness: TurnoverControlResearchReadiness) -> str:
    return hashlib.sha256(
        canonical_json_bytes(readiness_document(readiness))
    ).hexdigest()


def finalize_readiness(
    values: dict[str, object],
) -> TurnoverControlResearchReadiness:
    questions = cast(
        tuple[Hypothesis4SemanticQuestion, ...], values["semantic_questions"]
    )
    unresolved = tuple(item.question for item in questions if not item.resolved)
    state: ReadinessState = (
        "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
        if not unresolved
        and values["single_changed_dimension"] != UNRESOLVED_CHANGED_DIMENSION
        else "NOT_READY"
    )
    complete = {
        **values,
        "unresolved_semantic_fields": unresolved,
        "readiness_state": state,
    }
    provisional = TurnoverControlResearchReadiness.model_construct(
        **cast(Any, complete), readiness_id=UUID(int=0), readiness_hash="0" * 64
    )
    readiness_hash = compute_readiness_hash(provisional)
    return TurnoverControlResearchReadiness.model_validate(
        {
            **complete,
            "readiness_id": uuid5(READINESS_NAMESPACE, readiness_hash),
            "readiness_hash": readiness_hash,
        }
    )
