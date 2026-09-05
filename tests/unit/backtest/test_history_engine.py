"""Engine integration tests for batch visibility and pre-start warmup."""

import asyncio
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from quantos.backtest import (
    BacktestContext,
    BacktestEngine,
    BacktestExecution,
    BacktestHistory,
)
from quantos.core.enums import BacktestRunStatus, OrderIntentType, OrderType, Side
from quantos.core.models import Bar, OrderIntent, StrategyVersion
from quantos.data.snapshot import InstrumentKey
from tests.unit.backtest.helpers import (
    FIRST_BAR_TIME,
    SECOND_BAR_TIME,
    NoOpStrategy,
    make_config,
    make_run_input,
    make_strategy_version,
    snapshot_fixture,
)
from tests.unit.backtest.test_engine_execution import bar

KEY_A = InstrumentKey(symbol="TEST_A", exchange="TESTEX")
KEY_B = InstrumentKey(symbol="TEST_B", exchange="TESTEX")


class BatchHistoryProbe(NoOpStrategy):
    def __init__(self) -> None:
        self.callbacks: list[tuple[str, object]] = []
        self.visible_b: list[tuple[str, tuple[object, ...]]] = []

    async def on_bar(self, context: BacktestContext, current: Bar) -> None:
        self.callbacks.append((current.symbol, current.timestamp))
        visible = context.history.bars(KEY_B, 10)
        self.visible_b.append(
            (current.symbol, tuple(item.timestamp for item in visible))
        )


def run(
    tmp_path: Path,
    strategy: NoOpStrategy,
    *,
    bars: tuple[Bar, ...],
    start: datetime | None = None,
) -> BacktestExecution:
    fixture = snapshot_fixture(tmp_path, bars=bars)
    version = make_strategy_version()
    config = make_config(**({} if start is None else {"start": start}))
    return asyncio.run(
        BacktestEngine(fixture.provider).execute(
            run_input=make_run_input(version, fixture.snapshot, config),
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=strategy,
        )
    )


def test_same_timestamp_batch_is_fully_visible_without_future_bars(
    tmp_path: Path,
) -> None:
    strategy = BatchHistoryProbe()
    result = run(
        tmp_path,
        strategy,
        bars=(
            bar(FIRST_BAR_TIME, Decimal("100"), symbol="TEST_B"),
            bar(FIRST_BAR_TIME, Decimal("90"), symbol="TEST_A"),
            bar(SECOND_BAR_TIME, Decimal("110"), symbol="TEST_B"),
            bar(SECOND_BAR_TIME, Decimal("95"), symbol="TEST_A"),
        ),
    )

    assert result.result.status is BacktestRunStatus.SUCCEEDED
    assert strategy.callbacks == [
        ("TEST_A", FIRST_BAR_TIME),
        ("TEST_B", FIRST_BAR_TIME),
        ("TEST_A", SECOND_BAR_TIME),
        ("TEST_B", SECOND_BAR_TIME),
    ]
    assert strategy.visible_b[0] == ("TEST_A", (FIRST_BAR_TIME,))
    assert strategy.visible_b[1] == ("TEST_B", (FIRST_BAR_TIME,))
    assert strategy.visible_b[2] == (
        "TEST_A",
        (FIRST_BAR_TIME, SECOND_BAR_TIME),
    )
    assert len(result.equity_points) == 2


class WarmupProbe(NoOpStrategy):
    def __init__(self) -> None:
        self.callback_times: list[object] = []
        self.visible_closes: tuple[Decimal, ...] = ()

    async def on_bar(self, context: BacktestContext, current: Bar) -> None:
        self.callback_times.append(current.timestamp)
        self.visible_closes = tuple(
            item.close for item in context.history.bars(KEY_A, 10)
        )


def test_pre_start_bars_warm_history_without_execution_side_effects(
    tmp_path: Path,
) -> None:
    strategy = WarmupProbe()
    result = run(
        tmp_path,
        strategy,
        bars=(
            bar(FIRST_BAR_TIME, Decimal("100")),
            bar(SECOND_BAR_TIME, Decimal("120")),
        ),
        start=SECOND_BAR_TIME,
    )

    assert result.result.status is BacktestRunStatus.SUCCEEDED
    assert strategy.callback_times == [SECOND_BAR_TIME]
    assert strategy.visible_closes == (Decimal("100"), Decimal("120"))
    assert result.result.processed_bars == 1
    assert result.orders == ()
    assert result.trades == ()
    assert len(result.equity_points) == 1
    assert {entry.timestamp for entry in result.trace} == {SECOND_BAR_TIME}


class StartHistoryAccess(NoOpStrategy):
    async def on_start(self, context: BacktestContext) -> None:
        context.history.bars(KEY_A, 1)


class FinishRetainedHistoryAccess(NoOpStrategy):
    def __init__(self) -> None:
        self.retained: BacktestHistory | None = None

    async def on_bar(self, context: BacktestContext, current: Bar) -> None:
        self.retained = context.history

    async def on_finish(self, context: BacktestContext) -> None:
        assert self.retained is not None
        self.retained.bars(KEY_A, 1)


def test_history_access_on_start_fails_run_safely(tmp_path: Path) -> None:
    result = run(
        tmp_path,
        StartHistoryAccess(),
        bars=(bar(FIRST_BAR_TIME, Decimal("100")),),
    )

    assert result.result.status is BacktestRunStatus.FAILED
    assert result.result.processed_bars == 0
    assert result.result.error_message == "A strategy callback failed safely."


def test_retained_history_access_on_finish_fails_run_safely(tmp_path: Path) -> None:
    result = run(
        tmp_path,
        FinishRetainedHistoryAccess(),
        bars=(bar(FIRST_BAR_TIME, Decimal("100")),),
    )

    assert result.result.status is BacktestRunStatus.FAILED
    assert result.result.processed_bars == 1


class SubmitBFromA(NoOpStrategy):
    def __init__(self, version: StrategyVersion) -> None:
        self.version = version
        self.market_price_seen_from_a: Decimal | None = None

    async def on_bar(self, context: BacktestContext, current: Bar) -> None:
        if current.timestamp == FIRST_BAR_TIME and current.symbol == "TEST_A":
            context.emit_order_intent(
                OrderIntent(
                    strategy_id=str(self.version.strategy_id),
                    symbol="TEST_B",
                    side=Side.BUY,
                    order_type=OrderType.MARKET,
                    intent_type=OrderIntentType.QUANTITY,
                    quantity=Decimal("1"),
                    created_at=current.timestamp,
                )
            )
        if current.timestamp == SECOND_BAR_TIME and current.symbol == "TEST_A":
            position = context.get_position("TEST_B", "TESTEX")
            assert position is not None
            self.market_price_seen_from_a = position.market_price


def test_same_batch_order_waits_and_all_marks_precede_callbacks(
    tmp_path: Path,
) -> None:
    version = make_strategy_version()
    strategy = SubmitBFromA(version)
    result = run(
        tmp_path,
        strategy,
        bars=(
            bar(FIRST_BAR_TIME, Decimal("90"), symbol="TEST_A"),
            bar(FIRST_BAR_TIME, Decimal("100"), symbol="TEST_B"),
            bar(SECOND_BAR_TIME, Decimal("95"), symbol="TEST_A"),
            bar(SECOND_BAR_TIME, Decimal("220"), symbol="TEST_B"),
        ),
    )

    assert result.result.status is BacktestRunStatus.SUCCEEDED
    assert len(result.trades) == 1
    assert result.trades[0].trade.timestamp == SECOND_BAR_TIME
    assert result.trades[0].trade.price == Decimal("220")
    assert strategy.market_price_seen_from_a == Decimal("220")
