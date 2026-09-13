"""Immutable M1-21 sealed Validation execution facts."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid4, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import UtcDateTime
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
    FOUNDATION_BINDING_HASH,
    HYPOTHESIS_HASH,
    SELECTED_PARAMETER_HASH,
    STRATEGY_VERSION_ID,
    VALIDATION_SNAPSHOT_HASH,
    VALIDATION_UNIVERSE,
    ValidationInstrument,
)

VALIDATION_EVALUATION_VERSION: Literal[1] = 1
VALIDATION_REPLAY_VERSION: Literal[1] = 1
VALIDATION_OBSERVATION_VERSION: Literal[1] = 1
VALIDATION_ATTEMPT_VERSION: Literal[1] = 1
EVALUATION_NAMESPACE = UUID("a9436bd1-446a-4b9f-be9c-c2c7a873b095")
OBSERVATION_NAMESPACE = UUID("b622cf82-733d-4836-86e6-f4a16bdc4135")
InstrumentSymbol = Literal["SPY", "QQQ", "IWM"]
Exchange = Literal["ARCX", "XNAS"]
ValidationRole = Literal["SELECTED_CANDIDATE", "FIXED_BASELINE_COMPARATOR"]
MechanismDecision = Literal["MECHANISM_CONFIRMED", "MECHANISM_NOT_CONFIRMED"]
InstrumentDecision = Literal[
    "VALIDATION_MECHANISM_DIRECTION_SUPPORTED",
    "VALIDATION_MECHANISM_DIRECTION_NOT_SUPPORTED",
]


class ValidationStrategyRunFacts(DomainModel):
    instrument: InstrumentSymbol
    exchange: Exchange
    role: ValidationRole
    confirmation_bars: Literal[1, 2]
    parameter_hash: Sha256Hex
    runtime_parameter_hash: Sha256Hex
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    mechanism: MechanismMetrics
    economic: EconomicMetrics

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        expected = (
            (2, SELECTED_PARAMETER_HASH)
            if self.role == "SELECTED_CANDIDATE"
            else (1, COMPARATOR_PARAMETER_HASH)
        )
        if (self.confirmation_bars, self.parameter_hash) != expected:
            raise ValueError("Validation role, parameter, and hash differ.")
        return self


class ValidationBenchmarkRunFacts(DomainModel):
    instrument: InstrumentSymbol
    exchange: Exchange
    runtime_parameter_hash: Sha256Hex
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    economic: EconomicMetrics


class ValidationMechanismDelta(DomainModel):
    regime_transitions: int
    short_cycle_count: int
    short_cycle_ratio: Decimal
    round_trip_count: int
    average_holding_duration: Decimal
    turnover: Decimal
    execution_cost: Decimal
    time_invested: Decimal
    average_capital_deployed: Decimal
    total_return: Decimal
    cagr: Decimal | None
    max_drawdown: Decimal
    annualized_volatility: Decimal | None
    sharpe_ratio: Decimal | None
    dividend_income: Decimal
    ending_equity: Decimal


class ValidationInstrumentSupport(DomainModel):
    instrument: InstrumentSymbol
    transitions_nonincrease: bool
    short_cycle_ratio_nonincrease: bool
    turnover_nonincrease: bool
    execution_cost_nonincrease: bool
    supported: bool
    decision: InstrumentDecision
    delta: ValidationMechanismDelta

    @model_validator(mode="after")
    def validate_support(self) -> Self:
        expected = all(
            (
                self.transitions_nonincrease,
                self.short_cycle_ratio_nonincrease,
                self.turnover_nonincrease,
                self.execution_cost_nonincrease,
            )
        )
        if self.supported != expected:
            raise ValueError("Per-instrument support booleans are inconsistent.")
        expected_decision = (
            "VALIDATION_MECHANISM_DIRECTION_SUPPORTED"
            if expected
            else "VALIDATION_MECHANISM_DIRECTION_NOT_SUPPORTED"
        )
        if self.decision != expected_decision:
            raise ValueError("Per-instrument mechanism decision is inconsistent.")
        return self


class SignalPersistenceValidationEvaluation(DomainModel):
    evaluation_version: Literal[1] = VALIDATION_EVALUATION_VERSION
    evaluation_id: UUID
    hypothesis_hash: Sha256Hex
    development_protocol_hash: Sha256Hex
    development_evaluation_hash: Sha256Hex
    validation_protocol_hash: Sha256Hex
    validation_seal_hash: Sha256Hex
    authorization_hash: Sha256Hex
    foundation_binding_hash: Sha256Hex
    validation_snapshot_hash: Sha256Hex
    strategy_version_id: UUID
    selected_parameter_hash: Sha256Hex
    comparator_parameter_hash: Sha256Hex
    candidate_3_parameter_hash: Sha256Hex
    universe: tuple[ValidationInstrument, ValidationInstrument, ValidationInstrument]
    evaluation_start: UtcDateTime
    evaluation_end: UtcDateTime
    formal_selected_runs: tuple[
        ValidationStrategyRunFacts,
        ValidationStrategyRunFacts,
        ValidationStrategyRunFacts,
    ]
    formal_comparator_runs: tuple[
        ValidationStrategyRunFacts,
        ValidationStrategyRunFacts,
        ValidationStrategyRunFacts,
    ]
    formal_benchmark_runs: tuple[
        ValidationBenchmarkRunFacts,
        ValidationBenchmarkRunFacts,
        ValidationBenchmarkRunFacts,
    ]
    instrument_support: tuple[
        ValidationInstrumentSupport,
        ValidationInstrumentSupport,
        ValidationInstrumentSupport,
    ]
    supported_count: int = Field(ge=0, le=3)
    final_mechanism_decision: MechanismDecision
    economic_evidence_state: Literal["DESCRIPTIVE_ONLY"]
    candidate_3_formal_runs: Literal[0]
    candidate_3_replay_runs: Literal[0]
    validation_observation_state: Literal[
        "OBSERVED_FOR_SIGNAL_PERSISTENCE_VALIDATION"
    ]
    logical_validation_observations: Literal[1]
    provider_calls: Literal[0]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    code_provenance: str = Field(min_length=1)
    evaluation_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        expected_symbols = ("SPY", "QQQ", "IWM")
        if (
            self.hypothesis_hash != HYPOTHESIS_HASH
            or self.development_protocol_hash != DEVELOPMENT_PROTOCOL_HASH
            or self.development_evaluation_hash != DEVELOPMENT_EVALUATION_HASH
            or self.foundation_binding_hash != FOUNDATION_BINDING_HASH
            or self.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
            or self.strategy_version_id != STRATEGY_VERSION_ID
            or self.selected_parameter_hash != SELECTED_PARAMETER_HASH
            or self.comparator_parameter_hash != COMPARATOR_PARAMETER_HASH
            or self.candidate_3_parameter_hash != CANDIDATE_3_PARAMETER_HASH
            or self.universe != VALIDATION_UNIVERSE
            or self.evaluation_start
            != datetime(2018, 1, 1, tzinfo=timezone.utc)
            or self.evaluation_end
            != datetime(2022, 1, 1, tzinfo=timezone.utc)
            or tuple(item.instrument for item in self.formal_selected_runs)
            != expected_symbols
            or tuple(item.instrument for item in self.formal_comparator_runs)
            != expected_symbols
            or tuple(item.instrument for item in self.formal_benchmark_runs)
            != expected_symbols
            or tuple(item.instrument for item in self.instrument_support)
            != expected_symbols
            or any(
                item.role != "SELECTED_CANDIDATE"
                for item in self.formal_selected_runs
            )
            or any(
                item.role != "FIXED_BASELINE_COMPARATOR"
                for item in self.formal_comparator_runs
            )
        ):
            raise ValueError("Formal Validation identity or matrix differs.")
        expected_support = sum(item.supported for item in self.instrument_support)
        expected_decision: MechanismDecision = (
            "MECHANISM_CONFIRMED"
            if expected_support >= 2
            else "MECHANISM_NOT_CONFIRMED"
        )
        if (
            self.supported_count != expected_support
            or self.final_mechanism_decision != expected_decision
        ):
            raise ValueError("Cross-instrument Validation decision is inconsistent.")
        expected_hash = compute_validation_evaluation_hash(self)
        if self.evaluation_hash != expected_hash:
            raise ValueError("Validation evaluation hash is inconsistent.")
        if self.evaluation_id != uuid5(EVALUATION_NAMESPACE, expected_hash):
            raise ValueError("Validation evaluation ID is inconsistent.")
        return self


def compare_validation_runs(
    *,
    selected: ValidationStrategyRunFacts,
    comparator: ValidationStrategyRunFacts,
) -> ValidationInstrumentSupport:
    if (
        selected.instrument != comparator.instrument
        or selected.exchange != comparator.exchange
        or selected.role != "SELECTED_CANDIDATE"
        or comparator.role != "FIXED_BASELINE_COMPARATOR"
    ):
        raise ValueError("Validation comparison requires same-instrument fixed roles.")
    selected_m = selected.mechanism
    comparator_m = comparator.mechanism
    checks = (
        selected_m.regime_transitions <= comparator_m.regime_transitions,
        selected_m.short_cycle_ratio <= comparator_m.short_cycle_ratio,
        selected_m.turnover <= comparator_m.turnover,
        selected_m.execution_cost <= comparator_m.execution_cost,
    )
    supported = all(checks)
    return ValidationInstrumentSupport(
        instrument=selected.instrument,
        transitions_nonincrease=checks[0],
        short_cycle_ratio_nonincrease=checks[1],
        turnover_nonincrease=checks[2],
        execution_cost_nonincrease=checks[3],
        supported=supported,
        decision=(
            "VALIDATION_MECHANISM_DIRECTION_SUPPORTED"
            if supported
            else "VALIDATION_MECHANISM_DIRECTION_NOT_SUPPORTED"
        ),
        delta=ValidationMechanismDelta(
            regime_transitions=(
                selected_m.regime_transitions - comparator_m.regime_transitions
            ),
            short_cycle_count=(
                selected_m.short_cycle_count - comparator_m.short_cycle_count
            ),
            short_cycle_ratio=(
                selected_m.short_cycle_ratio - comparator_m.short_cycle_ratio
            ),
            round_trip_count=(
                selected_m.round_trip_count - comparator_m.round_trip_count
            ),
            average_holding_duration=(
                selected_m.average_holding_duration
                - comparator_m.average_holding_duration
            ),
            turnover=selected_m.turnover - comparator_m.turnover,
            execution_cost=selected_m.execution_cost - comparator_m.execution_cost,
            time_invested=selected_m.time_invested - comparator_m.time_invested,
            average_capital_deployed=(
                selected_m.average_capital_deployed
                - comparator_m.average_capital_deployed
            ),
            total_return=(
                selected.economic.total_return - comparator.economic.total_return
            ),
            cagr=_optional_delta(selected.economic.cagr, comparator.economic.cagr),
            max_drawdown=(
                selected.economic.max_drawdown - comparator.economic.max_drawdown
            ),
            annualized_volatility=_optional_delta(
                selected.economic.annualized_volatility,
                comparator.economic.annualized_volatility,
            ),
            sharpe_ratio=_optional_delta(
                selected.economic.sharpe_ratio, comparator.economic.sharpe_ratio
            ),
            dividend_income=(
                selected.economic.dividend_income
                - comparator.economic.dividend_income
            ),
            ending_equity=(
                selected.economic.ending_equity - comparator.economic.ending_equity
            ),
        ),
    )


def evaluation_document(
    evaluation: SignalPersistenceValidationEvaluation,
) -> dict[str, object]:
    return evaluation.model_dump(
        mode="json", exclude={"evaluation_id", "evaluation_hash"}
    )


def compute_validation_evaluation_hash(
    evaluation: SignalPersistenceValidationEvaluation,
) -> str:
    return _sha256(evaluation_document(evaluation))


def finalize_validation_evaluation(
    values: dict[str, object],
) -> SignalPersistenceValidationEvaluation:
    provisional = SignalPersistenceValidationEvaluation.model_construct(
        **cast(Any, values), evaluation_id=UUID(int=0), evaluation_hash="0" * 64
    )
    evaluation_hash = compute_validation_evaluation_hash(provisional)
    return SignalPersistenceValidationEvaluation.model_validate(
        {
            **values,
            "evaluation_id": uuid5(EVALUATION_NAMESPACE, evaluation_hash),
            "evaluation_hash": evaluation_hash,
        }
    )


class ValidationEvaluationAttempt(DomainModel):
    attempt_version: Literal[1] = VALIDATION_ATTEMPT_VERSION
    attempt_id: UUID = Field(default_factory=uuid4)
    started_at: UtcDateTime
    authorization_hash: Sha256Hex
    validation_protocol_hash: Sha256Hex
    validation_seal_hash: Sha256Hex
    validation_snapshot_hash: Sha256Hex
    state: Literal["VALIDATION_EVALUATION_ATTEMPTED"]
    fail_closed_observation_rule: Literal[
        "must never revert to unopened after possible first Bar consumption"
    ]


class ValidationObservationRecord(DomainModel):
    observation_version: Literal[1] = VALIDATION_OBSERVATION_VERSION
    observation_id: UUID
    observed_at: UtcDateTime
    evaluation_hash: Sha256Hex
    authorization_hash: Sha256Hex
    validation_snapshot_hash: Sha256Hex
    state: Literal["OBSERVED_FOR_SIGNAL_PERSISTENCE_VALIDATION"]
    logical_observation_count: Literal[1]
    observation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        evaluation: SignalPersistenceValidationEvaluation,
        *,
        observed_at: datetime,
    ) -> ValidationObservationRecord:
        values: dict[str, object] = {
            "observation_version": 1,
            "observed_at": observed_at,
            "evaluation_hash": evaluation.evaluation_hash,
            "authorization_hash": evaluation.authorization_hash,
            "validation_snapshot_hash": evaluation.validation_snapshot_hash,
            "state": "OBSERVED_FOR_SIGNAL_PERSISTENCE_VALIDATION",
            "logical_observation_count": 1,
        }
        provisional = cls.model_construct(
            **cast(Any, values), observation_id=UUID(int=0), observation_hash="0" * 64
        )
        observation_hash = compute_observation_hash(provisional)
        return cls.model_validate(
            {
                **values,
                "observation_id": uuid5(OBSERVATION_NAMESPACE, observation_hash),
                "observation_hash": observation_hash,
            }
        )

    @model_validator(mode="after")
    def validate_observation(self) -> Self:
        expected = compute_observation_hash(self)
        if self.observation_hash != expected:
            raise ValueError("Validation observation hash is inconsistent.")
        if self.observation_id != uuid5(OBSERVATION_NAMESPACE, expected):
            raise ValueError("Validation observation ID is inconsistent.")
        return self


def compute_observation_hash(observation: ValidationObservationRecord) -> str:
    return _sha256(
        observation.model_dump(
            mode="json",
            exclude={"observation_id", "observed_at", "observation_hash"},
        )
    )


class SignalPersistenceValidationReplay(DomainModel):
    replay_version: Literal[1] = VALIDATION_REPLAY_VERSION
    formal_evaluation_hash: Sha256Hex
    replayed_evaluation_hash: Sha256Hex
    replay_selected_runs: tuple[
        ValidationStrategyRunFacts,
        ValidationStrategyRunFacts,
        ValidationStrategyRunFacts,
    ]
    replay_comparator_runs: tuple[
        ValidationStrategyRunFacts,
        ValidationStrategyRunFacts,
        ValidationStrategyRunFacts,
    ]
    replay_benchmark_runs: tuple[
        ValidationBenchmarkRunFacts,
        ValidationBenchmarkRunFacts,
        ValidationBenchmarkRunFacts,
    ]
    instrument_support: tuple[
        ValidationInstrumentSupport,
        ValidationInstrumentSupport,
        ValidationInstrumentSupport,
    ]
    final_mechanism_decision: MechanismDecision
    logical_observation_delta: Literal[0]
    candidate_3_runs: Literal[0]
    replay_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_replay(self) -> Self:
        if (
            self.formal_evaluation_hash != self.replayed_evaluation_hash
            or self.replay_hash != compute_validation_replay_hash(self)
        ):
            raise ValueError("Validation replay identity differs from formal facts.")
        return self


def compute_validation_replay_hash(replay: SignalPersistenceValidationReplay) -> str:
    return _sha256(replay.model_dump(mode="json", exclude={"replay_hash"}))


def finalize_validation_replay(
    values: dict[str, object],
) -> SignalPersistenceValidationReplay:
    provisional = SignalPersistenceValidationReplay.model_construct(
        **cast(Any, values), replay_hash="0" * 64
    )
    return SignalPersistenceValidationReplay.model_validate(
        {**values, "replay_hash": compute_validation_replay_hash(provisional)}
    )


def _optional_delta(value: Decimal | None, baseline: Decimal | None) -> Decimal | None:
    if value is None or baseline is None:
        return None
    return value - baseline


def _sha256(document: object) -> str:
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()
