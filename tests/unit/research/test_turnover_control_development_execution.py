"""Synthetic governance tests for M1-36 Turnover Control Development."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, cast
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.turnover_control_development_evaluation_artifacts import (
    TurnoverControlDevelopmentEvaluationStore,
)
from quantos.research.turnover_control_development_evaluation_models import (
    BenchmarkRunFacts,
    StrategyRunFacts,
    TurnoverControlDevelopmentAccessGuard,
    TurnoverControlDevelopmentEvaluation,
    TurnoverControlReplayVerification,
    ZeroBandRealDataIdentity,
    compare_to_baseline,
    finalize_evaluation,
    finalize_replay,
    sequence_hash,
)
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

Instrument = Literal["SPY", "QQQ", "IWM"]
Exchange = Literal["ARCX", "XNAS"]
INSTRUMENTS: tuple[
    tuple[Instrument, Exchange],
    tuple[Instrument, Exchange],
    tuple[Instrument, Exchange],
] = (("SPY", "ARCX"), ("QQQ", "XNAS"), ("IWM", "ARCX"))
CANDIDATES: tuple[Literal[0], Literal[25], Literal[50]] = (0, 25, 50)
NONBASELINE_CANDIDATES: tuple[Literal[25], Literal[50]] = (25, 50)
PROTOCOL_HASH = "b7813f6549d535e7e3f13dde778fda9694999ceb29286eee0d789c1815b8dd9b"


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def mechanism(
    candidate: int,
    *,
    transitions: int | None = None,
    turnover: str | None = None,
    cost: str | None = None,
) -> TurnoverMechanismMetrics:
    transition_count = (
        transitions if transitions is not None else 4 if candidate == 0 else 2
    )
    return TurnoverMechanismMetrics(
        raw_regime_transition_count=transition_count,
        off_to_on_transition_count=transition_count // 2,
        on_to_off_transition_count=transition_count // 2,
        round_trip_count=transition_count // 2,
        average_holding_duration=Decimal("10") + Decimal(candidate) / Decimal("10"),
        time_invested=Decimal("0.5"),
        average_capital_deployed=Decimal("0.49"),
        turnover=Decimal(turnover or ("1" if candidate == 0 else "0.8")),
        execution_cost=Decimal(cost or ("10" if candidate == 0 else "8")),
    )


def economic(candidate: int, *, total_return: str = "0.10") -> TurnoverEconomicMetrics:
    return TurnoverEconomicMetrics(
        total_return=Decimal(total_return),
        cagr=Decimal("0.02"),
        max_drawdown=Decimal("-0.15"),
        annualized_volatility=Decimal("0.15"),
        sharpe_ratio=Decimal("0.5") + Decimal(candidate),
        dividend_income=Decimal("10"),
        ending_equity=Decimal("11000"),
    )


def strategy_run(
    symbol: Instrument,
    exchange: Exchange,
    candidate: int,
    *,
    transitions: int | None = None,
) -> StrategyRunFacts:
    return StrategyRunFacts.model_validate(
        {
            "instrument": symbol,
            "exchange": exchange,
            "candidate": candidate,
            "candidate_parameter_hash": turnover_control_parameter_hash(candidate),
            "runtime_parameter_hash": turnover_control_parameter_hash(candidate),
            "input_hash": digest(f"input:{symbol}:{candidate}"),
            "result_hash": digest(f"result:{symbol}:{candidate}"),
            "metrics_hash": digest(f"metrics:{symbol}:{candidate}"),
            "mechanism": mechanism(candidate, transitions=transitions),
            "economic": economic(candidate),
        }
    )


def benchmark_run(symbol: Instrument, exchange: Exchange) -> BenchmarkRunFacts:
    return BenchmarkRunFacts(
        instrument=symbol,
        exchange=exchange,
        runtime_parameter_hash=digest(f"benchmark-param:{symbol}"),
        input_hash=digest(f"benchmark-input:{symbol}"),
        result_hash=digest(f"benchmark-result:{symbol}"),
        metrics_hash=digest(f"benchmark-metrics:{symbol}"),
        economic=economic(0, total_return="0.20"),
    )


def identity(symbol: Instrument) -> ZeroBandRealDataIdentity:
    states: tuple[Literal["ON", "OFF"], ...] = ("OFF", "ON", "ON", "OFF")
    value = sequence_hash(states)
    return ZeroBandRealDataIdentity(
        instrument=symbol,
        evaluation_bar_count=4,
        equality_bar_count=1,
        baseline_sequence_hash=value,
        candidate_0_sequence_hash=value,
        baseline_transition_count=2,
        candidate_0_transition_count=2,
        first_evaluation_state="OFF",
        final_state="OFF",
        equality_semantics_verified=True,
        complete_sequence_equal=True,
        passed=True,
    )


def build_evaluation(*, anomaly: bool = False) -> TurnoverControlDevelopmentEvaluation:
    runs = tuple(
        strategy_run(
            symbol,
            exchange,
            candidate,
            transitions=6 if anomaly and symbol == "SPY" and candidate == 25 else None,
        )
        for symbol, exchange in INSTRUMENTS
        for candidate in CANDIDATES
    )
    benchmarks = tuple(
        benchmark_run(symbol, exchange) for symbol, exchange in INSTRUMENTS
    )
    by_key = {(item.instrument, item.candidate): item for item in runs}
    deltas = tuple(
        compare_to_baseline(by_key[(symbol, 0)], by_key[(symbol, candidate)])
        for candidate in NONBASELINE_CANDIDATES
        for symbol, _ in INSTRUMENTS
    )
    decisions = tuple(
        InstrumentClaimDecision.create(
            instrument=symbol,
            candidate=cast(Any, candidate),
            baseline_mechanism=by_key[(symbol, 0)].mechanism,
            candidate_mechanism=by_key[(symbol, candidate)].mechanism,
            baseline_economic=by_key[(symbol, 0)].economic,
            candidate_economic=by_key[(symbol, candidate)].economic,
        )
        for candidate in NONBASELINE_CANDIDATES
        for symbol, _ in INSTRUMENTS
    )
    summaries = tuple(
        CandidateClaimDecision.create(
            cast(Any, candidate),
            cast(
                Any,
                tuple(item for item in decisions if item.candidate == candidate),
            ),
        )
        for candidate in NONBASELINE_CANDIDATES
    )
    selected = select_development_candidate(*cast(Any, summaries))
    blocked = selected == "MECHANISM_IMPLEMENTATION_ANOMALY"
    return finalize_evaluation(
        {
            "hypothesis_hash": HYPOTHESIS_4_HASH,
            "ledger_hash": M1_16_LEDGER_HASH,
            "semantic_specification_hash": M1_34_SEMANTIC_SPECIFICATION_HASH,
            "readiness_amendment_hash": M1_34_READINESS_AMENDMENT_HASH,
            "development_protocol_hash": PROTOCOL_HASH,
            "development_snapshot_hash": DEVELOPMENT_SNAPSHOT_HASH,
            "strategy_version_id": UUID(int=36),
            "strategy_version_status": "TESTING",
            "runtime_identity": (
                "simple_trend_filter_turnover_hysteresis_target_percent@1.0.0"
            ),
            "candidate_parameter_hashes": tuple(
                turnover_control_parameter_hash(value) for value in CANDIDATES
            ),
            "benchmark_identity": "fully_invested_buy_and_hold@1.0.0",
            "universe": ("SPY", "QQQ", "IWM"),
            "formal_strategy_runs": runs,
            "formal_benchmark_runs": benchmarks,
            "zero_band_identity": tuple(identity(symbol) for symbol, _ in INSTRUMENTS),
            "candidate_deltas": deltas,
            "instrument_claim_decisions": decisions,
            "candidate_claim_decisions": summaries,
            "anomaly_state": (
                "MECHANISM_IMPLEMENTATION_ANOMALY"
                if blocked
                else "NO_IMPLEMENTATION_ANOMALY"
            ),
            "selected_candidate": (
                "DEVELOPMENT_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY"
                if blocked
                else selected
            ),
            "selection_rationale": "Frozen synthetic selection.",
            "no_post_hoc_thresholds": True,
            "economic_metrics_role": "DESCRIPTIVE_ONLY",
            "benchmark_role": "ECONOMIC_CONTEXT_ONLY",
            "cross_hypothesis_contamination_disclosure": (
                "Development was previously observed by Hypotheses 1, 2, and 3.",
            ),
            "development_state": "OBSERVED_FOR_TURNOVER_CONTROL_DEVELOPMENT",
            "logical_observations": 1,
            "validation_state": "NOT_EXECUTED_FOR_TURNOVER_CONTROL",
            "validation_strategy_runs": 0,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "provider_calls": 0,
            "code_provenance": "base_git:test;sources:{}",
        }
    )


def replay(
    evaluation: TurnoverControlDevelopmentEvaluation,
) -> TurnoverControlReplayVerification:
    return finalize_replay(
        {
            "evaluation_hash": evaluation.evaluation_hash,
            "formal_strategy_runs": evaluation.formal_strategy_runs,
            "formal_benchmark_runs": evaluation.formal_benchmark_runs,
            "replay_strategy_runs": evaluation.formal_strategy_runs,
            "replay_benchmark_runs": evaluation.formal_benchmark_runs,
            "replayed_evaluation_hash": evaluation.evaluation_hash,
            "strategy_result_hashes_equal": True,
            "strategy_metrics_hashes_equal": True,
            "benchmark_result_hashes_equal": True,
            "benchmark_metrics_hashes_equal": True,
            "decisions_equal": True,
            "selection_equal": True,
            "logical_observation_delta": 0,
        }
    )


def test_exact_formal_matrix_independent_capital_and_no_extra_candidate() -> None:
    result = build_evaluation()
    assert len(result.formal_strategy_runs) == 9
    assert len(result.formal_benchmark_runs) == 3
    assert {item.candidate for item in result.formal_strategy_runs} == {0, 25, 50}
    document = result.formal_strategy_runs[0].model_dump()
    document["candidate"] = 75
    with pytest.raises((ValidationError, ValueError)):
        StrategyRunFacts.model_validate(document)


def test_zero_band_complete_real_stream_identity_is_frozen() -> None:
    item = identity("SPY")
    assert item.complete_sequence_equal is True
    assert item.first_evaluation_state == "OFF"
    assert item.final_state == "OFF"
    assert item.equality_semantics_verified is True
    assert item.passed is True


def test_transition_decomposition_and_direction_integrity() -> None:
    item = mechanism(25)
    assert item.raw_regime_transition_count == (
        item.off_to_on_transition_count + item.on_to_off_transition_count
    )
    assert item.direction_integrity is True
    with pytest.raises(ValidationError, match="Directional transitions"):
        TurnoverMechanismMetrics(
            **{
                **item.model_dump(),
                "off_to_on_transition_count": 2,
                "on_to_off_transition_count": 1,
            }
        )


def test_candidate_anomaly_blocks_normal_selection() -> None:
    result = build_evaluation(anomaly=True)
    assert result.anomaly_state == "MECHANISM_IMPLEMENTATION_ANOMALY"
    assert result.selected_candidate == (
        "DEVELOPMENT_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY"
    )


def test_economic_and_benchmark_results_do_not_override_selection() -> None:
    result = build_evaluation()
    assert result.selected_candidate == 25
    assert result.economic_metrics_role == "DESCRIPTIVE_ONLY"
    assert result.benchmark_role == "ECONOMIC_CONTEXT_ONLY"


def test_access_guard_blocks_validation_other_snapshot_and_wrong_range() -> None:
    with pytest.raises(ResearchProtocolError, match="Validation"):
        TurnoverControlDevelopmentAccessGuard.require_access(
            snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            start=date(2018, 1, 1),
            end_exclusive=date(2022, 1, 1),
        )
    with pytest.raises(ResearchProtocolError, match="Only the frozen"):
        TurnoverControlDevelopmentAccessGuard.require_access(
            snapshot_hash="0" * 64,
            start=date(2010, 1, 1),
            end_exclusive=date(2018, 1, 1),
        )
    with pytest.raises(ResearchProtocolError, match="interval"):
        TurnoverControlDevelopmentAccessGuard.require_access(
            snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
            start=date(2011, 1, 1),
            end_exclusive=date(2018, 1, 1),
        )


def test_evaluation_and_replay_are_deterministic() -> None:
    first, second = build_evaluation(), build_evaluation()
    assert first == second
    first_replay, second_replay = replay(first), replay(second)
    assert first_replay == second_replay
    assert first_replay.logical_observation_delta == 0


def test_replay_difference_is_rejected() -> None:
    result = build_evaluation()
    document = replay(result).model_dump()
    rows = list(document["replay_strategy_runs"])
    rows[0] = {**rows[0], "result_hash": digest("different")}
    document["replay_strategy_runs"] = rows
    with pytest.raises(ValidationError, match="replay differs"):
        TurnoverControlReplayVerification.model_validate(document)


def test_artifact_freeze_reload_tamper_and_replay_binding(tmp_path: Path) -> None:
    result = build_evaluation()
    replay_result = replay(result)
    store = TurnoverControlDevelopmentEvaluationStore(tmp_path)
    store.write_evaluation(result)
    assert store.load_evaluation() == result
    store.write_replay(result, replay_result)
    assert store.load_replay(result) == replay_result
    original = store.evaluation_path.read_bytes()
    with pytest.raises(ResearchProtocolError, match="identity conflict"):
        store.write_evaluation(
            result.model_copy(update={"selection_rationale": "changed"})
        )
    assert store.evaluation_path.read_bytes() == original
    document = json.loads(store.replay_path.read_text())
    document["logical_observation_delta"] = 1
    store.replay_path.write_text(json.dumps(document))
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load_replay(result)


def test_governance_and_future_safety_literals_are_frozen() -> None:
    result = build_evaluation()
    assert result.strategy_version_status == "TESTING"
    assert result.provider_calls == 0
    assert result.validation_strategy_runs == 0
    assert result.validation_state == "NOT_EXECUTED_FOR_TURNOVER_CONTROL"
    assert result.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert result.year_2027_metadata_count == 0
    assert result.logical_observations == 1
