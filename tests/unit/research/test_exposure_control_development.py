"""Synthetic governance tests for M1-32 Exposure Control Development."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal, cast
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.exposure_control_development_evaluation_artifacts import (
    ExposureControlDevelopmentEvaluationStore,
)
from quantos.research.exposure_control_development_evaluation_models import (
    BenchmarkRunFacts,
    ExposureControlDevelopmentAccessGuard,
    ExposureControlDevelopmentEvaluation,
    ExposureOrderingCheck,
    RawRegimeIdentity,
    StrategyRunFacts,
    compare_to_baseline,
    finalize_evaluation,
)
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
    evaluate_instrument_tradeoff,
    exposure_control_parameter_hash,
)
from quantos.research.exposure_control_development_provenance_artifacts import (
    ExposureControlDevelopmentProvenanceStore,
)
from quantos.research.exposure_control_development_provenance_models import (
    ExposureControlDevelopmentProvenanceAmendment,
    finalize_provenance_amendment,
)
from quantos.strategy.research.exposure_control import ExposureControlParameters

Instrument = Literal["SPY", "QQQ", "IWM"]
Exchange = Literal["ARCX", "XNAS"]
INSTRUMENTS: tuple[
    tuple[Instrument, Exchange],
    tuple[Instrument, Exchange],
    tuple[Instrument, Exchange],
] = (("SPY", "ARCX"), ("QQQ", "XNAS"), ("IWM", "ARCX"))
CANDIDATES = (Decimal("0"), Decimal("0.25"), Decimal("0.50"))
PROTOCOL_HASH = "9de9e7a593abf671cdfeca68b2db35290273c16d194464a482e1aa05b11336df"


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def mechanism(candidate: Decimal) -> ExposureMechanismMetrics:
    average_target = Decimal("0.60") + candidate * Decimal("0.40")
    average_deployed = Decimal("0.58") + candidate * Decimal("0.36")
    average_cash = Decimal("1") - average_deployed
    return ExposureMechanismMetrics(
        raw_regime_transition_count=20,
        on_regime_bar_count=60,
        off_regime_bar_count=40,
        average_target_exposure=average_target,
        average_capital_deployed=average_deployed,
        average_cash_fraction=average_cash,
        minimum_capital_deployed=candidate * Decimal("0.90"),
        maximum_capital_deployed=Decimal("0.99"),
        time_with_nonzero_market_exposure=(
            Decimal("0.60") if candidate == 0 else Decimal("1")
        ),
        target_exposure_change_count=21,
        turnover=Decimal("1.2") - candidate / Decimal("2"),
        execution_cost=Decimal("12") - candidate,
    )


def economic(candidate: Decimal) -> EconomicRiskMetrics:
    return EconomicRiskMetrics(
        total_return=Decimal("0.10") + candidate / Decimal("10"),
        cagr=Decimal("0.02") + candidate / Decimal("100"),
        max_drawdown=Decimal("-0.20") + candidate / Decimal("20"),
        annualized_volatility=Decimal("0.15") - candidate / Decimal("20"),
        sharpe_ratio=Decimal("0.7") + candidate,
        dividend_income=Decimal("30") + candidate,
        ending_equity=Decimal("11000") + candidate * Decimal("1000"),
    )


def benchmark_economic() -> EconomicRiskMetrics:
    return EconomicRiskMetrics(
        total_return=Decimal("0.15"),
        cagr=Decimal("0.03"),
        max_drawdown=Decimal("-0.30"),
        annualized_volatility=Decimal("0.20"),
        sharpe_ratio=Decimal("0.8"),
        dividend_income=Decimal("50"),
        ending_equity=Decimal("11500"),
    )


def strategy_run(symbol: str, exchange: str, candidate: Decimal) -> StrategyRunFacts:
    return StrategyRunFacts.model_validate(
        {
            "instrument": symbol,
            "exchange": exchange,
            "candidate": candidate,
            "candidate_parameter_hash": exposure_control_parameter_hash(candidate),
            "runtime_parameter_hash": exposure_control_parameter_hash(candidate),
            "input_hash": digest(f"input:{symbol}:{candidate}"),
            "result_hash": digest(f"result:{symbol}:{candidate}"),
            "metrics_hash": digest(f"metrics:{symbol}:{candidate}"),
            "mechanism": mechanism(candidate),
            "economic": economic(candidate),
        }
    )


def benchmark_run(symbol: str, exchange: str) -> BenchmarkRunFacts:
    return BenchmarkRunFacts.model_validate(
        {
            "instrument": symbol,
            "exchange": exchange,
            "runtime_parameter_hash": digest(f"benchmark-param:{symbol}"),
            "input_hash": digest(f"benchmark-input:{symbol}"),
            "result_hash": digest(f"benchmark-result:{symbol}"),
            "metrics_hash": digest(f"benchmark-metrics:{symbol}"),
            "economic": benchmark_economic(),
        }
    )


def evaluation() -> ExposureControlDevelopmentEvaluation:
    strategy = tuple(
        strategy_run(symbol, exchange, candidate)
        for symbol, exchange in INSTRUMENTS
        for candidate in CANDIDATES
    )
    benchmarks = tuple(
        benchmark_run(symbol, exchange) for symbol, exchange in INSTRUMENTS
    )
    by_key = {(item.instrument, item.candidate): item for item in strategy}
    benchmark_by_symbol = {item.instrument: item for item in benchmarks}
    raw = tuple(
        RawRegimeIdentity(
            instrument=symbol,
            candidate_0_transitions=20,
            candidate_025_transitions=20,
            candidate_050_transitions=20,
            candidate_0_on_bars=60,
            candidate_025_on_bars=60,
            candidate_050_on_bars=60,
            candidate_0_off_bars=40,
            candidate_025_off_bars=40,
            candidate_050_off_bars=40,
            invariant=True,
        )
        for symbol, _ in INSTRUMENTS
    )
    ordering = tuple(
        ExposureOrderingCheck(
            instrument=symbol,
            target_exposure_strictly_increasing=True,
            cash_fraction_strictly_decreasing=True,
            capital_deployed_strictly_increasing=True,
            passed=True,
        )
        for symbol, _ in INSTRUMENTS
    )
    deltas = tuple(
        compare_to_baseline(by_key[(symbol, Decimal("0"))], by_key[(symbol, candidate)])
        for candidate in (Decimal("0.25"), Decimal("0.50"))
        for symbol, _ in INSTRUMENTS
    )
    decisions = tuple(
        evaluate_instrument_tradeoff(
            instrument=symbol,
            candidate=candidate,
            baseline_mechanism=by_key[(symbol, Decimal("0"))].mechanism,
            candidate_mechanism=by_key[(symbol, candidate)].mechanism,
            baseline_economic=by_key[(symbol, Decimal("0"))].economic,
            candidate_economic=by_key[(symbol, candidate)].economic,
            benchmark_economic=benchmark_by_symbol[symbol].economic,
        )
        for candidate in (Decimal("0.25"), Decimal("0.50"))
        for symbol, _ in INSTRUMENTS
    )
    summaries = tuple(
        CandidateTradeoffDecision.create(
            candidate,
            cast(
                tuple[
                    InstrumentTradeoffDecision,
                    InstrumentTradeoffDecision,
                    InstrumentTradeoffDecision,
                ],
                tuple(item for item in decisions if item.candidate == candidate),
            ),
        )
        for candidate in (Decimal("0.25"), Decimal("0.50"))
    )
    return finalize_evaluation(
        {
            "hypothesis_hash": HYPOTHESIS_3_HASH,
            "ledger_hash": M1_16_LEDGER_HASH,
            "semantic_specification_hash": M1_30_SEMANTIC_SPECIFICATION_HASH,
            "readiness_amendment_hash": M1_30_READINESS_AMENDMENT_HASH,
            "development_protocol_hash": PROTOCOL_HASH,
            "development_snapshot_hash": DEVELOPMENT_SNAPSHOT_HASH,
            "strategy_version_id": UUID(int=32),
            "strategy_version_status": "TESTING",
            "candidate_parameter_hashes": tuple(
                exposure_control_parameter_hash(value) for value in CANDIDATES
            ),
            "benchmark_identity": "fully_invested_buy_and_hold@1.0.0",
            "universe": ("SPY", "QQQ", "IWM"),
            "formal_strategy_runs": strategy,
            "formal_benchmark_runs": benchmarks,
            "replay_strategy_runs": strategy,
            "replay_benchmark_runs": benchmarks,
            "baseline_identity_verified": ("SPY", "QQQ", "IWM"),
            "raw_regime_identity": raw,
            "exposure_ordering": ordering,
            "candidate_deltas": deltas,
            "tradeoff_decisions": decisions,
            "candidate_decisions": summaries,
            "anomaly_state": "NO_IMPLEMENTATION_ANOMALY",
            "selected_candidate": "0.25",
            "selection_rationale": "Both pass; select the smaller change.",
            "cross_hypothesis_contamination_disclosure": (
                "Development data was previously observed.",
            ),
            "development_state": "OBSERVED_FOR_EXPOSURE_CONTROL_DEVELOPMENT",
            "logical_observations": 1,
            "validation_state": "NOT_EXECUTED_FOR_EXPOSURE_CONTROL",
            "validation_strategy_runs": 0,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "provider_calls": 0,
            "code_provenance": "base_git:test;sources:{}",
        }
    )


def test_exact_strategy_and_benchmark_matrices() -> None:
    result = evaluation()
    assert len(result.formal_strategy_runs) == 9
    assert len(result.formal_benchmark_runs) == 3
    assert {item.candidate for item in result.formal_strategy_runs} == set(CANDIDATES)


def test_evaluation_is_deterministic_and_replay_equal() -> None:
    first = evaluation()
    second = evaluation()
    assert first == second
    assert first.evaluation_hash == second.evaluation_hash
    assert first.formal_strategy_runs == first.replay_strategy_runs
    assert first.formal_benchmark_runs == first.replay_benchmark_runs


def test_logical_observation_and_safety_literals_are_frozen() -> None:
    result = evaluation()
    assert result.logical_observations == 1
    assert result.provider_calls == 0
    assert result.validation_strategy_runs == 0
    assert result.validation_state == "NOT_EXECUTED_FOR_EXPOSURE_CONTROL"
    assert result.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert result.year_2027_metadata_count == 0


def test_runtime_parameter_surface_has_no_forbidden_leakage() -> None:
    assert set(ExposureControlParameters.model_fields) == {
        "sma_period",
        "on_state_target_percent",
        "off_state_target_percent",
    }


def test_candidate_expansion_is_rejected() -> None:
    document = strategy_run("SPY", "ARCX", Decimal("0")).model_dump()
    document["candidate"] = Decimal("0.75")
    with pytest.raises((ValidationError, ValueError)):
        StrategyRunFacts.model_validate(document)


def test_replay_difference_is_rejected() -> None:
    result = evaluation()
    document = result.model_dump()
    replay = list(document["replay_strategy_runs"])
    replay[0] = {**replay[0], "result_hash": digest("different")}
    document["replay_strategy_runs"] = replay
    with pytest.raises(ValidationError, match="replay facts differ"):
        ExposureControlDevelopmentEvaluation.model_validate(document)


def test_exposure_ordering_anomaly_fails_closed() -> None:
    with pytest.raises(ValidationError, match="ordering decision"):
        ExposureOrderingCheck(
            instrument="SPY",
            target_exposure_strictly_increasing=True,
            cash_fraction_strictly_decreasing=True,
            capital_deployed_strictly_increasing=False,
            passed=True,
        )


def test_access_guard_rejects_validation_other_snapshot_and_wrong_range() -> None:
    with pytest.raises(ResearchProtocolError, match="Validation"):
        ExposureControlDevelopmentAccessGuard.require_access(
            snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            start=date(2018, 1, 1),
            end_exclusive=date(2022, 1, 1),
        )
    with pytest.raises(
        ResearchProtocolError,
        match="Only the frozen",
    ):
        ExposureControlDevelopmentAccessGuard.require_access(
            snapshot_hash="0" * 64,
            start=date(2010, 1, 1),
            end_exclusive=date(2018, 1, 1),
        )
    with pytest.raises(ResearchProtocolError, match="interval"):
        ExposureControlDevelopmentAccessGuard.require_access(
            snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
            start=date(2011, 1, 1),
            end_exclusive=date(2018, 1, 1),
        )


def test_artifact_store_reload_and_identity_conflict(tmp_path: Path) -> None:
    store = ExposureControlDevelopmentEvaluationStore(tmp_path)
    result = evaluation()
    store.write(result)
    assert store.load() == result
    other = result.model_copy(update={"selection_rationale": "changed"})
    with pytest.raises(ResearchProtocolError, match="identity conflict"):
        store.write(other)


def test_artifact_tamper_detection(tmp_path: Path) -> None:
    store = ExposureControlDevelopmentEvaluationStore(tmp_path)
    store.write(evaluation())
    document = json.loads(store.path.read_text())
    document["logical_observations"] = 2
    store.path.write_text(json.dumps(document))
    with pytest.raises(ResearchProtocolError, match="integrity validation"):
        store.load()


def test_same_frozen_access_is_allowed() -> None:
    ExposureControlDevelopmentAccessGuard.require_access(
        snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
        start=date(2010, 1, 1),
        end_exclusive=date(2018, 1, 1),
    )


def provenance_amendment() -> tuple[
    ExposureControlDevelopmentEvaluation, ExposureControlDevelopmentProvenanceAmendment
]:
    result = evaluation()
    return result, finalize_provenance_amendment(
        result,
        base_portfolio_sha256="1" * 64,
        executed_portfolio_sha256="2" * 64,
    )


def test_provenance_amendment_is_deterministic_and_additive(tmp_path: Path) -> None:
    result, amendment = provenance_amendment()
    repeated_result, repeated = provenance_amendment()
    assert amendment == repeated
    assert amendment.amendment_hash == repeated.amendment_hash

    evaluation_store = ExposureControlDevelopmentEvaluationStore(tmp_path)
    evaluation_store.write(result)
    original_bytes = evaluation_store.path.read_bytes()
    store = ExposureControlDevelopmentProvenanceStore(tmp_path)
    store.write(result, amendment)

    assert store.load(result) == amendment
    assert evaluation_store.path.read_bytes() == original_bytes
    assert repeated_result == result


def test_provenance_amendment_freezes_no_rerun_and_no_mutation() -> None:
    _, amendment = provenance_amendment()
    assert amendment.original_evaluation_artifact_preserved is True
    assert amendment.successful_pre_fix_formal_evaluation_exists is False
    assert amendment.formal_run_repeated_by_amendment is False
    assert amendment.database_rows_rewritten_by_amendment is False
    assert amendment.formal_results_unchanged is True
    assert amendment.logical_observation_delta == 0
    assert amendment.selected_candidate == "0.25"


def test_provenance_amendment_rejects_different_evaluation(tmp_path: Path) -> None:
    result, amendment = provenance_amendment()
    other = result.model_copy(update={"evaluation_id": UUID(int=99)})
    store = ExposureControlDevelopmentProvenanceStore(tmp_path)
    with pytest.raises(ResearchProtocolError, match="different evaluation"):
        store.write(other, amendment)


def test_provenance_amendment_identity_conflict_and_tamper(
    tmp_path: Path,
) -> None:
    result, amendment = provenance_amendment()
    store = ExposureControlDevelopmentProvenanceStore(tmp_path)
    store.write(result, amendment)
    conflicting = amendment.model_copy(
        update={"base_portfolio_sha256": "3" * 64}
    )
    with pytest.raises(ResearchProtocolError, match="identity conflict"):
        store.write(result, conflicting)

    document = json.loads(store.path.read_text())
    document["provider_calls"] = 1
    store.path.write_text(json.dumps(document))
    with pytest.raises(ResearchProtocolError, match="integrity validation"):
        store.load(result)
