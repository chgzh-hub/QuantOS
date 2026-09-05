"""Indicator-driven execution, determinism, and history isolation regressions."""

import asyncio
from datetime import timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from quantos.backtest import (
    BacktestClock,
    BacktestContext,
    BacktestEngine,
    BacktestHistory,
    HistoryBuffer,
    InvalidIndicatorPeriodError,
    TimestampBatch,
    simple_returns,
)
from quantos.core.enums import (
    BacktestRunStatus,
    OrderIntentType,
    OrderType,
    Side,
    Timeframe,
)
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
from tests.unit.backtest.test_history import priced_bar

KEY_A = InstrumentKey(symbol="TEST_A", exchange="TESTEX")
KEY_B = InstrumentKey(symbol="TEST_B", exchange="TESTEX")


class IndicatorDrivenTestStrategy(NoOpStrategy):
    """Synthetic fixed intent used only to verify indicator execution timing."""

    def __init__(self, version: StrategyVersion) -> None:
        self.version = version
        self.emitted = False
        self.observations: list[tuple[object, bool, Decimal | None]] = []

    async def on_bar(self, context: BacktestContext, current: Bar) -> None:
        latest = context.history.bars(KEY_A, 1)
        assert latest[-1] == current
        assert context.current_bar == current
        result = context.indicators.sma(KEY_A, 2)
        self.observations.append((result.timestamp, result.ready, result.value))
        if result.ready and not self.emitted:
            context.emit_order_intent(
                OrderIntent(
                    strategy_id=str(self.version.strategy_id),
                    symbol=current.symbol,
                    side=Side.BUY,
                    order_type=OrderType.MARKET,
                    intent_type=OrderIntentType.QUANTITY,
                    quantity=Decimal("1"),
                    created_at=current.timestamp,
                )
            )
            self.emitted = True


def test_indicator_driven_intent_waits_for_next_bar_and_is_deterministic(
    tmp_path: Path,
) -> None:
    third_time = SECOND_BAR_TIME + timedelta(hours=1)
    fixture = snapshot_fixture(
        tmp_path,
        bars=(
            bar(FIRST_BAR_TIME, Decimal("100")),
            bar(SECOND_BAR_TIME, Decimal("120")),
            bar(third_time, Decimal("130")),
        ),
    )
    version = make_strategy_version()
    config = make_config()
    engine = BacktestEngine(fixture.provider)
    first_strategy = IndicatorDrivenTestStrategy(version)
    second_strategy = IndicatorDrivenTestStrategy(version)
    first_input = make_run_input(version, fixture.snapshot, config)
    second_input = make_run_input(version, fixture.snapshot, config)

    first = asyncio.run(
        engine.execute(
            run_input=first_input,
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=first_strategy,
        )
    )
    second = asyncio.run(
        engine.execute(
            run_input=second_input,
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=second_strategy,
        )
    )

    assert first.result.status is BacktestRunStatus.SUCCEEDED
    assert first_strategy.observations == second_strategy.observations
    assert first_strategy.observations[0][1:] == (False, None)
    assert first_strategy.observations[1][1:] == (True, Decimal("110"))
    assert first.orders[0].intent_created_at == SECOND_BAR_TIME
    assert first.trades[0].trade.timestamp == third_time
    assert first.trades[0].trade.timestamp > first.orders[0].intent_created_at
    assert first.result.result_hash == second.result.result_hash
    assert first.trace == second.trace
    assert first.final_portfolio == second.final_portfolio


def test_instrument_histories_are_independent() -> None:
    second_time = FIRST_BAR_TIME + timedelta(days=1)
    buffer = HistoryBuffer((KEY_A, KEY_B), Timeframe.ONE_DAY)
    first_a = priced_bar(FIRST_BAR_TIME, "10")
    first_b = priced_bar(FIRST_BAR_TIME, "20", symbol="TEST_B")
    second_a = priced_bar(second_time, "11")
    buffer.append_batch(
        TimestampBatch(
            timestamp=FIRST_BAR_TIME,
            bars=(first_a, first_b),
        ),
        visible_at=FIRST_BAR_TIME,
    )
    buffer.append_batch(
        TimestampBatch(timestamp=second_time, bars=(second_a,)),
        visible_at=second_time,
    )
    clock = BacktestClock()
    clock.start()
    clock.advance_to(second_time)
    history = BacktestHistory(buffer, clock, lambda: None)

    assert history.bars(KEY_A, 10) == (first_a, second_a)
    assert history.bars(KEY_B, 10) == (first_b,)
    assert history.count(KEY_A) == 2
    assert history.count(KEY_B) == 1


def test_history_returns_utc_normalized_domain_bars() -> None:
    local_time = FIRST_BAR_TIME.astimezone(timezone(timedelta(hours=8)))
    local_bar = priced_bar(local_time, "10")
    buffer = HistoryBuffer((KEY_A,), Timeframe.ONE_DAY)
    buffer.append_batch(
        TimestampBatch(timestamp=local_bar.timestamp, bars=(local_bar,)),
        visible_at=FIRST_BAR_TIME,
    )
    clock = BacktestClock()
    clock.start()
    clock.advance_to(FIRST_BAR_TIME)
    returned = BacktestHistory(buffer, clock, lambda: None).bars(KEY_A, 1)[0]

    assert returned.timestamp == FIRST_BAR_TIME
    assert returned.timestamp.utcoffset() == timedelta(0)


def test_required_simple_return_example_is_decimal_exact() -> None:
    assert simple_returns((Decimal("100"), Decimal("110"), Decimal("99"))) == (
        Decimal("0.1"),
        Decimal("-0.1"),
    )


@pytest.mark.parametrize(
    "method_name",
    ["sma", "ema", "rolling_std", "rolling_high", "rolling_low", "period_return"],
)
@pytest.mark.parametrize("period", [0, -1, True])
def test_every_indicator_rejects_invalid_period(
    method_name: str,
    period: int,
) -> None:
    clock = BacktestClock()
    clock.start()
    clock.advance_to(FIRST_BAR_TIME)
    buffer = HistoryBuffer((KEY_A,), Timeframe.ONE_DAY)
    current = priced_bar(FIRST_BAR_TIME, "10")
    buffer.append_batch(
        TimestampBatch(timestamp=FIRST_BAR_TIME, bars=(current,)),
        visible_at=FIRST_BAR_TIME,
    )
    history = BacktestHistory(buffer, clock, lambda: None)
    from quantos.backtest import IndicatorService

    method = getattr(IndicatorService(history), method_name)
    with pytest.raises(InvalidIndicatorPeriodError):
        method(KEY_A, period)
