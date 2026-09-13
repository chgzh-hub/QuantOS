"""Immutable M1-23 closure and Holding Constraint readiness contracts."""

from __future__ import annotations

import hashlib
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes

HYPOTHESIS_1_CLOSURE_VERSION: Literal[1] = 1
HOLDING_CONSTRAINT_READINESS_VERSION: Literal[1] = 1
CLOSURE_NAMESPACE = UUID("4da2f67e-5386-4b5a-9f4a-f7f8b52d0d17")
READINESS_NAMESPACE = UUID("56f5d520-f289-458e-85d3-a1e77da834d8")
M1_22_SYNTHESIS_HASH = (
    "7835b9c13f707e327cc133ba3c7ad1b74532452b291fd448b2a03cfbf3549590"
)
HYPOTHESIS_1_HASH = (
    "d8bdae09453636f7db2a84232dd44e3fb6406b29ed0983dc1562493e36814b90"
)
HYPOTHESIS_2_HASH = (
    "a383114b7db79f2c4bcb95066665b9437087da8f11b23386bf4afedcc784c6a2"
)
LEDGER_HASH = (
    "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
)
SELECTED_PARAMETER_HASH = (
    "1670aeeb9e883eec41cc3e3068bfee4f21619f32c5f726d4aff7e30da0a92379"
)
DEVELOPMENT_SNAPSHOT_HASH = (
    "9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60"
)
VALIDATION_SNAPSHOT_HASH = (
    "1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6"
)
EXECUTION_COST_HASH = (
    "62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133"
)
FIXED_DIMENSIONS = (
    "sma_period=5",
    "target_percent=1",
    "baseline entry has no confirmation",
    "execution=NEXT_BAR_CLOSE",
    f"execution_cost_hash={EXECUTION_COST_HASH}",
    "corporate-action and portfolio accounting unchanged",
    "long-only, cash-only, no leverage, no short",
)
CANDIDATE_DESIGN_CONSTRAINTS = (
    "include baseline = no holding constraint",
    "use a very small bounded candidate set",
    "1-20 grid is prohibited",
    "candidate values must have a mechanistic link to <=5 evaluation-bar whipsaw",
    "do not select candidate values from historical return performance",
    "freeze the candidate set before Development execution",
)


class SignalPersistenceResearchClosure(DomainModel):
    closure_version: Literal[1] = HYPOTHESIS_1_CLOSURE_VERSION
    closure_id: UUID
    hypothesis_hash: Sha256Hex
    synthesis_hash: Sha256Hex
    replication_state: Literal["REPLICATED"]
    economic_state: Literal["ECONOMICALLY_MIXED"]
    strict_holdout_readiness_decision: Literal[
        "DEFER_STRICT_HOLDOUT_PREREGISTRATION"
    ]
    closure_state: Literal["MECHANISM_REPLICATED_STRICT_HOLDOUT_DEFERRED"]
    candidate_2_confirmation_bars: Literal[2]
    candidate_2_parameter_hash: Sha256Hex
    candidate_2_freeze_state: Literal[
        "FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION"
    ]
    candidate_3_status: Literal["NOT_AUTHORIZED"]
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
            self.hypothesis_hash != HYPOTHESIS_1_HASH
            or self.synthesis_hash != M1_22_SYNTHESIS_HASH
            or self.candidate_2_parameter_hash != SELECTED_PARAMETER_HASH
            or not any(
                "tune Candidate 2" in item
                for item in self.prohibited_future_actions
            )
            or not any("Candidate 3" in item for item in self.prohibited_future_actions)
            or not any(
                "new hypothesis" in item for item in self.allowed_future_actions
            )
        ):
            raise ValueError("Hypothesis 1 closure identity or freeze differs.")
        expected_hash = compute_closure_hash(self)
        if self.closure_hash != expected_hash:
            raise ValueError("Hypothesis 1 closure hash is inconsistent.")
        if self.closure_id != uuid5(CLOSURE_NAMESPACE, expected_hash):
            raise ValueError("Hypothesis 1 closure ID is inconsistent.")
        return self


class HoldingCounterSemantics(DomainModel):
    unit: Literal["FORMAL_EVALUATION_BARS_WHILE_POSITION_IS_HELD"]
    starts_on: Literal[
        "FIRST_FORMAL_EVALUATION_BAR_AFTER_ENTRY_EXECUTION_COMPLETES"
    ]
    entry_execution_bar_counts: Literal[False]
    warmup_bars_count: Literal[False]
    calendar_days_count: Literal[False]
    execution_delay_adds_holding: Literal[False]
    increments_once_per_held_evaluation_bar: Literal[True]


class CrossHypothesisDatasetStatus(DomainModel):
    role: Literal["DEVELOPMENT", "VALIDATION"]
    dataset_snapshot_hash: Sha256Hex
    evaluation_range: str = Field(min_length=1)
    state: Literal[
        "REUSED_OBSERVED_RESEARCH_DATASET",
        "CROSS_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
    ]
    globally_unseen: Literal[False]
    reuse_requires_prior_protocol_freeze: Literal[True]

    @model_validator(mode="after")
    def validate_dataset(self) -> Self:
        expected = (
            (
                DEVELOPMENT_SNAPSHOT_HASH,
                "[2010-01-01, 2018-01-01)",
                "REUSED_OBSERVED_RESEARCH_DATASET",
            )
            if self.role == "DEVELOPMENT"
            else (
                VALIDATION_SNAPSHOT_HASH,
                "[2018-01-01, 2022-01-01)",
                "CROSS_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
            )
        )
        if (
            self.dataset_snapshot_hash,
            self.evaluation_range,
            self.state,
        ) != expected:
            raise ValueError("Cross-hypothesis dataset identity differs.")
        return self


class CrossHypothesisContaminationStatus(DomainModel):
    interval: str = Field(min_length=1)
    state: str = Field(min_length=1)
    implication: str = Field(min_length=1)


ReadinessConditionName = Literal[
    "HYPOTHESIS_IDENTITY_VALID",
    "MECHANISM_INDEPENDENT_FROM_SIGNAL_PERSISTENCE",
    "BASELINE_FIXED",
    "EXIT_ONLY_CONSTRAINT",
    "HOLDING_COUNTER_SEMANTICS_DEFINED",
    "COST_EXECUTION_ACCOUNTING_UNCHANGED",
    "NO_REAL_DATA_EXECUTION",
    "CONTAMINATION_MAP_EXPLICIT",
    "NO_2027_ACCESS",
    "NO_PERFORMANCE_BASED_CANDIDATE_SELECTION",
]


class HypothesisResearchReadinessCondition(DomainModel):
    condition: ReadinessConditionName
    satisfied: bool
    evidence: str = Field(min_length=1)


class HoldingConstraintSideEffects(DomainModel):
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


class HoldingConstraintResearchReadiness(DomainModel):
    readiness_version: Literal[1] = HOLDING_CONSTRAINT_READINESS_VERSION
    readiness_id: UUID
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    ledger_status: Literal["PROPOSED"]
    mechanism_name: Literal["Holding Constraint"]
    mechanism_definition: Literal[
        "WHILE_LONG_BLOCK_EXIT_UNTIL_MINIMUM_FORMAL_EVALUATION_BARS_HELD"
    ]
    baseline_runtime: Literal["simple_trend_filter_target_percent@1.0.0"]
    baseline_sma_period: Literal[5]
    baseline_target_percent: Literal["1"]
    baseline_signal_persistence: Literal[False]
    baseline_entry_confirmation: Literal[False]
    entry_semantics: Literal["UNCHANGED_BASELINE_SMA5_ENTRY"]
    exit_semantics: Literal[
        "RAW_OFF_EXIT_IS_DELAYED_ONLY_WHILE_HELD_BARS_BELOW_MINIMUM"
    ]
    no_forced_entry: Literal[True]
    no_permanent_hold: Literal[True]
    corporate_actions_continue: Literal[True]
    allowed_changed_dimension: Literal["MINIMUM_HOLDING_BARS_EXIT_ELIGIBILITY_ONLY"]
    fixed_dimensions: tuple[str, ...] = Field(min_length=1)
    holding_counter: HoldingCounterSemantics
    whipsaw_definition: Literal["CLOSED_CYCLE_EXIT_WITHIN_5_EVALUATION_BARS"]
    candidate_design_constraints: tuple[str, ...] = Field(min_length=1)
    candidate_set_frozen: Literal[False]
    signal_persistence_combination: Literal[False]
    development_dataset: CrossHypothesisDatasetStatus
    validation_dataset: CrossHypothesisDatasetStatus
    contamination_map: tuple[CrossHypothesisContaminationStatus, ...] = Field(
        min_length=5
    )
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    execution_mode: Literal["NEXT_BAR_CLOSE"]
    position_sizing: Literal["TARGET_PERCENT_V1"]
    execution_cost_hash: Sha256Hex
    long_only: Literal[True]
    cash_only: Literal[True]
    leverage_allowed: Literal[False]
    short_allowed: Literal[False]
    readiness_conditions: tuple[HypothesisResearchReadinessCondition, ...] = Field(
        min_length=10, max_length=10
    )
    readiness_state: Literal["READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE", "NOT_READY"]
    side_effects: HoldingConstraintSideEffects
    code_provenance: str = Field(min_length=1)
    readiness_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_readiness(self) -> Self:
        required_conditions = {
            "HYPOTHESIS_IDENTITY_VALID",
            "MECHANISM_INDEPENDENT_FROM_SIGNAL_PERSISTENCE",
            "BASELINE_FIXED",
            "EXIT_ONLY_CONSTRAINT",
            "HOLDING_COUNTER_SEMANTICS_DEFINED",
            "COST_EXECUTION_ACCOUNTING_UNCHANGED",
            "NO_REAL_DATA_EXECUTION",
            "CONTAMINATION_MAP_EXPLICIT",
            "NO_2027_ACCESS",
            "NO_PERFORMANCE_BASED_CANDIDATE_SELECTION",
        }
        conditions = {item.condition for item in self.readiness_conditions}
        expected_contamination = {
            "2010-2017": "OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT",
            "2018-2021": "OBSERVED_FOR_SIGNAL_PERSISTENCE_VALIDATION",
            "2025": "EVALUATED / STRICT_HOLDOUT_CONSUMED",
            "2026": "CONTAMINATED / PARTIALLY_EVALUATED",
            "2027": "NOT_FETCHED / NOT_OBSERVED",
        }
        contamination = {
            item.interval: item.state for item in self.contamination_map
        }
        expected_state = (
            "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
            if conditions == required_conditions
            and all(item.satisfied for item in self.readiness_conditions)
            else "NOT_READY"
        )
        if (
            self.hypothesis_hash != HYPOTHESIS_2_HASH
            or self.ledger_hash != LEDGER_HASH
            or self.execution_cost_hash != EXECUTION_COST_HASH
            or self.readiness_state != expected_state
            or self.development_dataset.role != "DEVELOPMENT"
            or self.validation_dataset.role != "VALIDATION"
            or self.fixed_dimensions != FIXED_DIMENSIONS
            or self.candidate_design_constraints != CANDIDATE_DESIGN_CONSTRAINTS
            or contamination != expected_contamination
        ):
            raise ValueError("Holding Constraint readiness identity differs.")
        expected_hash = compute_readiness_hash(self)
        if self.readiness_hash != expected_hash:
            raise ValueError("Holding Constraint readiness hash is inconsistent.")
        if self.readiness_id != uuid5(READINESS_NAMESPACE, expected_hash):
            raise ValueError("Holding Constraint readiness ID is inconsistent.")
        return self


class HoldingConstraintBoundaryGuard:
    """Reject execution and any semantic expansion outside M1-23."""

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
            "SIGNAL_PERSISTENCE_COMBINATION",
            "ENTRY_CHANGE",
            "CANDIDATE_SELECTION",
            "WARMUP_COUNT",
            "CALENDAR_DAY_COUNT",
        }
        if action in prohibited or year == 2027:
            raise ValueError("M1-23 permits closure and readiness freeze only.")


def closure_document(closure: SignalPersistenceResearchClosure) -> dict[str, object]:
    return closure.model_dump(mode="json", exclude={"closure_id", "closure_hash"})


def compute_closure_hash(closure: SignalPersistenceResearchClosure) -> str:
    return _sha256(closure_document(closure))


def finalize_closure(values: dict[str, object]) -> SignalPersistenceResearchClosure:
    provisional = SignalPersistenceResearchClosure.model_construct(
        **cast(Any, values), closure_id=UUID(int=0), closure_hash="0" * 64
    )
    closure_hash = compute_closure_hash(provisional)
    return SignalPersistenceResearchClosure.model_validate(
        {
            **values,
            "closure_id": uuid5(CLOSURE_NAMESPACE, closure_hash),
            "closure_hash": closure_hash,
        }
    )


def readiness_document(
    readiness: HoldingConstraintResearchReadiness,
) -> dict[str, object]:
    return readiness.model_dump(
        mode="json", exclude={"readiness_id", "readiness_hash"}
    )


def compute_readiness_hash(readiness: HoldingConstraintResearchReadiness) -> str:
    return _sha256(readiness_document(readiness))


def finalize_readiness(
    values: dict[str, object],
) -> HoldingConstraintResearchReadiness:
    conditions = cast(
        tuple[HypothesisResearchReadinessCondition, ...],
        values["readiness_conditions"],
    )
    state = (
        "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
        if len(conditions) == 10 and all(item.satisfied for item in conditions)
        else "NOT_READY"
    )
    complete = {**values, "readiness_state": state}
    provisional = HoldingConstraintResearchReadiness.model_construct(
        **cast(Any, complete), readiness_id=UUID(int=0), readiness_hash="0" * 64
    )
    readiness_hash = compute_readiness_hash(provisional)
    return HoldingConstraintResearchReadiness.model_validate(
        {
            **complete,
            "readiness_id": uuid5(READINESS_NAMESPACE, readiness_hash),
            "readiness_hash": readiness_hash,
        }
    )


def _sha256(document: object) -> str:
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()
