"""Immutable M1-36 Turnover Control Development evaluation facts."""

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
from quantos.research.turnover_control_development_protocol import (
    DEVELOPMENT_SNAPSHOT_HASH,
    HYPOTHESIS_4_HASH,
    M1_16_LEDGER_HASH,
    M1_34_READINESS_AMENDMENT_HASH,
    M1_34_SEMANTIC_SPECIFICATION_HASH,
    VALIDATION_SNAPSHOT_HASH,
    CandidateClaimDecision,
    InstrumentClaimDecision,
    TurnoverEconomicMetrics,
    TurnoverMechanismMetrics,
    select_development_candidate,
    turnover_control_parameter_hash,
)

EVALUATION_VERSION: Literal[1] = 1
REPLAY_VERSION: Literal[1] = 1
EVALUATION_NAMESPACE = UUID("5429c56a-da65-55fd-b983-e7dcb36f0136")
REPLAY_NAMESPACE = UUID("4ebbe901-8de9-59fc-a62c-fee475833f1c")
EXPECTED_PROTOCOL_HASH = (
    "b7813f6549d535e7e3f13dde778fda9694999ceb29286eee0d789c1815b8dd9b"
)
InstrumentSymbol = Literal["SPY", "QQQ", "IWM"]
CandidateNumber = Literal[0, 25, 50]
SelectedCandidate = Literal[
    25,
    50,
    "NONE",
    "DEVELOPMENT_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY",
]
AnomalyState = Literal[
    "NO_IMPLEMENTATION_ANOMALY",
    "MECHANISM_IMPLEMENTATION_ANOMALY",
]


class TurnoverControlDevelopmentAccessGuard:
    """Permit only the preregistered Development identity and interval."""

    @staticmethod
    def require_access(*, snapshot_hash: str, start: date, end_exclusive: date) -> None:
        if snapshot_hash == VALIDATION_SNAPSHOT_HASH:
            raise ResearchProtocolError(
                "Turnover Control Validation remains unexecuted."
            )
        if snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH:
            raise ResearchProtocolError(
                "Only the frozen Turnover Control Development Snapshot is allowed."
            )
        if (start, end_exclusive) != (date(2010, 1, 1), date(2018, 1, 1)):
            raise ResearchProtocolError(
                "Turnover Control Development interval differs from protocol."
            )


class StrategyRunFacts(DomainModel):
    instrument: InstrumentSymbol
    exchange: Literal["ARCX", "XNAS"]
    candidate: CandidateNumber
    candidate_parameter_hash: Sha256Hex
    runtime_parameter_hash: Sha256Hex
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    mechanism: TurnoverMechanismMetrics
    economic: TurnoverEconomicMetrics

    @model_validator(mode="after")
    def validate_candidate(self) -> Self:
        if self.candidate_parameter_hash != turnover_control_parameter_hash(
            self.candidate
        ):
            raise ValueError("Strategy run candidate identity differs.")
        if not self.mechanism.direction_integrity:
            raise ValueError("MECHANISM_IMPLEMENTATION_ANOMALY")
        return self


class BenchmarkRunFacts(DomainModel):
    instrument: InstrumentSymbol
    exchange: Literal["ARCX", "XNAS"]
    runtime_parameter_hash: Sha256Hex
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    economic: TurnoverEconomicMetrics


class ResultDelta(DomainModel):
    raw_regime_transition_count: int
    round_trip_count: int
    average_holding_duration: Decimal
    time_invested: Decimal
    average_capital_deployed: Decimal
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
    candidate: Literal[25, 50]
    delta: ResultDelta


class ZeroBandRealDataIdentity(DomainModel):
    instrument: InstrumentSymbol
    evaluation_bar_count: int = Field(gt=0)
    equality_bar_count: int = Field(ge=0)
    baseline_sequence_hash: Sha256Hex
    candidate_0_sequence_hash: Sha256Hex
    baseline_transition_count: int = Field(ge=0)
    candidate_0_transition_count: int = Field(ge=0)
    first_evaluation_state: Literal["ON", "OFF"]
    final_state: Literal["ON", "OFF"]
    equality_semantics_verified: Literal[True]
    complete_sequence_equal: bool
    passed: bool

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        expected = (
            self.baseline_sequence_hash == self.candidate_0_sequence_hash
            and self.baseline_transition_count == self.candidate_0_transition_count
            and self.complete_sequence_equal
            and self.equality_semantics_verified
        )
        if self.passed != expected:
            raise ValueError("Zero-band real-data identity decision is inconsistent.")
        return self


class TurnoverControlDevelopmentEvaluation(DomainModel):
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
    runtime_identity: Literal[
        "simple_trend_filter_turnover_hysteresis_target_percent@1.0.0"
    ]
    candidate_parameter_hashes: tuple[Sha256Hex, Sha256Hex, Sha256Hex]
    benchmark_identity: Literal["fully_invested_buy_and_hold@1.0.0"]
    universe: tuple[InstrumentSymbol, InstrumentSymbol, InstrumentSymbol]
    formal_strategy_runs: tuple[StrategyRunFacts, ...]
    formal_benchmark_runs: tuple[BenchmarkRunFacts, ...]
    zero_band_identity: tuple[
        ZeroBandRealDataIdentity,
        ZeroBandRealDataIdentity,
        ZeroBandRealDataIdentity,
    ]
    candidate_deltas: tuple[CandidateDelta, ...]
    instrument_claim_decisions: tuple[InstrumentClaimDecision, ...]
    candidate_claim_decisions: tuple[
        CandidateClaimDecision,
        CandidateClaimDecision,
    ]
    anomaly_state: AnomalyState
    selected_candidate: SelectedCandidate
    selection_rationale: str = Field(min_length=1)
    no_post_hoc_thresholds: Literal[True]
    economic_metrics_role: Literal["DESCRIPTIVE_ONLY"]
    benchmark_role: Literal["ECONOMIC_CONTEXT_ONLY"]
    cross_hypothesis_contamination_disclosure: tuple[str, ...] = Field(min_length=1)
    development_state: Literal["OBSERVED_FOR_TURNOVER_CONTROL_DEVELOPMENT"]
    logical_observations: Literal[1]
    validation_state: Literal["NOT_EXECUTED_FOR_TURNOVER_CONTROL"]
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
            for candidate in (0, 25, 50)
        )
        actual_matrix = tuple(
            (item.instrument, item.candidate) for item in self.formal_strategy_runs
        )
        expected_decisions = tuple(
            (candidate, instrument)
            for candidate in (25, 50)
            for instrument in ("SPY", "QQQ", "IWM")
        )
        actual_decisions = tuple(
            (item.candidate, item.instrument)
            for item in self.instrument_claim_decisions
        )
        if actual_matrix != expected_matrix:
            raise ValueError("Formal Turnover Control matrix is not exact.")
        if tuple(item.instrument for item in self.formal_benchmark_runs) != (
            "SPY",
            "QQQ",
            "IWM",
        ):
            raise ValueError("Formal benchmark matrix is not exact.")
        if self.universe != ("SPY", "QQQ", "IWM"):
            raise ValueError("Turnover Control universe differs.")
        if actual_decisions != expected_decisions:
            raise ValueError("Formal claim decision matrix is not exact.")
        if tuple(item.instrument for item in self.zero_band_identity) != (
            "SPY",
            "QQQ",
            "IWM",
        ):
            raise ValueError("Zero-band identity universe is incomplete.")
        if (
            self.hypothesis_hash != HYPOTHESIS_4_HASH
            or self.ledger_hash != M1_16_LEDGER_HASH
            or self.semantic_specification_hash != M1_34_SEMANTIC_SPECIFICATION_HASH
            or self.readiness_amendment_hash != M1_34_READINESS_AMENDMENT_HASH
            or self.development_protocol_hash != EXPECTED_PROTOCOL_HASH
            or self.development_snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH
        ):
            raise ValueError("Turnover Control evaluation authority differs.")
        if self.candidate_parameter_hashes != tuple(
            turnover_control_parameter_hash(value) for value in (0, 25, 50)
        ):
            raise ValueError("Turnover Control candidate hashes differ.")
        zero_anomaly = not all(item.passed for item in self.zero_band_identity)
        claim_anomaly = any(
            item.state == "MECHANISM_IMPLEMENTATION_ANOMALY"
            for item in self.instrument_claim_decisions
        ) or any(
            item.state == "MECHANISM_IMPLEMENTATION_ANOMALY"
            for item in self.candidate_claim_decisions
        )
        anomaly = zero_anomaly or claim_anomaly
        expected_anomaly: AnomalyState = (
            "MECHANISM_IMPLEMENTATION_ANOMALY"
            if anomaly
            else "NO_IMPLEMENTATION_ANOMALY"
        )
        if self.anomaly_state != expected_anomaly:
            raise ValueError("Development anomaly state is inconsistent.")
        if anomaly:
            if self.selected_candidate != (
                "DEVELOPMENT_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY"
            ):
                raise ValueError("An implementation anomaly must block selection.")
        else:
            selected = select_development_candidate(*self.candidate_claim_decisions)
            if selected == "MECHANISM_IMPLEMENTATION_ANOMALY":
                raise ValueError("Unexpected candidate anomaly result.")
            if self.selected_candidate != selected:
                raise ValueError("Selected candidate violates preregistered rules.")
        expected_hash = compute_evaluation_hash(self)
        if self.evaluation_hash != expected_hash:
            raise ValueError("Turnover Control evaluation hash is inconsistent.")
        if self.evaluation_id != uuid5(EVALUATION_NAMESPACE, expected_hash):
            raise ValueError("Turnover Control evaluation ID is inconsistent.")
        return self


class TurnoverControlReplayVerification(DomainModel):
    replay_version: Literal[1] = REPLAY_VERSION
    replay_id: UUID
    evaluation_hash: Sha256Hex
    formal_strategy_runs: tuple[StrategyRunFacts, ...]
    formal_benchmark_runs: tuple[BenchmarkRunFacts, ...]
    replay_strategy_runs: tuple[StrategyRunFacts, ...]
    replay_benchmark_runs: tuple[BenchmarkRunFacts, ...]
    replayed_evaluation_hash: Sha256Hex
    strategy_result_hashes_equal: bool
    strategy_metrics_hashes_equal: bool
    benchmark_result_hashes_equal: bool
    benchmark_metrics_hashes_equal: bool
    decisions_equal: bool
    selection_equal: bool
    logical_observation_delta: Literal[0]
    replay_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_replay(self) -> Self:
        exact_strategy = self.formal_strategy_runs == self.replay_strategy_runs
        exact_benchmark = self.formal_benchmark_runs == self.replay_benchmark_runs
        result_equal = tuple(
            item.result_hash for item in self.formal_strategy_runs
        ) == tuple(item.result_hash for item in self.replay_strategy_runs)
        metrics_equal = tuple(
            item.metrics_hash for item in self.formal_strategy_runs
        ) == tuple(item.metrics_hash for item in self.replay_strategy_runs)
        benchmark_result_equal = tuple(
            item.result_hash for item in self.formal_benchmark_runs
        ) == tuple(item.result_hash for item in self.replay_benchmark_runs)
        benchmark_metrics_equal = tuple(
            item.metrics_hash for item in self.formal_benchmark_runs
        ) == tuple(item.metrics_hash for item in self.replay_benchmark_runs)
        if not (
            exact_strategy
            and exact_benchmark
            and result_equal == self.strategy_result_hashes_equal
            and metrics_equal == self.strategy_metrics_hashes_equal
            and benchmark_result_equal == self.benchmark_result_hashes_equal
            and benchmark_metrics_equal == self.benchmark_metrics_hashes_equal
            and self.decisions_equal
            and self.selection_equal
            and self.replayed_evaluation_hash == self.evaluation_hash
        ):
            raise ValueError("Turnover Control replay differs from formal evaluation.")
        expected_hash = compute_replay_hash(self)
        if self.replay_hash != expected_hash:
            raise ValueError("Turnover Control replay hash is inconsistent.")
        if self.replay_id != uuid5(REPLAY_NAMESPACE, expected_hash):
            raise ValueError("Turnover Control replay ID is inconsistent.")
        return self


def compare_to_baseline(
    baseline: StrategyRunFacts,
    candidate: StrategyRunFacts,
) -> CandidateDelta:
    if baseline.instrument != candidate.instrument or baseline.candidate != 0:
        raise ValueError("Comparison requires its same-instrument Candidate 0.")
    if candidate.candidate not in (25, 50):
        raise ValueError("Only nonbaseline candidates can be compared.")
    base_m, item_m = baseline.mechanism, candidate.mechanism
    base_e, item_e = baseline.economic, candidate.economic
    return CandidateDelta(
        instrument=candidate.instrument,
        candidate=candidate.candidate,
        delta=ResultDelta(
            raw_regime_transition_count=(
                item_m.raw_regime_transition_count - base_m.raw_regime_transition_count
            ),
            round_trip_count=item_m.round_trip_count - base_m.round_trip_count,
            average_holding_duration=(
                item_m.average_holding_duration - base_m.average_holding_duration
            ),
            time_invested=item_m.time_invested - base_m.time_invested,
            average_capital_deployed=(
                item_m.average_capital_deployed - base_m.average_capital_deployed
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
    evaluation: TurnoverControlDevelopmentEvaluation,
) -> dict[str, object]:
    return evaluation.model_dump(
        mode="json",
        exclude={"evaluation_id", "evaluation_hash"},
    )


def compute_evaluation_hash(
    evaluation: TurnoverControlDevelopmentEvaluation,
) -> str:
    return hashlib.sha256(
        canonical_json_bytes(evaluation_document(evaluation))
    ).hexdigest()


def finalize_evaluation(
    values: dict[str, object],
) -> TurnoverControlDevelopmentEvaluation:
    provisional = TurnoverControlDevelopmentEvaluation.model_construct(
        **cast(Any, values),
        evaluation_id=UUID(int=0),
        evaluation_hash="0" * 64,
    )
    evaluation_hash = compute_evaluation_hash(provisional)
    return TurnoverControlDevelopmentEvaluation.model_validate(
        {
            **values,
            "evaluation_id": uuid5(EVALUATION_NAMESPACE, evaluation_hash),
            "evaluation_hash": evaluation_hash,
        }
    )


def replay_document(
    replay: TurnoverControlReplayVerification,
) -> dict[str, object]:
    return replay.model_dump(mode="json", exclude={"replay_id", "replay_hash"})


def compute_replay_hash(replay: TurnoverControlReplayVerification) -> str:
    return hashlib.sha256(canonical_json_bytes(replay_document(replay))).hexdigest()


def finalize_replay(
    values: dict[str, object],
) -> TurnoverControlReplayVerification:
    provisional = TurnoverControlReplayVerification.model_construct(
        **cast(Any, values),
        replay_id=UUID(int=0),
        replay_hash="0" * 64,
    )
    replay_hash = compute_replay_hash(provisional)
    return TurnoverControlReplayVerification.model_validate(
        {
            **values,
            "replay_id": uuid5(REPLAY_NAMESPACE, replay_hash),
            "replay_hash": replay_hash,
        }
    )


def sequence_hash(states: tuple[Literal["ON", "OFF"], ...]) -> str:
    return hashlib.sha256(canonical_json_bytes(states)).hexdigest()


def _optional_delta(
    value: Decimal | None,
    baseline: Decimal | None,
) -> Decimal | None:
    if value is None or baseline is None:
        return None
    return value - baseline
