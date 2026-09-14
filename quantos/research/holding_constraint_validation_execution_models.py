"""Immutable M1-27 sealed Holding Constraint Validation execution facts."""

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
    VALIDATION_SNAPSHOT_HASH,
    VALIDATION_UNIVERSE,
    ValidationInstrument,
)

HOLDING_CONSTRAINT_VALIDATION_EVALUATION_VERSION: Literal[1] = 1
HOLDING_CONSTRAINT_VALIDATION_REPLAY_VERSION: Literal[1] = 1
HOLDING_CONSTRAINT_VALIDATION_OBSERVATION_VERSION: Literal[1] = 1
HOLDING_CONSTRAINT_VALIDATION_ATTEMPT_VERSION: Literal[1] = 1
EVALUATION_NAMESPACE = UUID("3809cd0c-d396-4e1a-8a06-5780e95562f5")
OBSERVATION_NAMESPACE = UUID("985c23c1-d498-46ca-bba5-6d6d420922de")

InstrumentSymbol = Literal["SPY", "QQQ", "IWM"]
Exchange = Literal["ARCX", "XNAS"]
ValidationRole = Literal[
    "SELECTED_VALIDATION_CANDIDATE", "FIXED_BASELINE_COMPARATOR"
]
InstrumentDecision = Literal[
    "VALIDATION_MECHANISM_DIRECTION_SUPPORTED",
    "VALIDATION_MECHANISM_DIRECTION_NOT_SUPPORTED",
    "MECHANISM_IMPLEMENTATION_ANOMALY",
]
FinalDecision = Literal[
    "MECHANISM_CONFIRMED",
    "MECHANISM_NOT_CONFIRMED",
    "VALIDATION_BLOCKED_BY_IMPLEMENTATION_ANOMALY",
]


class HoldingValidationStrategyRunFacts(DomainModel):
    instrument: InstrumentSymbol
    exchange: Exchange
    role: ValidationRole
    minimum_holding_bars: Literal[0, 2]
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
            if self.role == "SELECTED_VALIDATION_CANDIDATE"
            else (0, COMPARATOR_PARAMETER_HASH)
        )
        if (self.minimum_holding_bars, self.parameter_hash) != expected:
            raise ValueError("Holding Validation role, parameter, and hash differ.")
        if (
            self.role == "FIXED_BASELINE_COMPARATOR"
            and self.mechanism.suppressed_exit_count != 0
        ):
            raise ValueError("Comparator 0 cannot suppress an exit.")
        return self


class HoldingValidationBenchmarkRunFacts(DomainModel):
    instrument: InstrumentSymbol
    exchange: Exchange
    runtime_parameter_hash: Sha256Hex
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    economic: EconomicMetrics


class HoldingValidationMechanismDelta(DomainModel):
    short_cycle_count: int
    short_cycle_ratio: Decimal
    round_trip_count: int
    average_holding_duration: Decimal
    turnover: Decimal
    execution_cost: Decimal
    eligible_position_transition_count: int
    suppressed_exit_count: int
    time_invested: Decimal
    average_capital_deployed: Decimal
    total_return: Decimal
    cagr: Decimal | None
    max_drawdown: Decimal
    annualized_volatility: Decimal | None
    sharpe_ratio: Decimal | None
    dividend_income: Decimal
    ending_equity: Decimal


class HoldingValidationInstrumentSupport(DomainModel):
    instrument: InstrumentSymbol
    raw_transition_equal: bool
    short_cycle_count_nonincrease: bool
    short_cycle_ratio_nonincrease: bool
    turnover_nonincrease: bool
    execution_cost_nonincrease: bool
    average_holding_duration_nondecrease: bool
    anomaly: Literal["NONE", "MECHANISM_IMPLEMENTATION_ANOMALY"]
    supported: bool
    decision: InstrumentDecision
    delta: HoldingValidationMechanismDelta

    @model_validator(mode="after")
    def validate_support(self) -> Self:
        anomalous = not (
            self.raw_transition_equal
            and self.average_holding_duration_nondecrease
        )
        expected_anomaly = (
            "MECHANISM_IMPLEMENTATION_ANOMALY" if anomalous else "NONE"
        )
        criteria = (
            self.short_cycle_count_nonincrease,
            self.short_cycle_ratio_nonincrease,
            self.turnover_nonincrease,
            self.execution_cost_nonincrease,
            self.average_holding_duration_nondecrease,
        )
        expected_supported = not anomalous and all(criteria)
        expected_decision: InstrumentDecision = (
            "MECHANISM_IMPLEMENTATION_ANOMALY"
            if anomalous
            else (
                "VALIDATION_MECHANISM_DIRECTION_SUPPORTED"
                if expected_supported
                else "VALIDATION_MECHANISM_DIRECTION_NOT_SUPPORTED"
            )
        )
        if (
            self.anomaly != expected_anomaly
            or self.supported != expected_supported
            or self.decision != expected_decision
        ):
            raise ValueError("Holding Validation support decision is inconsistent.")
        return self


def compare_holding_validation_runs(
    *,
    selected: HoldingValidationStrategyRunFacts,
    comparator: HoldingValidationStrategyRunFacts,
) -> HoldingValidationInstrumentSupport:
    if (
        selected.instrument != comparator.instrument
        or selected.exchange != comparator.exchange
        or selected.role != "SELECTED_VALIDATION_CANDIDATE"
        or comparator.role != "FIXED_BASELINE_COMPARATOR"
    ):
        raise ValueError("Validation comparison requires same-instrument fixed roles.")
    selected_m = selected.mechanism
    comparator_m = comparator.mechanism
    raw_equal = (
        selected_m.raw_regime_transition_count
        == comparator_m.raw_regime_transition_count
    )
    average_ok = (
        selected_m.average_holding_duration
        >= comparator_m.average_holding_duration
    )
    anomalous = not (raw_equal and average_ok)
    checks = (
        selected_m.short_cycle_count <= comparator_m.short_cycle_count,
        selected_m.short_cycle_ratio <= comparator_m.short_cycle_ratio,
        selected_m.turnover <= comparator_m.turnover,
        selected_m.execution_cost <= comparator_m.execution_cost,
        average_ok,
    )
    supported = not anomalous and all(checks)
    return HoldingValidationInstrumentSupport(
        instrument=selected.instrument,
        raw_transition_equal=raw_equal,
        short_cycle_count_nonincrease=checks[0],
        short_cycle_ratio_nonincrease=checks[1],
        turnover_nonincrease=checks[2],
        execution_cost_nonincrease=checks[3],
        average_holding_duration_nondecrease=checks[4],
        anomaly=("MECHANISM_IMPLEMENTATION_ANOMALY" if anomalous else "NONE"),
        supported=supported,
        decision=(
            "MECHANISM_IMPLEMENTATION_ANOMALY"
            if anomalous
            else (
                "VALIDATION_MECHANISM_DIRECTION_SUPPORTED"
                if supported
                else "VALIDATION_MECHANISM_DIRECTION_NOT_SUPPORTED"
            )
        ),
        delta=HoldingValidationMechanismDelta(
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
            eligible_position_transition_count=(
                selected_m.eligible_position_transition_count
                - comparator_m.eligible_position_transition_count
            ),
            suppressed_exit_count=(
                selected_m.suppressed_exit_count
                - comparator_m.suppressed_exit_count
            ),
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


class HoldingConstraintValidationEvaluation(DomainModel):
    evaluation_version: Literal[1] = HOLDING_CONSTRAINT_VALIDATION_EVALUATION_VERSION
    evaluation_id: UUID
    hypothesis_hash: Sha256Hex
    readiness_hash: Sha256Hex
    development_protocol_hash: Sha256Hex
    development_evaluation_hash: Sha256Hex
    validation_protocol_hash: Sha256Hex
    validation_seal_hash: Sha256Hex
    authorization_hash: Sha256Hex
    validation_snapshot_hash: Sha256Hex
    strategy_version_id: UUID
    selected_parameter_hash: Sha256Hex
    comparator_parameter_hash: Sha256Hex
    candidate_3_parameter_hash: Sha256Hex
    universe: tuple[ValidationInstrument, ValidationInstrument, ValidationInstrument]
    evaluation_start: UtcDateTime
    evaluation_end: UtcDateTime
    formal_selected_runs: tuple[
        HoldingValidationStrategyRunFacts,
        HoldingValidationStrategyRunFacts,
        HoldingValidationStrategyRunFacts,
    ]
    formal_comparator_runs: tuple[
        HoldingValidationStrategyRunFacts,
        HoldingValidationStrategyRunFacts,
        HoldingValidationStrategyRunFacts,
    ]
    formal_benchmark_runs: tuple[
        HoldingValidationBenchmarkRunFacts,
        HoldingValidationBenchmarkRunFacts,
        HoldingValidationBenchmarkRunFacts,
    ]
    instrument_support: tuple[
        HoldingValidationInstrumentSupport,
        HoldingValidationInstrumentSupport,
        HoldingValidationInstrumentSupport,
    ]
    supported_count: int = Field(ge=0, le=3)
    implementation_anomaly_state: Literal[
        "NO_IMPLEMENTATION_ANOMALY", "MECHANISM_IMPLEMENTATION_ANOMALY"
    ]
    holding_gate_activation_state: Literal[
        "OBSERVED_HOLDING_GATE_ACTIVATION",
        "NO_OBSERVED_HOLDING_GATE_ACTIVATION",
    ]
    final_validation_decision: FinalDecision
    economic_evidence_state: Literal["DESCRIPTIVE_ONLY"]
    cross_hypothesis_disclosure: tuple[str, ...] = Field(min_length=3)
    candidate_3_formal_runs: Literal[0]
    candidate_3_replay_runs: Literal[0]
    candidate_3_untouched: Literal[True]
    signal_persistence_runs: Literal[0]
    signal_persistence_untouched: Literal[True]
    validation_observation_state: Literal[
        "OBSERVED_FOR_HOLDING_CONSTRAINT_VALIDATION"
    ]
    logical_validation_observations: Literal[1]
    provider_calls: Literal[0]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    code_provenance: str = Field(min_length=1)
    evaluation_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        symbols = ("SPY", "QQQ", "IWM")
        exact = (
            self.hypothesis_hash == HYPOTHESIS_HASH
            and self.readiness_hash == READINESS_HASH
            and self.development_protocol_hash == DEVELOPMENT_PROTOCOL_HASH
            and self.development_evaluation_hash == DEVELOPMENT_EVALUATION_HASH
            and self.validation_snapshot_hash == VALIDATION_SNAPSHOT_HASH
            and self.strategy_version_id == STRATEGY_VERSION_ID
            and self.selected_parameter_hash == SELECTED_PARAMETER_HASH
            and self.comparator_parameter_hash == COMPARATOR_PARAMETER_HASH
            and self.candidate_3_parameter_hash == CANDIDATE_3_PARAMETER_HASH
            and self.universe == VALIDATION_UNIVERSE
            and self.evaluation_start
            == datetime(2018, 1, 1, tzinfo=timezone.utc)
            and self.evaluation_end
            == datetime(2022, 1, 1, tzinfo=timezone.utc)
            and tuple(item.instrument for item in self.formal_selected_runs)
            == symbols
            and tuple(item.instrument for item in self.formal_comparator_runs)
            == symbols
            and tuple(item.instrument for item in self.formal_benchmark_runs)
            == symbols
            and tuple(item.instrument for item in self.instrument_support) == symbols
            and all(
                item.role == "SELECTED_VALIDATION_CANDIDATE"
                for item in self.formal_selected_runs
            )
            and all(
                item.role == "FIXED_BASELINE_COMPARATOR"
                for item in self.formal_comparator_runs
            )
        )
        anomalies = any(item.anomaly != "NONE" for item in self.instrument_support)
        supported = sum(item.supported for item in self.instrument_support)
        expected_decision: FinalDecision = (
            "VALIDATION_BLOCKED_BY_IMPLEMENTATION_ANOMALY"
            if anomalies
            else (
                "MECHANISM_CONFIRMED"
                if supported >= 2
                else "MECHANISM_NOT_CONFIRMED"
            )
        )
        activation = any(
            item.mechanism.suppressed_exit_count > 0
            for item in self.formal_selected_runs
        )
        if (
            not exact
            or self.supported_count != supported
            or self.implementation_anomaly_state
            != (
                "MECHANISM_IMPLEMENTATION_ANOMALY"
                if anomalies
                else "NO_IMPLEMENTATION_ANOMALY"
            )
            or self.holding_gate_activation_state
            != (
                "OBSERVED_HOLDING_GATE_ACTIVATION"
                if activation
                else "NO_OBSERVED_HOLDING_GATE_ACTIVATION"
            )
            or self.final_validation_decision != expected_decision
        ):
            raise ValueError("Holding Validation evaluation is inconsistent.")
        expected_hash = compute_holding_validation_evaluation_hash(self)
        if self.evaluation_hash != expected_hash:
            raise ValueError("Holding Validation evaluation hash is inconsistent.")
        if self.evaluation_id != uuid5(EVALUATION_NAMESPACE, expected_hash):
            raise ValueError("Holding Validation evaluation ID is inconsistent.")
        return self


def evaluation_document(
    value: HoldingConstraintValidationEvaluation,
) -> dict[str, object]:
    return value.model_dump(mode="json", exclude={"evaluation_id", "evaluation_hash"})


def compute_holding_validation_evaluation_hash(
    value: HoldingConstraintValidationEvaluation,
) -> str:
    return _sha256(evaluation_document(value))


def finalize_holding_validation_evaluation(
    values: dict[str, object],
) -> HoldingConstraintValidationEvaluation:
    provisional = HoldingConstraintValidationEvaluation.model_construct(
        **cast(Any, values), evaluation_id=UUID(int=0), evaluation_hash="0" * 64
    )
    value_hash = compute_holding_validation_evaluation_hash(provisional)
    return HoldingConstraintValidationEvaluation.model_validate(
        {
            **values,
            "evaluation_id": uuid5(EVALUATION_NAMESPACE, value_hash),
            "evaluation_hash": value_hash,
        }
    )


class HoldingValidationEvaluationAttempt(DomainModel):
    attempt_version: Literal[1] = HOLDING_CONSTRAINT_VALIDATION_ATTEMPT_VERSION
    attempt_id: UUID = Field(default_factory=uuid4)
    started_at: UtcDateTime
    authorization_hash: Sha256Hex
    validation_protocol_hash: Sha256Hex
    validation_seal_hash: Sha256Hex
    validation_snapshot_hash: Sha256Hex
    state: Literal["HOLDING_CONSTRAINT_VALIDATION_EVALUATION_ATTEMPTED"]
    fail_closed_observation_rule: Literal[
        "must never revert to unopened after possible first Bar consumption"
    ]


class HoldingValidationObservationRecord(DomainModel):
    observation_version: Literal[1] = HOLDING_CONSTRAINT_VALIDATION_OBSERVATION_VERSION
    observation_id: UUID
    observed_at: UtcDateTime
    evaluation_hash: Sha256Hex
    authorization_hash: Sha256Hex
    validation_snapshot_hash: Sha256Hex
    state: Literal["OBSERVED_FOR_HOLDING_CONSTRAINT_VALIDATION"]
    logical_observation_count: Literal[1]
    observation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        evaluation: HoldingConstraintValidationEvaluation,
        *,
        observed_at: datetime,
    ) -> HoldingValidationObservationRecord:
        values: dict[str, object] = {
            "observation_version": 1,
            "observed_at": observed_at,
            "evaluation_hash": evaluation.evaluation_hash,
            "authorization_hash": evaluation.authorization_hash,
            "validation_snapshot_hash": evaluation.validation_snapshot_hash,
            "state": "OBSERVED_FOR_HOLDING_CONSTRAINT_VALIDATION",
            "logical_observation_count": 1,
        }
        provisional = cls.model_construct(
            **cast(Any, values), observation_id=UUID(int=0), observation_hash="0" * 64
        )
        observation_hash = compute_holding_observation_hash(provisional)
        return cls.model_validate(
            {
                **values,
                "observation_id": uuid5(OBSERVATION_NAMESPACE, observation_hash),
                "observation_hash": observation_hash,
            }
        )

    @model_validator(mode="after")
    def validate_observation(self) -> Self:
        expected = compute_holding_observation_hash(self)
        if (
            self.observation_hash != expected
            or self.observation_id != uuid5(OBSERVATION_NAMESPACE, expected)
        ):
            raise ValueError("Holding Validation observation identity differs.")
        return self


def compute_holding_observation_hash(value: HoldingValidationObservationRecord) -> str:
    return _sha256(
        value.model_dump(
            mode="json",
            exclude={"observation_id", "observed_at", "observation_hash"},
        )
    )


class HoldingConstraintValidationReplay(DomainModel):
    replay_version: Literal[1] = HOLDING_CONSTRAINT_VALIDATION_REPLAY_VERSION
    formal_evaluation_hash: Sha256Hex
    replayed_evaluation_hash: Sha256Hex
    replay_selected_runs: tuple[
        HoldingValidationStrategyRunFacts,
        HoldingValidationStrategyRunFacts,
        HoldingValidationStrategyRunFacts,
    ]
    replay_comparator_runs: tuple[
        HoldingValidationStrategyRunFacts,
        HoldingValidationStrategyRunFacts,
        HoldingValidationStrategyRunFacts,
    ]
    replay_benchmark_runs: tuple[
        HoldingValidationBenchmarkRunFacts,
        HoldingValidationBenchmarkRunFacts,
        HoldingValidationBenchmarkRunFacts,
    ]
    instrument_support: tuple[
        HoldingValidationInstrumentSupport,
        HoldingValidationInstrumentSupport,
        HoldingValidationInstrumentSupport,
    ]
    implementation_anomaly_state: Literal[
        "NO_IMPLEMENTATION_ANOMALY", "MECHANISM_IMPLEMENTATION_ANOMALY"
    ]
    final_validation_decision: FinalDecision
    logical_observation_delta: Literal[0]
    candidate_3_runs: Literal[0]
    signal_persistence_runs: Literal[0]
    replay_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_replay(self) -> Self:
        if (
            self.formal_evaluation_hash != self.replayed_evaluation_hash
            or self.replay_hash != compute_holding_validation_replay_hash(self)
        ):
            raise ValueError("Holding Validation replay differs from formal facts.")
        return self


def compute_holding_validation_replay_hash(
    value: HoldingConstraintValidationReplay,
) -> str:
    return _sha256(value.model_dump(mode="json", exclude={"replay_hash"}))


def finalize_holding_validation_replay(
    values: dict[str, object],
) -> HoldingConstraintValidationReplay:
    provisional = HoldingConstraintValidationReplay.model_construct(
        **cast(Any, values), replay_hash="0" * 64
    )
    return HoldingConstraintValidationReplay.model_validate(
        {**values, "replay_hash": compute_holding_validation_replay_hash(provisional)}
    )


def _optional_delta(value: Decimal | None, baseline: Decimal | None) -> Decimal | None:
    if value is None or baseline is None:
        return None
    return value - baseline


def _sha256(document: object) -> str:
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()
