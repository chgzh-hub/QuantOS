"""Synthetic safety and selection tests for M1-19."""

import asyncio
from decimal import Decimal
from pathlib import Path
from typing import Literal, cast
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.backtest import BacktestDataFeed, BacktestInstrumentScope
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.hypothesis_development_protocol import (
    CONFIRMATION_CANDIDATES,
    DEVELOPMENT_SNAPSHOT_HASH,
    VALIDATION_SNAPSHOT_HASH,
    HypothesisDevelopmentProtocol,
    ProtocolRange,
    ValidationAccessGuard,
)
from quantos.research.signal_persistence_development_artifacts import (
    SignalPersistenceDevelopmentEvaluationStore,
)
from quantos.research.signal_persistence_development_models import (
    BenchmarkRunFacts,
    CandidateComparison,
    EconomicMetrics,
    MechanismMetrics,
    SignalPersistenceDevelopmentEvaluation,
    StrategyRunFacts,
    compare_candidate,
    finalize_evaluation,
    select_candidate,
    summarize_candidate,
)
from quantos.strategy.runtime import (
    StrategyParameterBinder,
    StrategyParameterBindingError,
)
from tests.fixtures.strategy_runtime import make_definition, make_specification
from tests.unit.backtest.helpers import (
    FIRST_BAR_TIME,
    make_bar,
    make_config,
    snapshot_fixture,
)

SHA = "a" * 64
SYMBOLS = (("SPY", "ARCX"), ("QQQ", "XNAS"), ("IWM", "ARCX"))


def _mechanism(
    *, transitions: int = 10, ratio: str = "0.2", turnover: str = "1"
) -> MechanismMetrics:
    return MechanismMetrics(
        regime_transitions=transitions,
        short_cycle_count=2,
        short_cycle_ratio=Decimal(ratio),
        round_trip_count=5,
        average_holding_duration=Decimal("20"),
        turnover=Decimal(turnover),
        execution_cost=Decimal(turnover),
        time_invested=Decimal("0.5"),
        average_capital_deployed=Decimal("0.49"),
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
    candidate: Literal[1, 2, 3],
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
            cast(Literal[1, 2, 3], candidate),
        )
        for symbol, exchange in SYMBOLS
        for candidate in (1, 2, 3)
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
            by_key[(cast(Literal["SPY", "QQQ", "IWM"], symbol), 1)],
            by_key[
                (
                    cast(Literal["SPY", "QQQ", "IWM"], symbol),
                    cast(Literal[1, 2, 3], candidate),
                )
            ],
        )
        for candidate in (2, 3)
        for symbol, _ in SYMBOLS
    )


def _evaluation_values() -> dict[str, object]:
    runs = _runs()
    benchmarks = _benchmarks()
    comparisons = _comparisons(runs)
    decisions = (
        summarize_candidate(2, comparisons),
        summarize_candidate(3, comparisons),
    )
    return {
        "protocol_hash": SHA,
        "hypothesis_hash": SHA,
        "foundation_binding_hash": SHA,
        "development_snapshot_hash": SHA,
        "strategy_version_id": UUID(int=1),
        "candidate_parameter_hashes": (SHA, SHA, SHA),
        "universe": ("SPY", "QQQ", "IWM"),
        "formal_strategy_runs": runs,
        "formal_benchmark_runs": benchmarks,
        "replay_strategy_runs": runs,
        "replay_benchmark_runs": benchmarks,
        "comparisons": comparisons,
        "candidate_decisions": decisions,
        "selected_candidate": select_candidate(decisions),
        "selection_reason": "pre-registered mechanism rule",
        "development_state": "OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT",
        "validation_state": "VALIDATION_RESERVED_UNOPENED",
        "validation_strategy_runs": 0,
        "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
        "year_2027_metadata_count": 0,
        "provider_calls": 0,
        "code_provenance": "git:test",
    }


def test_candidate_set_and_snapshot_guards_are_frozen() -> None:
    protocol = HypothesisDevelopmentProtocol.create(code_provenance="git:test")
    assert CONFIRMATION_CANDIDATES == (1, 2, 3)
    assert tuple(item.confirmation_bars for item in protocol.candidates) == (1, 2, 3)
    ValidationAccessGuard.require_development_access(
        snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
        range_=ProtocolRange.model_validate(
            {"start": "2010-01-01", "end_exclusive": "2018-01-01"}
        ),
    )
    with pytest.raises(ResearchProtocolError, match="Validation"):
        ValidationAccessGuard.require_development_access(
            snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            range_=ProtocolRange.model_validate(
                {"start": "2018-01-01", "end_exclusive": "2022-01-01"}
            ),
        )


def test_parameter_override_is_typed_bounded_and_secret_safe() -> None:
    binder = StrategyParameterBinder()
    definition = make_definition()
    specification = make_specification()
    changed = binder.bind(specification, definition, overrides={"counter_limit": 4})
    baseline = binder.bind(specification, definition)
    assert changed.parameter_hash != baseline.parameter_hash
    with pytest.raises(StrategyParameterBindingError, match="undeclared"):
        binder.bind(specification, definition, overrides={"unknown": 1})
    with pytest.raises(StrategyParameterBindingError, match="Credentials"):
        binder.bind(specification, definition, overrides={"api_key": "forbidden"})


def test_single_instrument_scope_filters_snapshot(tmp_path: Path) -> None:
    fixture = snapshot_fixture(
        tmp_path,
        bars=(make_bar("TEST_A", FIRST_BAR_TIME), make_bar("TEST_B", FIRST_BAR_TIME)),
    )
    config = make_config(
        instrument_scope=BacktestInstrumentScope(symbol="test_a", exchange="testex")
    )
    prepared = asyncio.run(
        BacktestDataFeed(fixture.provider).prepare(
            snapshot=fixture.snapshot, config=config
        )
    )
    assert {(bar.symbol, bar.exchange) for bar in prepared.bars} == {
        ("TEST_A", "TESTEX")
    }
    assert prepared.instruments[0].symbol == "TEST_A"


def test_equality_is_supported_and_return_cannot_override() -> None:
    baseline = _run("SPY", "ARCX", 1, total_return="0.1")
    equal = _run("SPY", "ARCX", 2, total_return="-0.9")
    worse = _run(
        "SPY",
        "ARCX",
        3,
        mechanism=_mechanism(transitions=11),
        total_return="9",
    )
    assert compare_candidate(baseline, equal).support.endswith("SUPPORTED")
    assert compare_candidate(baseline, worse).support.endswith("NOT_SUPPORTED")


@pytest.mark.parametrize(
    ("supports_two", "supports_three", "selected"),
    [
        (3, 3, 2),
        (2, 0, 2),
        (0, 2, 3),
        (1, 1, "NONE"),
    ],
)
def test_two_of_three_and_selection_preference(
    supports_two: int, supports_three: int, selected: object
) -> None:
    comparisons: list[CandidateComparison] = []
    for candidate, count in ((2, supports_two), (3, supports_three)):
        for index, (symbol, exchange) in enumerate(SYMBOLS):
            baseline = _run(
                cast(Literal["SPY", "QQQ", "IWM"], symbol),
                cast(Literal["ARCX", "XNAS"], exchange),
                1,
            )
            mechanism = _mechanism(transitions=10 if index < count else 11)
            changed = _run(
                cast(Literal["SPY", "QQQ", "IWM"], symbol),
                cast(Literal["ARCX", "XNAS"], exchange),
                cast(Literal[2, 3], candidate),
                mechanism=mechanism,
            )
            comparisons.append(compare_candidate(baseline, changed))
    frozen = tuple(comparisons)
    decisions = (summarize_candidate(2, frozen), summarize_candidate(3, frozen))
    assert select_candidate(decisions) == selected


def test_evaluation_is_deterministic_and_replay_must_match() -> None:
    values = _evaluation_values()
    first = finalize_evaluation(values)
    second = finalize_evaluation(values)
    assert first == second
    assert first.evaluation_id == second.evaluation_id
    assert first.evaluation_hash == second.evaluation_hash
    document = first.model_dump(mode="json")
    replay = list(document["replay_strategy_runs"])
    replay[0]["result_hash"] = "b" * 64
    document["replay_strategy_runs"] = replay
    with pytest.raises(ValidationError, match="replay"):
        SignalPersistenceDevelopmentEvaluation.model_validate(document)


def test_evaluation_artifact_reload_and_tamper_detection(tmp_path: Path) -> None:
    evaluation = finalize_evaluation(_evaluation_values())
    store = SignalPersistenceDevelopmentEvaluationStore(tmp_path)
    store.write(evaluation)
    assert store.load() == evaluation
    content = store.path.read_text()
    store.path.write_text(
        content.replace('"provider_calls": 0', '"provider_calls": 1')
    )
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load()


def test_evaluation_rejects_side_effects_and_incomplete_matrix() -> None:
    values = _evaluation_values()
    values["formal_strategy_runs"] = _runs()[:-1]
    with pytest.raises(ValidationError, match="matrix"):
        finalize_evaluation(values)
    clean = _evaluation_values()
    clean["provider_calls"] = 1
    with pytest.raises(ValidationError):
        finalize_evaluation(clean)
    touched = _evaluation_values()
    touched["year_2027_metadata_count"] = 1
    with pytest.raises(ValidationError):
        finalize_evaluation(touched)
