"""Research runtimes must not duplicate pending entry or exit orders."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from typing import cast
from uuid import UUID

from quantos.backtest import (
    BacktestContext,
    BacktestOrderRecord,
    BacktestOrders,
    BacktestPositionSnapshot,
    IndicatorResult,
)
from quantos.core.enums import OrderStatus, OrderType, Side, Timeframe
from quantos.core.models import Bar, Order, OrderIntent, Signal
from quantos.data.snapshot import InstrumentKey
from quantos.strategy.research import (
    SimpleTrendFilterParameters,
    SimpleTrendFilterResearch,
)

NOW = datetime(2026, 1, 7, 2, tzinfo=timezone.utc)


def bar(close: str) -> Bar:
    value = Decimal(close)
    return Bar(
        symbol="TEST_A",
        exchange="TESTEX",
        timestamp=NOW,
        open=value,
        high=value,
        low=value,
        close=value,
        volume=Decimal("1000"),
        timeframe=Timeframe.ONE_DAY,
    )


def pending(side: Side) -> BacktestOrderRecord:
    return BacktestOrderRecord(
        sequence=1,
        exchange="TESTEX",
        timeframe=Timeframe.ONE_DAY,
        intent_created_at=NOW,
        order=Order(
            order_intent_id=UUID(int=1),
            strategy_id=str(UUID(int=2)),
            symbol="TEST_A",
            side=side,
            order_type=OrderType.MARKET,
            quantity=Decimal("1"),
            filled_quantity=Decimal("0"),
            status=OrderStatus.CREATED,
            created_at=NOW,
            updated_at=NOW,
        ),
    )


class FixedIndicators:
    def __init__(self, value: Decimal) -> None:
        self._value = value

    def sma(self, instrument: InstrumentKey, period: int) -> IndicatorResult:
        return IndicatorResult(
            name="sma",
            value=self._value,
            ready=True,
            required_periods=period,
            available_periods=period,
            timestamp=NOW,
        )


class FakeContext:
    def __init__(
        self,
        *,
        pending_side: Side,
        position: BacktestPositionSnapshot | None,
        sma: Decimal,
    ) -> None:
        self.strategy_id = UUID(int=2)
        self.strategy_version = "1.0.0"
        self.orders = BacktestOrders(lambda: (pending(pending_side),), lambda: None)
        self.indicators = FixedIndicators(sma)
        self._position = position
        self.signals: list[Signal] = []
        self.intents: list[OrderIntent] = []

    def get_position(
        self, symbol: str, exchange: str | None = None
    ) -> BacktestPositionSnapshot | None:
        return self._position

    def emit_signal(self, signal: Signal) -> None:
        self.signals.append(signal)

    def emit_order_intent(self, intent: OrderIntent) -> None:
        self.intents.append(intent)


def runtime() -> SimpleTrendFilterResearch:
    return SimpleTrendFilterResearch(
        SimpleTrendFilterParameters(
            sma_period=3,
            quantity=Decimal("1"),
        )
    )


def test_pending_buy_prevents_duplicate_entry() -> None:
    context = FakeContext(
        pending_side=Side.BUY,
        position=None,
        sma=Decimal("100"),
    )

    asyncio.run(runtime().on_bar(cast(BacktestContext, context), bar("104")))

    assert context.signals == []
    assert context.intents == []


def test_pending_sell_prevents_duplicate_exit() -> None:
    position = BacktestPositionSnapshot(
        symbol="TEST_A",
        exchange="TESTEX",
        quantity=Decimal("1"),
        average_price=Decimal("106"),
        market_price=Decimal("95"),
        unrealized_pnl=Decimal("-11"),
        realized_pnl=Decimal("0"),
    )
    context = FakeContext(
        pending_side=Side.SELL,
        position=position,
        sma=Decimal("100"),
    )

    asyncio.run(runtime().on_bar(cast(BacktestContext, context), bar("95")))

    assert context.signals == []
    assert context.intents == []
