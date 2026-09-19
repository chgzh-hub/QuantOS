"""Immutable M1-28 Holding Constraint evidence-synthesis contracts."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.holding_constraint_development_models import (
    EconomicMetrics,
    MechanismMetrics,
)
from quantos.research.holding_constraint_validation_models import (
    CANDIDATE_3_PARAMETER_HASH,
    COMPARATOR_PARAMETER_HASH,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    HYPOTHESIS_HASH,
    READINESS_HASH,
    SELECTED_PARAMETER_HASH,
    STRATEGY_VERSION_ID,
)

__all__ = [
    "DEVELOPMENT_EVALUATION_HASH",
    "DEVELOPMENT_PROTOCOL_HASH",
    "HYPOTHESIS_HASH",
    "READINESS_HASH",
]

HOLDING_CONSTRAINT_EVIDENCE_SYNTHESIS_VERSION: Literal[1] = 1
SYNTHESIS_NAMESPACE = UUID("8352ad2d-a3d3-461b-9f90-ecbbce876d15")
VALIDATION_PROTOCOL_HASH = (
    "12476a1528d0f31822873c6bcbba7766d697f93064f348da47478c9c5a9efc7e"
)
VALIDATION_SEAL_HASH = (
    "94d8969ec54791e86bee52d297cd9f3d1de0945fd691b38e7b6c0145a272118b"
)
VALIDATION_EVALUATION_HASH = (
    "0677b74a5599d7b6644c9907eea7f9687cb177a58b6b0a471733ff64510ebe48"
)

Period = Literal["DEVELOPMENT", "VALIDATION"]
Instrument = Literal["SPY", "QQQ", "IWM"]
MechanismReplicationState = Literal["REPLICATED", "NOT_REPLICATED"]
EconomicEvidenceState = Literal[
    "ECONOMICALLY_CONSISTENT_POSITIVE",
    "ECONOMICALLY_MIXED",
    "ECONOMICALLY_NEGATIVE",
]
ReadinessDecision = Literal[
    "READY_FOR_FUTURE_STRICT_HOLDOUT_PREREGISTRATION",
    "DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION",
    "NOT_READY_FOR_FUTURE_STRICT_HOLDOUT_PREREGISTRATION",
]
DimensionName = Literal[
    "MECHANISM_REPLICATION",
    "CROSS_INSTRUMENT_CONSISTENCY",
    "DEVELOPMENT_VALIDATION_INDEPENDENCE",
    "CANDIDATE_FREEZE_INTEGRITY",
    "ECONOMIC_EVIDENCE_CONSISTENCY",
    "TRANSACTION_COST_BURDEN",
    "BENCHMARK_GAP",
    "MODEL_SIMPLICITY",
    "IMPLEMENTATION_INTEGRITY",
    "DATA_ACCOUNTING_INTEGRITY",
    "REMAINING_DEGREES_OF_FREEDOM",
    "CROSS_HYPOTHESIS_CONTAMINATION",
    "FUTURE_HOLDOUT_AVAILABILITY",
    "GOVERNANCE_READINESS",
]
DimensionState = Literal["SUPPORTIVE", "SATISFIED", "CONCERN", "PROTECTED"]


class HoldingConstraintMechanismDirectionEvidence(DomainModel):
    period: Period
    instrument: Instrument
    raw_transition_candidate: int = Field(ge=0)
    raw_transition_comparator: int = Field(ge=0)
    raw_transition_equal: bool
    short_cycle_count_delta: int
    short_cycle_ratio_delta: Decimal
    turnover_delta: Decimal
    execution_cost_delta: Decimal
    average_holding_duration_delta: Decimal
    eligible_position_transition_delta: int
    suppressed_exit_count: int = Field(ge=0)
    supported: bool

    @model_validator(mode="after")
    def validate_direction(self) -> Self:
        raw_equal = self.raw_transition_candidate == self.raw_transition_comparator
        expected = all(
            (
                raw_equal,
                self.short_cycle_count_delta <= 0,
                self.short_cycle_ratio_delta <= 0,
                self.turnover_delta <= 0,
                self.execution_cost_delta <= 0,
                self.average_holding_duration_delta >= 0,
            )
        )
        if self.raw_transition_equal != raw_equal or self.supported != expected:
            raise ValueError("Holding mechanism direction evidence is inconsistent.")
        return self


class HoldingConstraintMechanismReplicationRow(DomainModel):
    instrument: Instrument
    development: HoldingConstraintMechanismDirectionEvidence
    validation: HoldingConstraintMechanismDirectionEvidence
    replicated: bool

    @model_validator(mode="after")
    def validate_replication(self) -> Self:
        expected = self.development.supported and self.validation.supported
        if (
            self.development.period != "DEVELOPMENT"
            or self.validation.period != "VALIDATION"
            or self.development.instrument != self.instrument
            or self.validation.instrument != self.instrument
            or self.replicated != expected
        ):
            raise ValueError("Holding mechanism replication row is inconsistent.")
        return self


class HoldingConstraintMechanismReplicationAssessment(DomainModel):
    rows: tuple[
        HoldingConstraintMechanismReplicationRow,
        HoldingConstraintMechanismReplicationRow,
        HoldingConstraintMechanismReplicationRow,
    ]
    development_supported_count: int = Field(ge=0, le=3)
    validation_supported_count: int = Field(ge=0, le=3)
    replicated_instrument_count: int = Field(ge=0, le=3)
    state: MechanismReplicationState

    @classmethod
    def create(
        cls,
        rows: tuple[
            HoldingConstraintMechanismReplicationRow,
            HoldingConstraintMechanismReplicationRow,
            HoldingConstraintMechanismReplicationRow,
        ],
    ) -> HoldingConstraintMechanismReplicationAssessment:
        development_count = sum(row.development.supported for row in rows)
        validation_count = sum(row.validation.supported for row in rows)
        replicated_count = sum(row.replicated for row in rows)
        state: MechanismReplicationState = (
            "REPLICATED"
            if development_count >= 2 and validation_count >= 2
            else "NOT_REPLICATED"
        )
        return cls(
            rows=rows,
            development_supported_count=development_count,
            validation_supported_count=validation_count,
            replicated_instrument_count=replicated_count,
            state=state,
        )

    @model_validator(mode="after")
    def validate_assessment(self) -> Self:
        if tuple(row.instrument for row in self.rows) != ("SPY", "QQQ", "IWM"):
            raise ValueError("Holding mechanism replication universe is incomplete.")
        development_count = sum(row.development.supported for row in self.rows)
        validation_count = sum(row.validation.supported for row in self.rows)
        replicated_count = sum(row.replicated for row in self.rows)
        state: MechanismReplicationState = (
            "REPLICATED"
            if development_count >= 2 and validation_count >= 2
            else "NOT_REPLICATED"
        )
        if (
            self.development_supported_count != development_count
            or self.validation_supported_count != validation_count
            or self.replicated_instrument_count != replicated_count
            or self.state != state
        ):
            raise ValueError("Holding mechanism replication assessment differs.")
        return self


class PeriodInstrumentEvidence(DomainModel):
    period: Period
    instrument: Instrument
    candidate: EconomicMetrics
    comparator: EconomicMetrics
    benchmark: EconomicMetrics
    candidate_mechanism: MechanismMetrics
    comparator_mechanism: MechanismMetrics


class EconomicDirection(DomainModel):
    period: Period
    instrument: Instrument
    return_nonworse: bool
    cagr_nonworse: bool | None
    drawdown_nonworse: bool
    volatility_nonworse: bool | None
    sharpe_nonworse: bool | None
    benchmark_return_gap: Decimal


class HoldingConstraintEconomicEvidenceAssessment(DomainModel):
    layers: tuple[
        PeriodInstrumentEvidence,
        PeriodInstrumentEvidence,
        PeriodInstrumentEvidence,
        PeriodInstrumentEvidence,
        PeriodInstrumentEvidence,
        PeriodInstrumentEvidence,
    ]
    directions: tuple[
        EconomicDirection,
        EconomicDirection,
        EconomicDirection,
        EconomicDirection,
        EconomicDirection,
        EconomicDirection,
    ]
    candidate_return_better_count: int = Field(ge=0, le=6)
    benchmark_higher_return_count: int = Field(ge=0, le=6)
    state: EconomicEvidenceState
    rationale: str = Field(min_length=1)

    @classmethod
    def create(
        cls,
        layers: tuple[
            PeriodInstrumentEvidence,
            PeriodInstrumentEvidence,
            PeriodInstrumentEvidence,
            PeriodInstrumentEvidence,
            PeriodInstrumentEvidence,
            PeriodInstrumentEvidence,
        ],
    ) -> HoldingConstraintEconomicEvidenceAssessment:
        directions = tuple(_economic_direction(layer) for layer in layers)
        metric_directions = tuple(
            value
            for direction in directions
            for value in (
                direction.return_nonworse,
                direction.cagr_nonworse,
                direction.drawdown_nonworse,
                direction.volatility_nonworse,
                direction.sharpe_nonworse,
            )
            if value is not None
        )
        if all(metric_directions):
            state: EconomicEvidenceState = "ECONOMICALLY_CONSISTENT_POSITIVE"
        elif not any(metric_directions):
            state = "ECONOMICALLY_NEGATIVE"
        else:
            state = "ECONOMICALLY_MIXED"
        return cls(
            layers=layers,
            directions=cast(Any, directions),
            candidate_return_better_count=sum(
                direction.return_nonworse for direction in directions
            ),
            benchmark_higher_return_count=sum(
                direction.benchmark_return_gap < 0 for direction in directions
            ),
            state=state,
            rationale=(
                "Candidate-versus-Comparator return, CAGR, drawdown, volatility, "
                "and Sharpe directions are evaluated separately and are mixed; "
                "Benchmark context is descriptive rather than a mechanism criterion."
            ),
        )


class TransactionCostBurden(DomainModel):
    period: Period
    instrument: Instrument
    turnover: Decimal
    execution_cost: Decimal
    cost_to_initial_capital: Decimal

    @model_validator(mode="after")
    def validate_ratio(self) -> Self:
        if self.cost_to_initial_capital != self.execution_cost / Decimal("10000"):
            raise ValueError("Transaction-cost burden ratio is inconsistent.")
        return self


class ExposureEvidence(DomainModel):
    period: Period
    instrument: Instrument
    candidate_time_invested: Decimal
    comparator_time_invested: Decimal
    time_invested_delta: Decimal
    candidate_average_capital_deployed: Decimal
    comparator_average_capital_deployed: Decimal
    average_capital_deployed_delta: Decimal

    @model_validator(mode="after")
    def validate_deltas(self) -> Self:
        if (
            self.time_invested_delta
            != self.candidate_time_invested - self.comparator_time_invested
            or self.average_capital_deployed_delta
            != self.candidate_average_capital_deployed
            - self.comparator_average_capital_deployed
        ):
            raise ValueError("Exposure evidence deltas are inconsistent.")
        return self


class ContaminationStatus(DomainModel):
    interval: str = Field(min_length=1)
    state: str = Field(min_length=1)
    role: str = Field(min_length=1)


class ReadinessDimension(DomainModel):
    dimension: DimensionName
    state: DimensionState
    evidence: str = Field(min_length=1)


class FutureStrictHoldoutReadinessAssessment(DomainModel):
    dimensions: tuple[ReadinessDimension, ...] = Field(min_length=14, max_length=14)
    mechanism_state: MechanismReplicationState
    economic_state: EconomicEvidenceState
    implementation_integrity_verified: bool
    candidate_freeze_integrity_verified: bool
    future_holdout_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    future_holdout_metadata_count: Literal[0]
    decision: ReadinessDecision
    rationale: tuple[str, ...] = Field(min_length=1)

    @classmethod
    def create(
        cls,
        *,
        dimensions: tuple[ReadinessDimension, ...],
        mechanism_state: MechanismReplicationState,
        economic_state: EconomicEvidenceState,
        implementation_integrity_verified: bool,
        candidate_freeze_integrity_verified: bool,
        future_holdout_state: str,
        future_holdout_metadata_count: int,
    ) -> FutureStrictHoldoutReadinessAssessment:
        decision = determine_readiness(
            mechanism_state=mechanism_state,
            economic_state=economic_state,
            implementation_integrity_verified=implementation_integrity_verified,
            candidate_freeze_integrity_verified=candidate_freeze_integrity_verified,
            future_holdout_state=future_holdout_state,
            future_holdout_metadata_count=future_holdout_metadata_count,
        )
        return cls(
            dimensions=dimensions,
            mechanism_state=mechanism_state,
            economic_state=economic_state,
            implementation_integrity_verified=implementation_integrity_verified,
            candidate_freeze_integrity_verified=candidate_freeze_integrity_verified,
            future_holdout_state=cast(Any, future_holdout_state),
            future_holdout_metadata_count=cast(Any, future_holdout_metadata_count),
            decision=decision,
            rationale=(
                "The preregistered holding mechanism replicated in Development "
                "and Validation across all three instruments.",
                "Economic directions are mixed and all six fully invested "
                "Benchmarks have higher total return.",
                "Modeled execution costs remain material relative to initial capital.",
                "Deferral preserves the future 2027 candidate and freezes Candidate 2.",
            ),
        )

    @model_validator(mode="after")
    def validate_readiness(self) -> Self:
        required = {
            "MECHANISM_REPLICATION",
            "CROSS_INSTRUMENT_CONSISTENCY",
            "DEVELOPMENT_VALIDATION_INDEPENDENCE",
            "CANDIDATE_FREEZE_INTEGRITY",
            "ECONOMIC_EVIDENCE_CONSISTENCY",
            "TRANSACTION_COST_BURDEN",
            "BENCHMARK_GAP",
            "MODEL_SIMPLICITY",
            "IMPLEMENTATION_INTEGRITY",
            "DATA_ACCOUNTING_INTEGRITY",
            "REMAINING_DEGREES_OF_FREEDOM",
            "CROSS_HYPOTHESIS_CONTAMINATION",
            "FUTURE_HOLDOUT_AVAILABILITY",
            "GOVERNANCE_READINESS",
        }
        if {item.dimension for item in self.dimensions} != required:
            raise ValueError("Future-holdout readiness dimensions are incomplete.")
        expected = determine_readiness(
            mechanism_state=self.mechanism_state,
            economic_state=self.economic_state,
            implementation_integrity_verified=self.implementation_integrity_verified,
            candidate_freeze_integrity_verified=(
                self.candidate_freeze_integrity_verified
            ),
            future_holdout_state=self.future_holdout_state,
            future_holdout_metadata_count=self.future_holdout_metadata_count,
        )
        if self.decision != expected:
            raise ValueError("Future-holdout readiness decision is inconsistent.")
        return self


class SynthesisSideEffects(DomainModel):
    provider_calls: Literal[0] = 0
    strategy_runs: Literal[0] = 0
    benchmark_runs: Literal[0] = 0
    replay_runs: Literal[0] = 0
    backtest_delta: Literal[0] = 0
    metrics_delta: Literal[0] = 0
    snapshot_delta: Literal[0] = 0
    strategy_version_delta: Literal[0] = 0
    approval_delta: Literal[0] = 0
    production_delta: Literal[0] = 0
    bars_delta: Literal[0] = 0
    corporate_actions_delta: Literal[0] = 0


class HoldingConstraintEvidenceSynthesis(DomainModel):
    synthesis_version: Literal[1] = HOLDING_CONSTRAINT_EVIDENCE_SYNTHESIS_VERSION
    synthesis_id: UUID
    hypothesis_hash: Sha256Hex
    readiness_hash: Sha256Hex
    development_protocol_hash: Sha256Hex
    development_evaluation_hash: Sha256Hex
    validation_protocol_hash: Sha256Hex
    validation_seal_hash: Sha256Hex
    validation_evaluation_hash: Sha256Hex
    strategy_version_id: UUID
    strategy_version_status: Literal["TESTING"]
    selected_candidate: Literal[2]
    selected_minimum_holding_bars: Literal[2]
    selected_parameter_hash: Sha256Hex
    comparator_candidate: Literal[0]
    comparator_minimum_holding_bars: Literal[0]
    comparator_parameter_hash: Sha256Hex
    candidate_3_parameter_hash: Sha256Hex
    candidate_3_status: Literal["NOT_AUTHORIZED"]
    candidate_3_runs: Literal[0]
    development_observation_state: Literal[
        "OBSERVED_FOR_HOLDING_CONSTRAINT_DEVELOPMENT"
    ]
    validation_observation_state: Literal[
        "OBSERVED_FOR_HOLDING_CONSTRAINT_VALIDATION"
    ]
    mechanism_replication: HoldingConstraintMechanismReplicationAssessment
    economic_evidence: HoldingConstraintEconomicEvidenceAssessment
    benchmark_context: Literal["DESCRIPTIVE_ONLY"]
    transaction_cost_burden: tuple[
        TransactionCostBurden,
        TransactionCostBurden,
        TransactionCostBurden,
        TransactionCostBurden,
        TransactionCostBurden,
        TransactionCostBurden,
    ]
    exposure_evidence: tuple[
        ExposureEvidence,
        ExposureEvidence,
        ExposureEvidence,
        ExposureEvidence,
        ExposureEvidence,
        ExposureEvidence,
    ]
    contamination_map: tuple[ContaminationStatus, ...] = Field(min_length=5)
    future_holdout_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    future_holdout_metadata_count: Literal[0]
    readiness: FutureStrictHoldoutReadinessAssessment
    candidate_future_tuning_status: Literal[
        "FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION"
    ]
    prohibited_next_actions: tuple[str, ...] = Field(min_length=1)
    allowed_next_action: Literal[
        "ARCHIVE_CANDIDATE_2_AND_EVALUATE_HYPOTHESIS_3_READINESS"
    ]
    side_effects: SynthesisSideEffects
    code_provenance: str = Field(min_length=1)
    synthesis_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_synthesis(self) -> Self:
        if (
            self.hypothesis_hash != HYPOTHESIS_HASH
            or self.readiness_hash != READINESS_HASH
            or self.development_protocol_hash != DEVELOPMENT_PROTOCOL_HASH
            or self.development_evaluation_hash != DEVELOPMENT_EVALUATION_HASH
            or self.validation_protocol_hash != VALIDATION_PROTOCOL_HASH
            or self.validation_seal_hash != VALIDATION_SEAL_HASH
            or self.validation_evaluation_hash != VALIDATION_EVALUATION_HASH
            or self.strategy_version_id != STRATEGY_VERSION_ID
            or self.selected_parameter_hash != SELECTED_PARAMETER_HASH
            or self.comparator_parameter_hash != COMPARATOR_PARAMETER_HASH
            or self.candidate_3_parameter_hash != CANDIDATE_3_PARAMETER_HASH
            or self.mechanism_replication.state != self.readiness.mechanism_state
            or self.economic_evidence.state != self.readiness.economic_state
            or self.future_holdout_state != self.readiness.future_holdout_state
        ):
            raise ValueError("Holding evidence synthesis identity differs.")
        expected_hash = compute_synthesis_hash(self)
        if self.synthesis_hash != expected_hash:
            raise ValueError("Holding evidence synthesis hash is inconsistent.")
        if self.synthesis_id != uuid5(SYNTHESIS_NAMESPACE, expected_hash):
            raise ValueError("Holding evidence synthesis ID is inconsistent.")
        return self


class HoldingConstraintEvidenceSynthesisGuard:
    """Fail closed for anything beyond frozen-artifact synthesis."""

    @staticmethod
    def reject_prohibited_action(action: str, *, year: int | None = None) -> None:
        prohibited = {
            "PROVIDER_ACCESS",
            "SNAPSHOT_CREATION",
            "PRICE_READ",
            "STRATEGY_RUN",
            "BENCHMARK_RUN",
            "BACKTEST_RUN",
            "METRICS_RUN",
            "REPLAY_RUN",
            "CROSS_HYPOTHESIS_OPTIMIZATION",
            "COMBINATION",
            "CANDIDATE_TUNING",
            "CANDIDATE_3_RUN",
        }
        if action in prohibited or year == 2027:
            raise ValueError("M1-28 permits frozen-artifact synthesis only.")


def determine_readiness(
    *,
    mechanism_state: MechanismReplicationState,
    economic_state: EconomicEvidenceState,
    implementation_integrity_verified: bool,
    candidate_freeze_integrity_verified: bool,
    future_holdout_state: str,
    future_holdout_metadata_count: int,
) -> ReadinessDecision:
    if (
        mechanism_state != "REPLICATED"
        or not implementation_integrity_verified
        or not candidate_freeze_integrity_verified
        or future_holdout_state != "NOT_FETCHED / NOT_OBSERVED"
        or future_holdout_metadata_count != 0
    ):
        return "NOT_READY_FOR_FUTURE_STRICT_HOLDOUT_PREREGISTRATION"
    if economic_state == "ECONOMICALLY_MIXED":
        return "DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION"
    if economic_state == "ECONOMICALLY_NEGATIVE":
        return "NOT_READY_FOR_FUTURE_STRICT_HOLDOUT_PREREGISTRATION"
    return "READY_FOR_FUTURE_STRICT_HOLDOUT_PREREGISTRATION"


def synthesis_document(
    synthesis: HoldingConstraintEvidenceSynthesis,
) -> dict[str, object]:
    return synthesis.model_dump(
        mode="json", exclude={"synthesis_id", "synthesis_hash"}
    )


def compute_synthesis_hash(synthesis: HoldingConstraintEvidenceSynthesis) -> str:
    document = canonical_json_bytes(synthesis_document(synthesis))
    return hashlib.sha256(document).hexdigest()


def finalize_synthesis(values: dict[str, object]) -> HoldingConstraintEvidenceSynthesis:
    provisional = HoldingConstraintEvidenceSynthesis.model_construct(
        **cast(Any, values), synthesis_id=UUID(int=0), synthesis_hash="0" * 64
    )
    synthesis_hash = compute_synthesis_hash(provisional)
    return HoldingConstraintEvidenceSynthesis.model_validate(
        {
            **values,
            "synthesis_id": uuid5(SYNTHESIS_NAMESPACE, synthesis_hash),
            "synthesis_hash": synthesis_hash,
        }
    )


def _economic_direction(layer: PeriodInstrumentEvidence) -> EconomicDirection:
    candidate = layer.candidate
    comparator = layer.comparator
    return EconomicDirection(
        period=layer.period,
        instrument=layer.instrument,
        return_nonworse=candidate.total_return >= comparator.total_return,
        cagr_nonworse=_optional_nonworse(candidate.cagr, comparator.cagr, higher=True),
        drawdown_nonworse=candidate.max_drawdown >= comparator.max_drawdown,
        volatility_nonworse=_optional_nonworse(
            candidate.annualized_volatility,
            comparator.annualized_volatility,
            higher=False,
        ),
        sharpe_nonworse=_optional_nonworse(
            candidate.sharpe_ratio, comparator.sharpe_ratio, higher=True
        ),
        benchmark_return_gap=candidate.total_return - layer.benchmark.total_return,
    )


def _optional_nonworse(
    value: Decimal | None, baseline: Decimal | None, *, higher: bool
) -> bool | None:
    if value is None or baseline is None:
        return None
    return value >= baseline if higher else value <= baseline
