"""Immutable M1-32 Exposure Control Development evaluation facts."""

from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.exposure_control_development_protocol import (
    DEVELOPMENT_SNAPSHOT_HASH,
    HYPOTHESIS_3_HASH,
    M1_16_LEDGER_HASH,
    M1_30_READINESS_AMENDMENT_HASH,
    M1_30_SEMANTIC_SPECIFICATION_HASH,
    VALIDATION_SNAPSHOT_HASH,
    CandidateTradeoffDecision,
    EconomicRiskMetrics,
    ExposureMechanismMetrics,
    InstrumentTradeoffDecision,
    exposure_control_parameter_hash,
    select_development_candidate,
)

EVALUATION_VERSION: Literal[1] = 1
EVALUATION_NAMESPACE = UUID("03d3c253-3e44-57b7-9900-902759720a5f")
EXPECTED_PROTOCOL_HASH = (
    "9de9e7a593abf671cdfeca68b2db35290273c16d194464a482e1aa05b11336df"
)
InstrumentSymbol = Literal["SPY", "QQQ", "IWM"]
SelectedCandidate = Literal["0.25", "0.50", "NONE"]


class ExposureControlDevelopmentAccessGuard:
    """Permit only the preregistered Development identity and interval."""

    @staticmethod
    def require_access(*, snapshot_hash: str, start: date, end_exclusive: date) -> None:
        if snapshot_hash == VALIDATION_SNAPSHOT_HASH:
            raise ResearchProtocolError(
                "Exposure Control Validation remains unexecuted."
            )
        if snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH:
            raise ResearchProtocolError(
                "Only the frozen Exposure Control Development Snapshot is allowed."
            )
        if (start, end_exclusive) != (date(2010, 1, 1), date(2018, 1, 1)):
            raise ResearchProtocolError(
                "Exposure Control Development interval differs from protocol."
            )


class StrategyRunFacts(DomainModel):
    instrument: InstrumentSymbol
    exchange: Literal["ARCX", "XNAS"]
    candidate: Decimal
    candidate_parameter_hash: Sha256Hex
    runtime_parameter_hash: Sha256Hex
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    mechanism: ExposureMechanismMetrics
    economic: EconomicRiskMetrics

    @model_validator(mode="after")
    def validate_candidate(self) -> Self:
        if self.candidate not in {
            Decimal("0"),
            Decimal("0.25"),
            Decimal("0.50"),
        }:
            raise ValueError("Strategy run contains a nonfrozen candidate.")
        if self.candidate_parameter_hash != exposure_control_parameter_hash(
            self.candidate
        ):
            raise ValueError("Strategy run candidate identity differs.")
        return self


class BenchmarkRunFacts(DomainModel):
    instrument: InstrumentSymbol
    exchange: Literal["ARCX", "XNAS"]
    runtime_parameter_hash: Sha256Hex
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    economic: EconomicRiskMetrics


class ResultDelta(DomainModel):
    average_target_exposure: Decimal
    average_capital_deployed: Decimal
    average_cash_fraction: Decimal
    time_with_nonzero_market_exposure: Decimal
    target_exposure_change_count: int
    turnover: Decimal
    execution_cost: Decimal
    total_return: Decimal
    cagr: Decimal | None
    max_drawdown: Decimal
    annualized_volatility: Decimal
    sharpe_ratio: Decimal | None
    dividend_income: Decimal
    ending_equity: Decimal


class CandidateDelta(DomainModel):
    instrument: InstrumentSymbol
    candidate: Decimal
    delta: ResultDelta

    @model_validator(mode="after")
    def validate_candidate(self) -> Self:
        if self.candidate not in {Decimal("0.25"), Decimal("0.50")}:
            raise ValueError("Only nonbaseline candidates have delta facts.")
        return self


class RawRegimeIdentity(DomainModel):
    instrument: InstrumentSymbol
    candidate_0_transitions: int = Field(ge=0)
    candidate_025_transitions: int = Field(ge=0)
    candidate_050_transitions: int = Field(ge=0)
    candidate_0_on_bars: int = Field(ge=0)
    candidate_025_on_bars: int = Field(ge=0)
    candidate_050_on_bars: int = Field(ge=0)
    candidate_0_off_bars: int = Field(ge=0)
    candidate_025_off_bars: int = Field(ge=0)
    candidate_050_off_bars: int = Field(ge=0)
    invariant: bool

    @model_validator(mode="after")
    def validate_invariance(self) -> Self:
        expected = (
            self.candidate_0_transitions
            == self.candidate_025_transitions
            == self.candidate_050_transitions
            and self.candidate_0_on_bars
            == self.candidate_025_on_bars
            == self.candidate_050_on_bars
            and self.candidate_0_off_bars
            == self.candidate_025_off_bars
            == self.candidate_050_off_bars
        )
        if self.invariant != expected:
            raise ValueError("Raw regime invariance decision is inconsistent.")
        return self


class ExposureOrderingCheck(DomainModel):
    instrument: InstrumentSymbol
    target_exposure_strictly_increasing: bool
    cash_fraction_strictly_decreasing: bool
    capital_deployed_strictly_increasing: bool
    passed: bool

    @model_validator(mode="after")
    def validate_ordering(self) -> Self:
        expected = all(
            (
                self.target_exposure_strictly_increasing,
                self.cash_fraction_strictly_decreasing,
                self.capital_deployed_strictly_increasing,
            )
        )
        if self.passed != expected:
            raise ValueError("Exposure ordering decision is inconsistent.")
        return self


class ExposureControlDevelopmentEvaluation(DomainModel):
    evaluation_version: Literal[1] = EVALUATION_VERSION
    evaluation_id: UUID
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    semantic_specification_hash: Sha256Hex
    readiness_amendment_hash: Sha256Hex
    development_protocol_hash: Sha256Hex
    development_snapshot_hash: Sha256Hex
    strategy_version_id: UUID
    strategy_version_status: Literal["TESTING"]
    candidate_parameter_hashes: tuple[Sha256Hex, Sha256Hex, Sha256Hex]
    benchmark_identity: Literal["fully_invested_buy_and_hold@1.0.0"]
    universe: tuple[InstrumentSymbol, InstrumentSymbol, InstrumentSymbol]
    formal_strategy_runs: tuple[StrategyRunFacts, ...]
    formal_benchmark_runs: tuple[BenchmarkRunFacts, ...]
    replay_strategy_runs: tuple[StrategyRunFacts, ...]
    replay_benchmark_runs: tuple[BenchmarkRunFacts, ...]
    baseline_identity_verified: tuple[
        InstrumentSymbol, InstrumentSymbol, InstrumentSymbol
    ]
    raw_regime_identity: tuple[RawRegimeIdentity, RawRegimeIdentity, RawRegimeIdentity]
    exposure_ordering: tuple[
        ExposureOrderingCheck, ExposureOrderingCheck, ExposureOrderingCheck
    ]
    candidate_deltas: tuple[CandidateDelta, ...]
    tradeoff_decisions: tuple[InstrumentTradeoffDecision, ...]
    candidate_decisions: tuple[CandidateTradeoffDecision, CandidateTradeoffDecision]
    anomaly_state: Literal["NO_IMPLEMENTATION_ANOMALY"]
    selected_candidate: SelectedCandidate
    selection_rationale: str = Field(min_length=1)
    cross_hypothesis_contamination_disclosure: tuple[str, ...] = Field(min_length=1)
    development_state: Literal["OBSERVED_FOR_EXPOSURE_CONTROL_DEVELOPMENT"]
    logical_observations: Literal[1]
    validation_state: Literal["NOT_EXECUTED_FOR_EXPOSURE_CONTROL"]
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
            for candidate in (Decimal("0"), Decimal("0.25"), Decimal("0.50"))
        )
        actual_matrix = tuple(
            (item.instrument, item.candidate) for item in self.formal_strategy_runs
        )
        if actual_matrix != expected_matrix:
            raise ValueError("Formal Exposure Control matrix is not exact.")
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
            raise ValueError("Candidate 0 baseline verification is incomplete.")
        if (
            self.hypothesis_hash != HYPOTHESIS_3_HASH
            or self.ledger_hash != M1_16_LEDGER_HASH
            or self.semantic_specification_hash != M1_30_SEMANTIC_SPECIFICATION_HASH
            or self.readiness_amendment_hash != M1_30_READINESS_AMENDMENT_HASH
            or self.development_protocol_hash != EXPECTED_PROTOCOL_HASH
            or self.development_snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH
        ):
            raise ValueError("Exposure Control evaluation authority differs.")
        if self.candidate_parameter_hashes != tuple(
            exposure_control_parameter_hash(value)
            for value in (Decimal("0"), Decimal("0.25"), Decimal("0.50"))
        ):
            raise ValueError("Exposure Control candidate hashes differ.")
        if not all(item.invariant for item in self.raw_regime_identity):
            raise ValueError("Raw regime invariance failed.")
        if not all(item.passed for item in self.exposure_ordering):
            raise ValueError("MECHANISM_IMPLEMENTATION_ANOMALY")
        selected = select_development_candidate(*self.candidate_decisions)
        if selected == "MECHANISM_IMPLEMENTATION_ANOMALY":
            raise ValueError("Candidate selection is blocked by an anomaly.")
        if self.selected_candidate != selected:
            raise ValueError("Selected candidate violates preregistered rules.")
        expected_hash = compute_evaluation_hash(self)
        if self.evaluation_hash != expected_hash:
            raise ValueError("Exposure Control evaluation hash is inconsistent.")
        if self.evaluation_id != uuid5(EVALUATION_NAMESPACE, expected_hash):
            raise ValueError("Exposure Control evaluation ID is inconsistent.")
        return self


def compare_to_baseline(
    baseline: StrategyRunFacts, candidate: StrategyRunFacts
) -> CandidateDelta:
    if baseline.instrument != candidate.instrument or baseline.candidate != 0:
        raise ValueError("Comparison requires its same-instrument Candidate 0.")
    if candidate.candidate not in {Decimal("0.25"), Decimal("0.50")}:
        raise ValueError("Only nonbaseline candidates can be compared.")
    base_m, item_m = baseline.mechanism, candidate.mechanism
    base_e, item_e = baseline.economic, candidate.economic
    return CandidateDelta(
        instrument=candidate.instrument,
        candidate=candidate.candidate,
        delta=ResultDelta(
            average_target_exposure=(
                item_m.average_target_exposure - base_m.average_target_exposure
            ),
            average_capital_deployed=(
                item_m.average_capital_deployed - base_m.average_capital_deployed
            ),
            average_cash_fraction=(
                item_m.average_cash_fraction - base_m.average_cash_fraction
            ),
            time_with_nonzero_market_exposure=(
                item_m.time_with_nonzero_market_exposure
                - base_m.time_with_nonzero_market_exposure
            ),
            target_exposure_change_count=(
                item_m.target_exposure_change_count
                - base_m.target_exposure_change_count
            ),
            turnover=item_m.turnover - base_m.turnover,
            execution_cost=item_m.execution_cost - base_m.execution_cost,
            total_return=item_e.total_return - base_e.total_return,
            cagr=_optional_delta(item_e.cagr, base_e.cagr),
            max_drawdown=item_e.max_drawdown - base_e.max_drawdown,
            annualized_volatility=(
                item_e.annualized_volatility - base_e.annualized_volatility
            ),
            sharpe_ratio=_optional_delta(item_e.sharpe_ratio, base_e.sharpe_ratio),
            dividend_income=item_e.dividend_income - base_e.dividend_income,
            ending_equity=item_e.ending_equity - base_e.ending_equity,
        ),
    )


def evaluation_document(
    evaluation: ExposureControlDevelopmentEvaluation,
) -> dict[str, object]:
    return evaluation.model_dump(
        mode="json", exclude={"evaluation_id", "evaluation_hash"}
    )


def compute_evaluation_hash(evaluation: ExposureControlDevelopmentEvaluation) -> str:
    return hashlib.sha256(
        canonical_json_bytes(evaluation_document(evaluation))
    ).hexdigest()


def finalize_evaluation(
    values: dict[str, object],
) -> ExposureControlDevelopmentEvaluation:
    provisional = ExposureControlDevelopmentEvaluation.model_construct(
        **cast(Any, values),
        evaluation_id=UUID(int=0),
        evaluation_hash="0" * 64,
    )
    evaluation_hash = compute_evaluation_hash(provisional)
    return ExposureControlDevelopmentEvaluation.model_validate(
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
