"""Synthetic safety and selection tests for M1-25."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal, cast
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holding_constraint_development_evaluation_artifacts import (
    HoldingConstraintDevelopmentEvaluationStore,
)
from quantos.research.holding_constraint_development_models import (
    BenchmarkRunFacts,
    CandidateComparison,
    EconomicMetrics,
    HoldingConstraintDevelopmentAccessGuard,
    HoldingConstraintDevelopmentEvaluation,
    MechanismMetrics,
    RawTransitionIdentity,
    StrategyRunFacts,
    compare_candidate,
    finalize_evaluation,
    select_candidate,
    summarize_candidate,
)
from quantos.research.holding_constraint_development_protocol import (
    DEVELOPMENT_SNAPSHOT_HASH,
    VALIDATION_SNAPSHOT_HASH,
)

SHA = "a" * 64
SYMBOLS = (("SPY", "ARCX"), ("QQQ", "XNAS"), ("IWM", "ARCX"))


def _mechanism(
    *,
    short_count: int = 2,
    ratio: str = "0.2",
    trips: int = 5,
    average_hold: str = "20",
    turnover: str = "1",
    cost: str = "1",
    raw: int = 10,
    eligible: int = 10,
    suppressed: int = 0,
) -> MechanismMetrics:
    return MechanismMetrics(
        short_cycle_count=short_count,
        short_cycle_ratio=Decimal(ratio),
        round_trip_count=trips,
        average_holding_duration=Decimal(average_hold),
        turnover=Decimal(turnover),
        execution_cost=Decimal(cost),
        raw_regime_transition_count=raw,
        eligible_position_transition_count=eligible,
        time_invested=Decimal("0.5"),
        average_capital_deployed=Decimal("0.49"),
        suppressed_exit_count=suppressed,
    )


def _economic(*, total_return: str = "0.1") -> EconomicMetrics:
    return EconomicMetrics(
        total_return=Decimal(total_return),
        cagr=Decimal("0.01"),
        max_drawdown=Decimal("-0.1"),
        annualized_volatility=Decimal("0.2"),
        sharpe_ratio=Decimal("0.05"),
        dividend_income=Decimal("10"),
        ending_equity=Decimal("11000"),
    )


def _run(
    symbol: Literal["SPY", "QQQ", "IWM"],
    exchange: Literal["ARCX", "XNAS"],
    candidate: Literal[0, 2, 3],
    *,
    mechanism: MechanismMetrics | None = None,
    total_return: str = "0.1",
) -> StrategyRunFacts:
    return StrategyRunFacts(
        instrument=symbol,
        exchange=exchange,
        candidate=candidate,
        candidate_parameter_hash=SHA,
        runtime_parameter_hash=SHA,
        input_hash=SHA,
        result_hash=SHA,
        metrics_hash=SHA,
        mechanism=mechanism or _mechanism(),
        economic=_economic(total_return=total_return),
    )


def _runs() -> tuple[StrategyRunFacts, ...]:
    return tuple(
        _run(
            cast(Literal["SPY", "QQQ", "IWM"], symbol),
            cast(Literal["ARCX", "XNAS"], exchange),
            cast(Literal[0, 2, 3], candidate),
            mechanism=_mechanism(suppressed=0 if candidate == 0 else 1),
        )
        for symbol, exchange in SYMBOLS
        for candidate in (0, 2, 3)
    )


def _benchmarks() -> tuple[BenchmarkRunFacts, ...]:
    return tuple(
        BenchmarkRunFacts(
            instrument=cast(Literal["SPY", "QQQ", "IWM"], symbol),
            exchange=cast(Literal["ARCX", "XNAS"], exchange),
            runtime_parameter_hash=SHA,
            input_hash=SHA,
            result_hash=SHA,
            metrics_hash=SHA,
            economic=_economic(),
        )
        for symbol, exchange in SYMBOLS
    )


def _comparisons(runs: tuple[StrategyRunFacts, ...]) -> tuple[CandidateComparison, ...]:
    by_key = {(item.instrument, item.candidate): item for item in runs}
    return tuple(
        compare_candidate(
            by_key[(cast(Literal["SPY", "QQQ", "IWM"], symbol), 0)],
            by_key[
                (
                    cast(Literal["SPY", "QQQ", "IWM"], symbol),
                    cast(Literal[0, 2, 3], candidate),
                )
            ],
        )
        for candidate in (2, 3)
        for symbol, _ in SYMBOLS
    )


def _values() -> dict[str, object]:
    runs = _runs()
    benchmarks = _benchmarks()
    comparisons = _comparisons(runs)
    decisions = (
        summarize_candidate(2, comparisons),
        summarize_candidate(3, comparisons),
    )
    raw_identity = tuple(
        RawTransitionIdentity(
            instrument=cast(Literal["SPY", "QQQ", "IWM"], symbol),
            candidate_0=10,
            candidate_2=10,
            candidate_3=10,
            invariant=True,
        )
        for symbol, _ in SYMBOLS
    )
    return {
        "hypothesis_1_closure_hash": SHA,
        "readiness_hash": SHA,
        "development_protocol_hash": SHA,
        "hypothesis_hash": SHA,
        "ledger_hash": SHA,
        "development_snapshot_hash": SHA,
        "strategy_version_id": UUID(int=1),
        "strategy_version_status": "TESTING",
        "candidate_parameter_hashes": (SHA, SHA, SHA),
        "universe": ("SPY", "QQQ", "IWM"),
        "formal_strategy_runs": runs,
        "formal_benchmark_runs": benchmarks,
        "replay_strategy_runs": runs,
        "replay_benchmark_runs": benchmarks,
        "baseline_identity_verified": ("SPY", "QQQ", "IWM"),
        "raw_transition_identity": raw_identity,
        "comparisons": comparisons,
        "candidate_decisions": decisions,
        "anomaly_state": "NO_IMPLEMENTATION_ANOMALY",
        "selected_candidate": select_candidate(decisions),
        "selection_rationale": "preregistered mechanism rule",
        "cross_hypothesis_contamination_disclosure": (
            "Development data were observed under an earlier hypothesis.",
        ),
        "development_state": "OBSERVED_FOR_HOLDING_CONSTRAINT_DEVELOPMENT",
        "logical_observations": 1,
        "validation_state": "NOT_EXECUTED_FOR_HOLDING_CONSTRAINT",
        "validation_strategy_runs": 0,
        "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
        "year_2027_metadata_count": 0,
        "provider_calls": 0,
        "code_provenance": "git:test",
    }


def test_only_exact_development_snapshot_and_range_are_accepted() -> None:
    HoldingConstraintDevelopmentAccessGuard.require_access(
        snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
        start=date(2010, 1, 1),
        end_exclusive=date(2018, 1, 1),
    )
    with pytest.raises(ResearchProtocolError, match="interval"):
        HoldingConstraintDevelopmentAccessGuard.require_access(
            snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
            start=date(2010, 1, 2),
            end_exclusive=date(2018, 1, 1),
        )


def test_validation_snapshot_execution_is_rejected() -> None:
    with pytest.raises(ResearchProtocolError, match="Validation"):
        HoldingConstraintDevelopmentAccessGuard.require_access(
            snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            start=date(2018, 1, 1),
            end_exclusive=date(2022, 1, 1),
        )


def test_candidate_zero_is_baseline_and_cannot_suppress() -> None:
    assert _run("SPY", "ARCX", 0).candidate == 0
    with pytest.raises(ValidationError, match="cannot suppress"):
        _run("SPY", "ARCX", 0, mechanism=_mechanism(suppressed=1))


def test_candidate_two_comparison_uses_all_five_mechanism_criteria() -> None:
    baseline = _run("SPY", "ARCX", 0)
    candidate = _run(
        "SPY",
        "ARCX",
        2,
        mechanism=_mechanism(
            short_count=1,
            ratio="0.1",
            average_hold="21",
            turnover="0.9",
            cost="0.9",
            suppressed=2,
        ),
    )
    result = compare_candidate(baseline, candidate)
    assert result.support == "MECHANISM_DIRECTION_SUPPORTED"
    assert result.delta.suppressed_exit_count == 2


def test_candidate_three_comparison_reports_not_supported() -> None:
    result = compare_candidate(
        _run("SPY", "ARCX", 0),
        _run("SPY", "ARCX", 3, mechanism=_mechanism(turnover="1.1")),
    )
    assert result.support == "MECHANISM_DIRECTION_NOT_SUPPORTED"


def test_average_holding_decrease_is_implementation_anomaly() -> None:
    comparisons = tuple(
        compare_candidate(
            _run(
                cast(Literal["SPY", "QQQ", "IWM"], symbol),
                cast(Literal["ARCX", "XNAS"], exchange),
                0,
            ),
            _run(
                cast(Literal["SPY", "QQQ", "IWM"], symbol),
                cast(Literal["ARCX", "XNAS"], exchange),
                2,
                mechanism=_mechanism(average_hold="19"),
            ),
        )
        for symbol, exchange in SYMBOLS
    )
    assert all(
        item.support == "MECHANISM_IMPLEMENTATION_ANOMALY" for item in comparisons
    )
    with pytest.raises(ValueError, match="anomaly"):
        summarize_candidate(2, comparisons)


def test_raw_transition_identity_detects_difference() -> None:
    identity = RawTransitionIdentity(
        instrument="SPY",
        candidate_0=10,
        candidate_2=9,
        candidate_3=10,
        invariant=False,
    )
    assert not identity.invariant
    document = _values()
    identities = list(
        cast(tuple[RawTransitionIdentity, ...], document["raw_transition_identity"])
    )
    identities[0] = identity
    document["raw_transition_identity"] = tuple(identities)
    with pytest.raises(ValidationError, match="invariance"):
        finalize_evaluation(document)


@pytest.mark.parametrize(
    ("supports_two", "supports_three", "selected"),
    [(3, 0, 2), (0, 3, 3), (3, 3, 2), (1, 1, "NONE")],
)
def test_preregistered_selection_table(
    supports_two: int, supports_three: int, selected: object
) -> None:
    comparisons: list[CandidateComparison] = []
    for candidate, supported_count in ((2, supports_two), (3, supports_three)):
        for index, (symbol, exchange) in enumerate(SYMBOLS):
            baseline = _run(
                cast(Literal["SPY", "QQQ", "IWM"], symbol),
                cast(Literal["ARCX", "XNAS"], exchange),
                0,
            )
            candidate_metrics = _mechanism(
                turnover="1" if index < supported_count else "1.1",
                suppressed=1,
            )
            comparisons.append(
                compare_candidate(
                    baseline,
                    _run(
                        cast(Literal["SPY", "QQQ", "IWM"], symbol),
                        cast(Literal["ARCX", "XNAS"], exchange),
                        cast(Literal[2, 3], candidate),
                        mechanism=candidate_metrics,
                    ),
                )
            )
    frozen = tuple(comparisons)
    decisions = (summarize_candidate(2, frozen), summarize_candidate(3, frozen))
    assert select_candidate(decisions) == selected


def test_return_cannot_override_mechanism_selection() -> None:
    baseline = _run("SPY", "ARCX", 0, total_return="0.1")
    supported = _run("SPY", "ARCX", 2, total_return="-0.9")
    unsupported = _run(
        "SPY",
        "ARCX",
        3,
        mechanism=_mechanism(cost="2"),
        total_return="9",
    )
    assert compare_candidate(baseline, supported).support.endswith("SUPPORTED")
    assert compare_candidate(baseline, unsupported).support.endswith("NOT_SUPPORTED")


@pytest.mark.parametrize("candidate", [1, 4, 5, 20])
def test_candidate_expansion_is_rejected(candidate: int) -> None:
    document = _run("SPY", "ARCX", 0).model_dump(mode="json")
    document["candidate"] = candidate
    with pytest.raises(ValidationError):
        StrategyRunFacts.model_validate(document)


def test_evaluation_is_deterministic_and_replay_equal() -> None:
    first = finalize_evaluation(_values())
    second = finalize_evaluation(_values())
    assert first == second
    assert first.evaluation_hash == second.evaluation_hash
    document = first.model_dump(mode="json")
    replay = list(document["replay_strategy_runs"])
    replay[0]["result_hash"] = "b" * 64
    document["replay_strategy_runs"] = replay
    with pytest.raises(ValidationError, match="replay"):
        HoldingConstraintDevelopmentEvaluation.model_validate(document)


def test_evaluation_artifact_is_immutable_and_tamper_evident(tmp_path: Path) -> None:
    evaluation = finalize_evaluation(_values())
    store = HoldingConstraintDevelopmentEvaluationStore(tmp_path)
    store.write(evaluation)
    assert store.load() == evaluation
    store.path.write_text(
        store.path.read_text().replace('"provider_calls": 0', '"provider_calls": 1')
    )
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load()


def test_exact_matrix_logical_observation_and_safety_literals() -> None:
    evaluation = finalize_evaluation(_values())
    assert len(evaluation.formal_strategy_runs) == 9
    assert len(evaluation.formal_benchmark_runs) == 3
    assert evaluation.logical_observations == 1
    assert evaluation.validation_strategy_runs == 0
    assert evaluation.provider_calls == 0
    assert evaluation.year_2027_metadata_count == 0
    broken = _values()
    broken["formal_strategy_runs"] = _runs()[:-1]
    with pytest.raises(ValidationError, match="matrix"):
        finalize_evaluation(broken)


def test_suppressed_exit_is_evidence_not_an_independent_criterion() -> None:
    baseline = _run("SPY", "ARCX", 0)
    no_suppression = _run("SPY", "ARCX", 2, mechanism=_mechanism(suppressed=0))
    assert compare_candidate(baseline, no_suppression).support.endswith("SUPPORTED")
