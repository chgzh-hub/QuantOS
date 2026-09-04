"""Backtest engine lifecycle, gates, determinism, and safety tests."""

import asyncio
import hashlib
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest

from quantos.backtest import (
    BacktestEngine,
    BacktestExecution,
    BacktestSnapshotError,
    BacktestStrategy,
    BacktestStrategyError,
)
from quantos.backtest.context import BacktestContext
from quantos.core.enums import BacktestRunStatus, StrategyStatus
from quantos.core.models import Bar, StrategyVersion
from quantos.data.snapshot import DatasetComponentType
from tests.unit.backtest.helpers import (
    CountingStrategy,
    FailingStrategy,
    IntentEmittingTestStrategy,
    NoOpStrategy,
    SignalEmittingTestStrategy,
    make_bar,
    make_config,
    make_run_input,
    make_strategy_version,
    snapshot_fixture,
)


def execute(
    tmp_path: Path,
    strategy: BacktestStrategy,
    *,
    version_status: StrategyStatus = StrategyStatus.TESTING,
) -> BacktestExecution:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version(version_status)
    run_input = make_run_input(version, fixture.snapshot, make_config())
    return asyncio.run(
        BacktestEngine(fixture.provider).execute(
            run_input=run_input,
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=strategy,
        )
    )


def test_noop_success_has_counts_but_no_fake_trading_outputs(tmp_path: Path) -> None:
    execution = execute(tmp_path, NoOpStrategy())
    result = execution.result

    assert result.status is BacktestRunStatus.SUCCEEDED
    assert result.processed_bars == 2
    assert result.emitted_signals == 0
    assert result.emitted_order_intents == 0
    assert result.result_hash is not None
    assert not hasattr(result, "orders")
    assert not hasattr(result, "trades")
    assert not hasattr(result, "pnl")


def test_lifecycle_called_once_and_once_per_bar_in_deterministic_order(
    tmp_path: Path,
) -> None:
    fixture = snapshot_fixture(
        tmp_path,
        bars=(
            make_bar("TEST_B"),
            make_bar("TEST_A"),
        ),
    )
    version = make_strategy_version()
    strategy = CountingStrategy()

    result = asyncio.run(
        BacktestEngine(fixture.provider).run(
            run_input=make_run_input(version, fixture.snapshot, make_config()),
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=strategy,
        )
    )

    assert result.status is BacktestRunStatus.SUCCEEDED
    assert strategy.started == 1
    assert strategy.finished == 1
    assert [item[2] for item in strategy.bars] == ["TEST_A", "TEST_B"]


@pytest.mark.parametrize(
    ("factory", "field"),
    [
        (SignalEmittingTestStrategy, "emitted_signals"),
        (IntentEmittingTestStrategy, "emitted_order_intents"),
    ],
)
def test_signal_and_intent_collectors_preserve_outputs(
    tmp_path: Path, factory: Callable[[StrategyVersion], BacktestStrategy], field: str
) -> None:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version()
    strategy = factory(version)
    execution = asyncio.run(
        BacktestEngine(fixture.provider).execute(
            run_input=make_run_input(version, fixture.snapshot, make_config()),
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=strategy,
        )
    )

    assert getattr(execution.result, field) == 2
    assert len(execution.signals) + len(execution.order_intents) == 2


@pytest.mark.parametrize(
    ("callback", "processed", "finished"),
    [
        ("on_start", 0, 0),
        ("on_bar", 1, 0),
        ("on_finish", 2, 1),
    ],
)
def test_callback_failure_returns_safe_failed_result_and_stops(
    tmp_path: Path, callback: str, processed: int, finished: int
) -> None:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version()
    strategy = FailingStrategy(callback, fail_on_bar=2)

    result = asyncio.run(
        BacktestEngine(fixture.provider).run(
            run_input=make_run_input(version, fixture.snapshot, make_config()),
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=strategy,
        )
    )

    assert result.status is BacktestRunStatus.FAILED
    assert result.processed_bars == processed
    assert strategy.finished == finished
    assert result.result_hash is None
    assert result.error_code == "strategy_execution_failed"
    assert result.error_message == "A strategy callback failed safely."
    assert "password" not in result.error_message
    assert "abc" not in result.error_message


@pytest.mark.parametrize("status", [StrategyStatus.DRAFT, StrategyStatus.ARCHIVED])
def test_draft_and_archived_versions_cannot_start(
    tmp_path: Path, status: StrategyStatus
) -> None:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version(status)

    with pytest.raises(BacktestStrategyError, match="status"):
        asyncio.run(
            BacktestEngine(fixture.provider).run(
                run_input=make_run_input(version, fixture.snapshot, make_config()),
                snapshot=fixture.snapshot,
                strategy_version=version,
                strategy=NoOpStrategy(),
            )
        )


@pytest.mark.parametrize(
    "status",
    [
        StrategyStatus.TESTING,
        StrategyStatus.BACKTESTED,
        StrategyStatus.PAPER,
        StrategyStatus.APPROVED,
        StrategyStatus.PAUSED,
    ],
)
def test_complete_governed_states_may_backtest(
    tmp_path: Path, status: StrategyStatus
) -> None:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version(status)

    result = asyncio.run(
        BacktestEngine(fixture.provider).run(
            run_input=make_run_input(version, fixture.snapshot, make_config()),
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=NoOpStrategy(),
        )
    )

    assert result.status is BacktestRunStatus.SUCCEEDED


def test_incomplete_strategy_provenance_is_rejected(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version(code_hash=None)
    complete = make_strategy_version()
    run_input = make_run_input(complete, fixture.snapshot, make_config())

    with pytest.raises(BacktestStrategyError, match="incomplete"):
        asyncio.run(
            BacktestEngine(fixture.provider).run(
                run_input=run_input,
                snapshot=fixture.snapshot,
                strategy_version=version,
                strategy=NoOpStrategy(),
            )
        )


def test_strategy_provenance_mismatch_is_rejected(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version()
    run_input = make_run_input(version, fixture.snapshot, make_config()).model_copy(
        update={"strategy_code_hash": "f" * 64}
    )

    with pytest.raises(BacktestStrategyError, match="provenance"):
        asyncio.run(
            BacktestEngine(fixture.provider).run(
                run_input=run_input,
                snapshot=fixture.snapshot,
                strategy_version=version,
                strategy=NoOpStrategy(),
            )
        )


def test_snapshot_tamper_fails_before_on_start(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version()
    strategy = CountingStrategy()
    component = next(
        item
        for item in fixture.snapshot.components
        if item.component_type is DatasetComponentType.BAR_FILE
    )
    fixture.store.component_path(component).write_bytes(b"tampered")

    with pytest.raises(BacktestSnapshotError, match="before strategy startup"):
        asyncio.run(
            BacktestEngine(fixture.provider).run(
                run_input=make_run_input(version, fixture.snapshot, make_config()),
                snapshot=fixture.snapshot,
                strategy_version=version,
                strategy=strategy,
            )
        )
    assert strategy.started == 0


def test_same_input_has_same_result_hash_trace_and_counts(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version()
    first_input = make_run_input(version, fixture.snapshot, make_config())
    second_input = make_run_input(version, fixture.snapshot, make_config())
    engine = BacktestEngine(fixture.provider)

    first = asyncio.run(
        engine.execute(
            run_input=first_input,
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=SignalEmittingTestStrategy(version),
        )
    )
    second = asyncio.run(
        engine.execute(
            run_input=second_input,
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=SignalEmittingTestStrategy(version),
        )
    )

    assert first_input.run_id != second_input.run_id
    assert first_input.input_hash == second_input.input_hash
    assert first.result.result_hash == second.result.result_hash
    assert first.trace == second.trace
    assert first.result.processed_bars == second.result.processed_bars
    assert first.result.emitted_signals == second.result.emitted_signals
    assert first.result.emitted_order_intents == second.result.emitted_order_intents


class FutureReadingProbe(NoOpStrategy):
    """Test-only proof that runtime exposes no provider or future Bar list."""

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        assert context.current_bar is bar
        assert not hasattr(context, "data_provider")
        assert not hasattr(context, "future_bars")
        assert isinstance(context.current_time, datetime)


def test_strategy_receives_only_current_bar_not_future_data(tmp_path: Path) -> None:
    result = execute(tmp_path, FutureReadingProbe()).result

    assert result.status is BacktestRunStatus.SUCCEEDED


def test_run_does_not_modify_snapshot_or_datahub_files(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version()

    def file_hashes() -> dict[str, str]:
        return {
            str(path.relative_to(tmp_path)): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in sorted(tmp_path.rglob("*"))
            if path.is_file()
        }

    before = file_hashes()
    result = asyncio.run(
        BacktestEngine(fixture.provider).run(
            run_input=make_run_input(version, fixture.snapshot, make_config()),
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=NoOpStrategy(),
        )
    )

    assert result.status is BacktestRunStatus.SUCCEEDED
    assert file_hashes() == before
