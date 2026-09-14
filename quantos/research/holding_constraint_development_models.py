"""Immutable M1-25 Holding Constraint Development evaluation facts."""

from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonNegativeDecimal
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holding_constraint_development_protocol import (
    DEVELOPMENT_SNAPSHOT_HASH,
    VALIDATION_SNAPSHOT_HASH,
)

EVALUATION_VERSION: Literal[1] = 1
EVALUATION_NAMESPACE = UUID("c93ea3de-6f93-4f95-a2ca-b41265e50a82")
InstrumentSymbol = Literal["SPY", "QQQ", "IWM"]
CandidateNumber = Literal[0, 2, 3]
SelectedCandidate = Literal[2, 3, "NONE"]
SupportDecision = Literal[
    "MECHANISM_DIRECTION_SUPPORTED",
    "MECHANISM_DIRECTION_NOT_SUPPORTED",
    "MECHANISM_IMPLEMENTATION_ANOMALY",
]


class HoldingConstraintDevelopmentAccessGuard:
    """Permit only the preregistered Development identity and interval."""

    @staticmethod
    def require_access(*, snapshot_hash: str, start: date, end_exclusive: date) -> None:
        if snapshot_hash == VALIDATION_SNAPSHOT_HASH:
            raise ResearchProtocolError(
                "Holding Constraint Validation remains unexecuted."
            )
        if snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH:
            raise ResearchProtocolError(
                "Only the frozen Holding Constraint Development Snapshot is allowed."
            )
        if (start, end_exclusive) != (date(2010, 1, 1), date(2018, 1, 1)):
            raise ResearchProtocolError(
                "Holding Constraint Development interval differs from protocol."
            )


class MechanismMetrics(DomainModel):
    short_cycle_count: int = Field(ge=0)
    short_cycle_ratio: NonNegativeDecimal
    round_trip_count: int = Field(ge=0)
    average_holding_duration: NonNegativeDecimal
    turnover: NonNegativeDecimal
    execution_cost: NonNegativeDecimal
    raw_regime_transition_count: int = Field(ge=0)
    eligible_position_transition_count: int = Field(ge=0)
    time_invested: NonNegativeDecimal
    average_capital_deployed: NonNegativeDecimal
    suppressed_exit_count: int = Field(ge=0)


class EconomicMetrics(DomainModel):
    total_return: Decimal
    cagr: Decimal | None
    max_drawdown: Decimal
    annualized_volatility: NonNegativeDecimal | None
    sharpe_ratio: Decimal | None
    dividend_income: NonNegativeDecimal
    ending_equity: NonNegativeDecimal


class StrategyRunFacts(DomainModel):
    instrument: InstrumentSymbol
    exchange: Literal["ARCX", "XNAS"]
    candidate: CandidateNumber
    candidate_parameter_hash: Sha256Hex
    runtime_parameter_hash: Sha256Hex
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    mechanism: MechanismMetrics
    economic: EconomicMetrics

    @model_validator(mode="after")
    def validate_baseline_suppression(self) -> Self:
        if self.candidate == 0 and self.mechanism.suppressed_exit_count != 0:
            raise ValueError("Candidate 0 cannot suppress an exit.")
        return self


class BenchmarkRunFacts(DomainModel):
    instrument: InstrumentSymbol
    exchange: Literal["ARCX", "XNAS"]
    runtime_parameter_hash: Sha256Hex
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    economic: EconomicMetrics


class ResultDelta(DomainModel):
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


class CandidateComparison(DomainModel):
    instrument: InstrumentSymbol
    candidate: Literal[2, 3]
    delta: ResultDelta
    short_cycle_count_non_increase: bool
    short_cycle_ratio_non_increase: bool
    turnover_non_increase: bool
    execution_cost_non_increase: bool
    average_holding_duration_non_decrease: bool
    average_holding_duration_anomaly: bool
    support: SupportDecision

    @model_validator(mode="after")
    def validate_decision(self) -> Self:
        criteria = (
            self.short_cycle_count_non_increase,
            self.short_cycle_ratio_non_increase,
            self.turnover_non_increase,
            self.execution_cost_non_increase,
            self.average_holding_duration_non_decrease,
        )
        expected: SupportDecision
        if self.average_holding_duration_anomaly:
            expected = "MECHANISM_IMPLEMENTATION_ANOMALY"
        elif all(criteria):
            expected = "MECHANISM_DIRECTION_SUPPORTED"
        else:
            expected = "MECHANISM_DIRECTION_NOT_SUPPORTED"
        if self.support != expected:
            raise ValueError("Candidate support decision is inconsistent.")
        return self


class RawTransitionIdentity(DomainModel):
    instrument: InstrumentSymbol
    candidate_0: int = Field(ge=0)
    candidate_2: int = Field(ge=0)
    candidate_3: int = Field(ge=0)
    invariant: bool

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        expected = self.candidate_0 == self.candidate_2 == self.candidate_3
        if self.invariant != expected:
            raise ValueError("Raw transition identity decision is inconsistent.")
        return self


class CandidateSelection(DomainModel):
    candidate: Literal[2, 3]
    supported_instruments: tuple[InstrumentSymbol, ...]
    supported_count: int = Field(ge=0, le=3)
    multi_instrument_criterion: bool

    @model_validator(mode="after")
    def validate_count(self) -> Self:
        if self.supported_count != len(self.supported_instruments):
            raise ValueError("Supported instrument count is inconsistent.")
        if self.multi_instrument_criterion != (self.supported_count >= 2):
            raise ValueError("Multi-instrument criterion is inconsistent.")
        return self


class HoldingConstraintDevelopmentEvaluation(DomainModel):
    evaluation_version: Literal[1] = EVALUATION_VERSION
    evaluation_id: UUID
    hypothesis_1_closure_hash: Sha256Hex
    readiness_hash: Sha256Hex
    development_protocol_hash: Sha256Hex
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    development_snapshot_hash: Sha256Hex
    strategy_version_id: UUID
    strategy_version_status: Literal["TESTING"]
    candidate_parameter_hashes: tuple[Sha256Hex, Sha256Hex, Sha256Hex]
    universe: tuple[InstrumentSymbol, InstrumentSymbol, InstrumentSymbol]
    formal_strategy_runs: tuple[StrategyRunFacts, ...]
    formal_benchmark_runs: tuple[BenchmarkRunFacts, ...]
    replay_strategy_runs: tuple[StrategyRunFacts, ...]
    replay_benchmark_runs: tuple[BenchmarkRunFacts, ...]
    baseline_identity_verified: tuple[
        InstrumentSymbol, InstrumentSymbol, InstrumentSymbol
    ]
    raw_transition_identity: tuple[
        RawTransitionIdentity, RawTransitionIdentity, RawTransitionIdentity
    ]
    comparisons: tuple[CandidateComparison, ...]
    candidate_decisions: tuple[CandidateSelection, CandidateSelection]
    anomaly_state: Literal["NO_IMPLEMENTATION_ANOMALY"]
    selected_candidate: SelectedCandidate
    selection_rationale: str = Field(min_length=1)
    cross_hypothesis_contamination_disclosure: tuple[str, ...] = Field(min_length=1)
    development_state: Literal["OBSERVED_FOR_HOLDING_CONSTRAINT_DEVELOPMENT"]
    logical_observations: Literal[1]
    validation_state: Literal["NOT_EXECUTED_FOR_HOLDING_CONSTRAINT"]
    validation_strategy_runs: Literal[0]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    provider_calls: Literal[0]
    code_provenance: str = Field(min_length=1)
    evaluation_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        expected_matrix = tuple(
            (instrument, candidate)
            for instrument in ("SPY", "QQQ", "IWM")
            for candidate in (0, 2, 3)
        )
        actual_matrix = tuple(
            (item.instrument, item.candidate) for item in self.formal_strategy_runs
        )
        if actual_matrix != expected_matrix:
            raise ValueError("Formal Holding Constraint matrix is not exact.")
        if tuple(item.instrument for item in self.formal_benchmark_runs) != (
            "SPY",
            "QQQ",
            "IWM",
        ):
            raise ValueError("Formal benchmark matrix is not exact.")
        if self.formal_strategy_runs != self.replay_strategy_runs:
            raise ValueError("Strategy replay facts differ from formal facts.")
        if self.formal_benchmark_runs != self.replay_benchmark_runs:
            raise ValueError("Benchmark replay facts differ from formal facts.")
        if self.baseline_identity_verified != ("SPY", "QQQ", "IWM"):
            raise ValueError("Candidate 0 baseline identity is incomplete.")
        if tuple(item.instrument for item in self.raw_transition_identity) != (
            "SPY",
            "QQQ",
            "IWM",
        ) or not all(item.invariant for item in self.raw_transition_identity):
            raise ValueError("Raw regime transition invariance failed.")
        if any(item.average_holding_duration_anomaly for item in self.comparisons):
            raise ValueError("Holding duration implementation anomaly exists.")
        if self.selected_candidate != select_candidate(self.candidate_decisions):
            raise ValueError("Selected candidate violates preregistered rules.")
        expected_hash = compute_evaluation_hash(self)
        if self.evaluation_hash != expected_hash:
            raise ValueError("Holding Constraint evaluation hash is inconsistent.")
        if self.evaluation_id != uuid5(EVALUATION_NAMESPACE, expected_hash):
            raise ValueError("Holding Constraint evaluation ID is inconsistent.")
        return self


def compare_candidate(
    baseline: StrategyRunFacts, candidate: StrategyRunFacts
) -> CandidateComparison:
    if baseline.instrument != candidate.instrument or baseline.candidate != 0:
        raise ValueError("Comparison requires its same-instrument Candidate 0.")
    if candidate.candidate not in (2, 3):
        raise ValueError("Only Candidates 2 and 3 participate in selection.")
    baseline_m = baseline.mechanism
    candidate_m = candidate.mechanism
    count_ok = candidate_m.short_cycle_count <= baseline_m.short_cycle_count
    ratio_ok = candidate_m.short_cycle_ratio <= baseline_m.short_cycle_ratio
    turnover_ok = candidate_m.turnover <= baseline_m.turnover
    cost_ok = candidate_m.execution_cost <= baseline_m.execution_cost
    duration_ok = (
        candidate_m.average_holding_duration >= baseline_m.average_holding_duration
    )
    anomaly = not duration_ok
    supported = all((count_ok, ratio_ok, turnover_ok, cost_ok, duration_ok))
    decision: SupportDecision = (
        "MECHANISM_IMPLEMENTATION_ANOMALY"
        if anomaly
        else (
            "MECHANISM_DIRECTION_SUPPORTED"
            if supported
            else "MECHANISM_DIRECTION_NOT_SUPPORTED"
        )
    )
    return CandidateComparison(
        instrument=candidate.instrument,
        candidate=candidate.candidate,
        delta=ResultDelta(
            short_cycle_count=(
                candidate_m.short_cycle_count - baseline_m.short_cycle_count
            ),
            short_cycle_ratio=(
                candidate_m.short_cycle_ratio - baseline_m.short_cycle_ratio
            ),
            round_trip_count=(
                candidate_m.round_trip_count - baseline_m.round_trip_count
            ),
            average_holding_duration=(
                candidate_m.average_holding_duration
                - baseline_m.average_holding_duration
            ),
            turnover=candidate_m.turnover - baseline_m.turnover,
            execution_cost=candidate_m.execution_cost - baseline_m.execution_cost,
            eligible_position_transition_count=(
                candidate_m.eligible_position_transition_count
                - baseline_m.eligible_position_transition_count
            ),
            suppressed_exit_count=(
                candidate_m.suppressed_exit_count - baseline_m.suppressed_exit_count
            ),
            time_invested=candidate_m.time_invested - baseline_m.time_invested,
            average_capital_deployed=(
                candidate_m.average_capital_deployed
                - baseline_m.average_capital_deployed
            ),
            total_return=(
                candidate.economic.total_return - baseline.economic.total_return
            ),
            cagr=_optional_delta(candidate.economic.cagr, baseline.economic.cagr),
            max_drawdown=(
                candidate.economic.max_drawdown - baseline.economic.max_drawdown
            ),
            annualized_volatility=_optional_delta(
                candidate.economic.annualized_volatility,
                baseline.economic.annualized_volatility,
            ),
            sharpe_ratio=_optional_delta(
                candidate.economic.sharpe_ratio, baseline.economic.sharpe_ratio
            ),
            dividend_income=(
                candidate.economic.dividend_income - baseline.economic.dividend_income
            ),
        ),
        short_cycle_count_non_increase=count_ok,
        short_cycle_ratio_non_increase=ratio_ok,
        turnover_non_increase=turnover_ok,
        execution_cost_non_increase=cost_ok,
        average_holding_duration_non_decrease=duration_ok,
        average_holding_duration_anomaly=anomaly,
        support=decision,
    )


def summarize_candidate(
    candidate: Literal[2, 3], comparisons: tuple[CandidateComparison, ...]
) -> CandidateSelection:
    matching = tuple(item for item in comparisons if item.candidate == candidate)
    if tuple(item.instrument for item in matching) != ("SPY", "QQQ", "IWM"):
        raise ValueError("Candidate comparison universe is incomplete.")
    if any(item.average_holding_duration_anomaly for item in matching):
        raise ValueError("Candidate selection is blocked by an implementation anomaly.")
    supported = tuple(
        item.instrument
        for item in matching
        if item.support == "MECHANISM_DIRECTION_SUPPORTED"
    )
    return CandidateSelection(
        candidate=candidate,
        supported_instruments=supported,
        supported_count=len(supported),
        multi_instrument_criterion=len(supported) >= 2,
    )


def select_candidate(
    decisions: tuple[CandidateSelection, CandidateSelection],
) -> SelectedCandidate:
    by_candidate = {item.candidate: item for item in decisions}
    if set(by_candidate) != {2, 3}:
        raise ValueError("Selection requires exactly Candidates 2 and 3.")
    if by_candidate[2].multi_instrument_criterion:
        return 2
    if by_candidate[3].multi_instrument_criterion:
        return 3
    return "NONE"


def evaluation_document(
    evaluation: HoldingConstraintDevelopmentEvaluation,
) -> dict[str, object]:
    return evaluation.model_dump(
        mode="json", exclude={"evaluation_id", "evaluation_hash"}
    )


def compute_evaluation_hash(
    evaluation: HoldingConstraintDevelopmentEvaluation,
) -> str:
    return hashlib.sha256(
        canonical_json_bytes(evaluation_document(evaluation))
    ).hexdigest()


def finalize_evaluation(
    values: dict[str, object],
) -> HoldingConstraintDevelopmentEvaluation:
    provisional = HoldingConstraintDevelopmentEvaluation.model_construct(
        **cast(Any, values),
        evaluation_id=UUID(int=0),
        evaluation_hash="0" * 64,
    )
    evaluation_hash = compute_evaluation_hash(provisional)
    return HoldingConstraintDevelopmentEvaluation.model_validate(
        {
            **values,
            "evaluation_id": uuid5(EVALUATION_NAMESPACE, evaluation_hash),
            "evaluation_hash": evaluation_hash,
        }
    )


def _optional_delta(value: Decimal | None, baseline: Decimal | None) -> Decimal | None:
    if value is None or baseline is None:
        return None
    return value - baseline
