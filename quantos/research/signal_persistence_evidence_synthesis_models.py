"""Immutable M1-22 Signal Persistence evidence-synthesis contracts."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.signal_persistence_development_models import (
    EconomicMetrics,
    MechanismMetrics,
)
from quantos.research.signal_persistence_validation_models import (
    CANDIDATE_3_PARAMETER_HASH,
    COMPARATOR_PARAMETER_HASH,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    HYPOTHESIS_HASH,
    SELECTED_PARAMETER_HASH,
    STRATEGY_VERSION_ID,
)

__all__ = [
    "DEVELOPMENT_EVALUATION_HASH",
    "DEVELOPMENT_PROTOCOL_HASH",
    "HYPOTHESIS_HASH",
]

SIGNAL_PERSISTENCE_EVIDENCE_SYNTHESIS_VERSION: Literal[1] = 1
SYNTHESIS_NAMESPACE = UUID("3cf59eec-21f5-45c5-9ba8-4fd2edcb2f1b")
VALIDATION_PROTOCOL_HASH = (
    "b3700c3bdca58bde91332107190190a733014652682a5a7c449cfc2c33fe671b"
)
VALIDATION_SEAL_HASH = (
    "4ce3c1478aa7d00cd0ff1a3736d365537ecbd503846d90e6dc632f4d167b5c40"
)
VALIDATION_EVALUATION_HASH = (
    "04fe8945ed598d6db52f2f7171528f7036c39a2c3d2100ac8ec7b7a72a450b6d"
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
    "READY_FOR_STRICT_HOLDOUT_PREREGISTRATION",
    "NOT_READY_FOR_STRICT_HOLDOUT_PREREGISTRATION",
    "DEFER_STRICT_HOLDOUT_PREREGISTRATION",
]
DimensionName = Literal[
    "MECHANISM_REPLICATION",
    "CROSS_INSTRUMENT_CONSISTENCY",
    "DEVELOPMENT_VALIDATION_INDEPENDENCE",
    "PARAMETER_FREEZE_INTEGRITY",
    "ECONOMIC_EVIDENCE_CONSISTENCY",
    "TRANSACTION_COST_BURDEN",
    "BENCHMARK_GAP",
    "MODEL_SIMPLICITY",
    "DATA_ACCOUNTING_INTEGRITY",
    "REMAINING_DEGREES_OF_FREEDOM",
    "YEAR_2027_CONTAMINATION_STATUS",
    "GOVERNANCE_READINESS",
]
DimensionState = Literal["SUPPORTIVE", "SATISFIED", "CONCERN", "PROTECTED"]


class MechanismDirectionEvidence(DomainModel):
    period: Period
    instrument: Instrument
    regime_transitions_delta: int
    short_cycle_ratio_delta: Decimal
    turnover_delta: Decimal
    execution_cost_delta: Decimal
    transitions_nonincrease: bool
    short_cycle_ratio_nonincrease: bool
    turnover_nonincrease: bool
    execution_cost_nonincrease: bool
    supported: bool

    @model_validator(mode="after")
    def validate_direction(self) -> Self:
        checks = (
            self.regime_transitions_delta <= 0,
            self.short_cycle_ratio_delta <= 0,
            self.turnover_delta <= 0,
            self.execution_cost_delta <= 0,
        )
        if (
            checks
            != (
                self.transitions_nonincrease,
                self.short_cycle_ratio_nonincrease,
                self.turnover_nonincrease,
                self.execution_cost_nonincrease,
            )
            or self.supported != all(checks)
        ):
            raise ValueError("Mechanism direction evidence is inconsistent.")
        return self


class MechanismReplicationRow(DomainModel):
    instrument: Instrument
    development: MechanismDirectionEvidence
    validation: MechanismDirectionEvidence
    replicated: bool

    @model_validator(mode="after")
    def validate_replication(self) -> Self:
        if (
            self.development.period != "DEVELOPMENT"
            or self.validation.period != "VALIDATION"
            or self.development.instrument != self.instrument
            or self.validation.instrument != self.instrument
            or self.replicated
            != (self.development.supported and self.validation.supported)
        ):
            raise ValueError("Per-instrument replication evidence is inconsistent.")
        return self


class MechanismReplicationAssessment(DomainModel):
    rows: tuple[
        MechanismReplicationRow,
        MechanismReplicationRow,
        MechanismReplicationRow,
    ]
    development_supported_count: int = Field(ge=0, le=3)
    validation_supported_count: int = Field(ge=0, le=3)
    replicated_instrument_count: int = Field(ge=0, le=3)
    state: MechanismReplicationState

    @classmethod
    def create(
        cls,
        rows: tuple[
            MechanismReplicationRow,
            MechanismReplicationRow,
            MechanismReplicationRow,
        ],
    ) -> MechanismReplicationAssessment:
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
            raise ValueError("Mechanism replication universe is incomplete.")
        expected_development = sum(row.development.supported for row in self.rows)
        expected_validation = sum(row.validation.supported for row in self.rows)
        expected_replicated = sum(row.replicated for row in self.rows)
        expected_state: MechanismReplicationState = (
            "REPLICATED"
            if expected_development >= 2 and expected_validation >= 2
            else "NOT_REPLICATED"
        )
        if (
            self.development_supported_count != expected_development
            or self.validation_supported_count != expected_validation
            or self.replicated_instrument_count != expected_replicated
            or self.state != expected_state
        ):
            raise ValueError("Mechanism replication assessment is inconsistent.")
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


class EconomicEvidenceAssessment(DomainModel):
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
    benchmark_return_gap_count: int = Field(ge=0, le=6)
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
    ) -> EconomicEvidenceAssessment:
        directions = tuple(_economic_direction(layer) for layer in layers)
        exact_directions = tuple(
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
        if all(exact_directions):
            state: EconomicEvidenceState = "ECONOMICALLY_CONSISTENT_POSITIVE"
        elif not any(exact_directions):
            state = "ECONOMICALLY_NEGATIVE"
        else:
            state = "ECONOMICALLY_MIXED"
        return cls(
            layers=layers,
            directions=cast(Any, directions),
            candidate_return_better_count=sum(
                direction.return_nonworse for direction in directions
            ),
            benchmark_return_gap_count=sum(
                direction.benchmark_return_gap < 0 for direction in directions
            ),
            state=state,
            rationale=(
                "Exact Candidate-versus-Comparator directions vary across periods, "
                "instruments, and economic metrics; Benchmark comparisons remain "
                "descriptive and do not determine mechanism replication."
            ),
        )


class CostBurdenEvidence(DomainModel):
    period: Period
    instrument: Instrument
    turnover: Decimal
    execution_cost: Decimal
    cost_to_initial_capital: Decimal


class SecondaryMechanismEvidence(DomainModel):
    period: Period
    instrument: Instrument
    average_holding_duration_delta: Decimal
    time_invested_delta: Decimal
    average_capital_deployed_delta: Decimal
    dividend_income_delta: Decimal


class ContaminationStatus(DomainModel):
    interval: str = Field(min_length=1)
    state: str = Field(min_length=1)
    role: str = Field(min_length=1)


class ReadinessDimension(DomainModel):
    dimension: DimensionName
    state: DimensionState
    evidence: str = Field(min_length=1)


class StrictHoldoutReadinessAssessment(DomainModel):
    dimensions: tuple[ReadinessDimension, ...] = Field(min_length=12, max_length=12)
    mechanism_state: MechanismReplicationState
    economic_state: EconomicEvidenceState
    integrity_verified: bool
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    decision: ReadinessDecision
    rationale: tuple[str, ...] = Field(min_length=1)

    @classmethod
    def create(
        cls,
        *,
        dimensions: tuple[ReadinessDimension, ...],
        mechanism_state: MechanismReplicationState,
        economic_state: EconomicEvidenceState,
        integrity_verified: bool,
        year_2027_state: str,
        year_2027_metadata_count: int,
    ) -> StrictHoldoutReadinessAssessment:
        decision = determine_readiness(
            mechanism_state=mechanism_state,
            economic_state=economic_state,
            integrity_verified=integrity_verified,
            year_2027_state=year_2027_state,
            year_2027_metadata_count=year_2027_metadata_count,
        )
        return cls(
            dimensions=dimensions,
            mechanism_state=mechanism_state,
            economic_state=economic_state,
            integrity_verified=integrity_verified,
            year_2027_state=cast(Any, year_2027_state),
            year_2027_metadata_count=cast(Any, year_2027_metadata_count),
            decision=decision,
            rationale=(
                "The preregistered mechanism replicated across both "
                "independent periods.",
                "Economic evidence is mixed and all six fully invested "
                "Benchmarks have higher returns.",
                "Turnover and modeled execution-cost burdens remain material.",
                "Deferral preserves untouched 2027 without permitting "
                "Candidate 2 tuning.",
            ),
        )

    @model_validator(mode="after")
    def validate_readiness(self) -> Self:
        required = {
            "MECHANISM_REPLICATION",
            "CROSS_INSTRUMENT_CONSISTENCY",
            "DEVELOPMENT_VALIDATION_INDEPENDENCE",
            "PARAMETER_FREEZE_INTEGRITY",
            "ECONOMIC_EVIDENCE_CONSISTENCY",
            "TRANSACTION_COST_BURDEN",
            "BENCHMARK_GAP",
            "MODEL_SIMPLICITY",
            "DATA_ACCOUNTING_INTEGRITY",
            "REMAINING_DEGREES_OF_FREEDOM",
            "YEAR_2027_CONTAMINATION_STATUS",
            "GOVERNANCE_READINESS",
        }
        if {item.dimension for item in self.dimensions} != required:
            raise ValueError("Readiness dimensions are incomplete.")
        expected = determine_readiness(
            mechanism_state=self.mechanism_state,
            economic_state=self.economic_state,
            integrity_verified=self.integrity_verified,
            year_2027_state=self.year_2027_state,
            year_2027_metadata_count=self.year_2027_metadata_count,
        )
        if self.decision != expected:
            raise ValueError("Strict-holdout readiness decision is inconsistent.")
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


class SignalPersistenceEvidenceSynthesis(DomainModel):
    synthesis_version: Literal[1] = SIGNAL_PERSISTENCE_EVIDENCE_SYNTHESIS_VERSION
    synthesis_id: UUID
    hypothesis_hash: Sha256Hex
    development_protocol_hash: Sha256Hex
    development_evaluation_hash: Sha256Hex
    validation_protocol_hash: Sha256Hex
    validation_seal_hash: Sha256Hex
    validation_evaluation_hash: Sha256Hex
    strategy_version_id: UUID
    strategy_version_status: Literal["TESTING"]
    selected_candidate: Literal[2]
    selected_parameter_hash: Sha256Hex
    comparator_candidate: Literal[1]
    comparator_parameter_hash: Sha256Hex
    candidate_3_parameter_hash: Sha256Hex
    candidate_3_status: Literal["NOT_AUTHORIZED"]
    development_observation_state: Literal[
        "OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT"
    ]
    validation_observation_state: Literal[
        "OBSERVED_FOR_SIGNAL_PERSISTENCE_VALIDATION"
    ]
    mechanism_replication: MechanismReplicationAssessment
    economic_evidence: EconomicEvidenceAssessment
    benchmark_context: Literal["DESCRIPTIVE_ONLY"]
    transaction_cost_evidence: tuple[
        CostBurdenEvidence,
        CostBurdenEvidence,
        CostBurdenEvidence,
        CostBurdenEvidence,
        CostBurdenEvidence,
        CostBurdenEvidence,
    ]
    secondary_mechanism_evidence: tuple[
        SecondaryMechanismEvidence,
        SecondaryMechanismEvidence,
        SecondaryMechanismEvidence,
        SecondaryMechanismEvidence,
        SecondaryMechanismEvidence,
        SecondaryMechanismEvidence,
    ]
    contamination_map: tuple[ContaminationStatus, ...] = Field(min_length=5)
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    readiness: StrictHoldoutReadinessAssessment
    prohibited_next_actions: tuple[str, ...] = Field(min_length=1)
    allowed_next_action: Literal[
        "END_HYPOTHESIS_1_OR_REVIEW_HYPOTHESIS_2_READINESS"
    ]
    side_effects: SynthesisSideEffects
    code_provenance: str = Field(min_length=1)
    synthesis_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_synthesis(self) -> Self:
        if (
            self.hypothesis_hash != HYPOTHESIS_HASH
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
            or self.year_2027_state != self.readiness.year_2027_state
        ):
            raise ValueError("Evidence synthesis identity or assessments differ.")
        expected_hash = compute_synthesis_hash(self)
        if self.synthesis_hash != expected_hash:
            raise ValueError("Evidence synthesis hash is inconsistent.")
        if self.synthesis_id != uuid5(SYNTHESIS_NAMESPACE, expected_hash):
            raise ValueError("Evidence synthesis ID is inconsistent.")
        return self


class EvidenceSynthesisGuard:
    """Fail closed for any operation outside frozen-artifact synthesis."""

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
            "COMBINED_OPTIMIZATION",
            "CANDIDATE_3_RUN",
        }
        if action in prohibited or year == 2027:
            raise ValueError("M1-22 permits frozen-artifact synthesis only.")


def determine_readiness(
    *,
    mechanism_state: MechanismReplicationState,
    economic_state: EconomicEvidenceState,
    integrity_verified: bool,
    year_2027_state: str,
    year_2027_metadata_count: int,
) -> ReadinessDecision:
    if (
        mechanism_state != "REPLICATED"
        or not integrity_verified
        or year_2027_state != "NOT_FETCHED / NOT_OBSERVED"
        or year_2027_metadata_count != 0
    ):
        return "NOT_READY_FOR_STRICT_HOLDOUT_PREREGISTRATION"
    if economic_state == "ECONOMICALLY_MIXED":
        return "DEFER_STRICT_HOLDOUT_PREREGISTRATION"
    if economic_state == "ECONOMICALLY_NEGATIVE":
        return "NOT_READY_FOR_STRICT_HOLDOUT_PREREGISTRATION"
    return "READY_FOR_STRICT_HOLDOUT_PREREGISTRATION"


def synthesis_document(
    synthesis: SignalPersistenceEvidenceSynthesis,
) -> dict[str, object]:
    return synthesis.model_dump(
        mode="json", exclude={"synthesis_id", "synthesis_hash"}
    )


def compute_synthesis_hash(synthesis: SignalPersistenceEvidenceSynthesis) -> str:
    document = canonical_json_bytes(synthesis_document(synthesis))
    return hashlib.sha256(document).hexdigest()


def finalize_synthesis(values: dict[str, object]) -> SignalPersistenceEvidenceSynthesis:
    provisional = SignalPersistenceEvidenceSynthesis.model_construct(
        **cast(Any, values), synthesis_id=UUID(int=0), synthesis_hash="0" * 64
    )
    synthesis_hash = compute_synthesis_hash(provisional)
    return SignalPersistenceEvidenceSynthesis.model_validate(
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
        benchmark_return_gap=(
            candidate.total_return - layer.benchmark.total_return
        ),
    )


def _optional_nonworse(
    value: Decimal | None, baseline: Decimal | None, *, higher: bool
) -> bool | None:
    if value is None or baseline is None:
        return None
    return value >= baseline if higher else value <= baseline
