"""Immutable M1-19 Development evaluation facts and selection rules."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonNegativeDecimal
from quantos.data.snapshot.hashing import canonical_json_bytes

EVALUATION_VERSION: Literal[1] = 1
EVALUATION_NAMESPACE = UUID("cf8515bd-e490-4250-a702-753037278997")
InstrumentSymbol = Literal["SPY", "QQQ", "IWM"]
CandidateNumber = Literal[1, 2, 3]
SelectedCandidate = Literal[2, 3, "NONE"]
SupportDecision = Literal[
    "MECHANISM_DIRECTION_SUPPORTED", "MECHANISM_DIRECTION_NOT_SUPPORTED"
]


class MechanismMetrics(DomainModel):
    regime_transitions: int = Field(ge=0)
    short_cycle_count: int = Field(ge=0)
    short_cycle_ratio: NonNegativeDecimal
    round_trip_count: int = Field(ge=0)
    average_holding_duration: NonNegativeDecimal
    turnover: NonNegativeDecimal
    execution_cost: NonNegativeDecimal
    time_invested: NonNegativeDecimal
    average_capital_deployed: NonNegativeDecimal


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


class BenchmarkRunFacts(DomainModel):
    instrument: InstrumentSymbol
    exchange: Literal["ARCX", "XNAS"]
    runtime_parameter_hash: Sha256Hex
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    economic: EconomicMetrics


class MechanismDelta(DomainModel):
    regime_transitions: int
    short_cycle_count: int
    short_cycle_ratio: Decimal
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


class CandidateComparison(DomainModel):
    instrument: InstrumentSymbol
    candidate: Literal[2, 3]
    delta: MechanismDelta
    support: SupportDecision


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


class SignalPersistenceDevelopmentEvaluation(DomainModel):
    evaluation_version: Literal[1] = EVALUATION_VERSION
    evaluation_id: UUID
    protocol_hash: Sha256Hex
    hypothesis_hash: Sha256Hex
    foundation_binding_hash: Sha256Hex
    development_snapshot_hash: Sha256Hex
    strategy_version_id: UUID
    candidate_parameter_hashes: tuple[Sha256Hex, Sha256Hex, Sha256Hex]
    universe: tuple[InstrumentSymbol, InstrumentSymbol, InstrumentSymbol]
    formal_strategy_runs: tuple[StrategyRunFacts, ...]
    formal_benchmark_runs: tuple[BenchmarkRunFacts, ...]
    replay_strategy_runs: tuple[StrategyRunFacts, ...]
    replay_benchmark_runs: tuple[BenchmarkRunFacts, ...]
    comparisons: tuple[CandidateComparison, ...]
    candidate_decisions: tuple[CandidateSelection, CandidateSelection]
    selected_candidate: SelectedCandidate
    selection_reason: str
    development_state: Literal[
        "OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT"
    ]
    validation_state: Literal["VALIDATION_RESERVED_UNOPENED"]
    validation_strategy_runs: Literal[0]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    provider_calls: Literal[0]
    code_provenance: str
    evaluation_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        expected_matrix = tuple(
            (instrument, candidate)
            for instrument in ("SPY", "QQQ", "IWM")
            for candidate in (1, 2, 3)
        )
        actual_matrix = tuple(
            (item.instrument, item.candidate) for item in self.formal_strategy_runs
        )
        if actual_matrix != expected_matrix:
            raise ValueError("Formal strategy run matrix is not exact.")
        if tuple(item.instrument for item in self.formal_benchmark_runs) != (
            "SPY",
            "QQQ",
            "IWM",
        ):
            raise ValueError("Formal benchmark run matrix is not exact.")
        if self.formal_strategy_runs != self.replay_strategy_runs:
            raise ValueError("Strategy replay facts differ from formal facts.")
        if self.formal_benchmark_runs != self.replay_benchmark_runs:
            raise ValueError("Benchmark replay facts differ from formal facts.")
        expected_selected = select_candidate(self.candidate_decisions)
        if self.selected_candidate != expected_selected:
            raise ValueError("Selected candidate violates pre-registered rules.")
        expected_hash = compute_evaluation_hash(self)
        if self.evaluation_hash != expected_hash:
            raise ValueError("Development evaluation hash is inconsistent.")
        if self.evaluation_id != uuid5(EVALUATION_NAMESPACE, expected_hash):
            raise ValueError("Development evaluation ID is inconsistent.")
        return self


def compare_candidate(
    baseline: StrategyRunFacts, candidate: StrategyRunFacts
) -> CandidateComparison:
    if baseline.instrument != candidate.instrument or baseline.candidate != 1:
        raise ValueError("Candidate comparison requires its same-instrument baseline.")
    if candidate.candidate not in (2, 3):
        raise ValueError("Only candidates 2 and 3 participate in selection.")
    baseline_m = baseline.mechanism
    candidate_m = candidate.mechanism
    supported = all(
        (
            candidate_m.regime_transitions <= baseline_m.regime_transitions,
            candidate_m.short_cycle_ratio <= baseline_m.short_cycle_ratio,
            candidate_m.turnover <= baseline_m.turnover,
            candidate_m.execution_cost <= baseline_m.execution_cost,
        )
    )
    return CandidateComparison(
        instrument=candidate.instrument,
        candidate=candidate.candidate,
        delta=MechanismDelta(
            regime_transitions=(
                candidate_m.regime_transitions - baseline_m.regime_transitions
            ),
            short_cycle_count=(
                candidate_m.short_cycle_count - baseline_m.short_cycle_count
            ),
            short_cycle_ratio=(
                candidate_m.short_cycle_ratio - baseline_m.short_cycle_ratio
            ),
            turnover=candidate_m.turnover - baseline_m.turnover,
            execution_cost=candidate_m.execution_cost - baseline_m.execution_cost,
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
                candidate.economic.dividend_income
                - baseline.economic.dividend_income
            ),
        ),
        support=(
            "MECHANISM_DIRECTION_SUPPORTED"
            if supported
            else "MECHANISM_DIRECTION_NOT_SUPPORTED"
        ),
    )


def summarize_candidate(
    candidate: Literal[2, 3], comparisons: tuple[CandidateComparison, ...]
) -> CandidateSelection:
    matching = tuple(item for item in comparisons if item.candidate == candidate)
    if tuple(item.instrument for item in matching) != ("SPY", "QQQ", "IWM"):
        raise ValueError("Candidate comparison universe is incomplete.")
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
        raise ValueError("Selection requires exactly candidates 2 and 3.")
    if by_candidate[2].multi_instrument_criterion:
        return 2
    if by_candidate[3].multi_instrument_criterion:
        return 3
    return "NONE"


def evaluation_document(
    evaluation: SignalPersistenceDevelopmentEvaluation,
) -> dict[str, object]:
    return evaluation.model_dump(
        mode="json", exclude={"evaluation_id", "evaluation_hash"}
    )


def compute_evaluation_hash(
    evaluation: SignalPersistenceDevelopmentEvaluation,
) -> str:
    return hashlib.sha256(
        canonical_json_bytes(evaluation_document(evaluation))
    ).hexdigest()


def finalize_evaluation(
    values: dict[str, object],
) -> SignalPersistenceDevelopmentEvaluation:
    provisional = SignalPersistenceDevelopmentEvaluation.model_construct(
        **cast(Any, values),
        evaluation_id=UUID(int=0),
        evaluation_hash="0" * 64,
    )
    evaluation_hash = compute_evaluation_hash(provisional)
    return SignalPersistenceDevelopmentEvaluation.model_validate(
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
