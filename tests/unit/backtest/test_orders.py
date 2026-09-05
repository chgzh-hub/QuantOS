"""Read-only pending simulated-order facade tests."""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.backtest import (
    BacktestContextPhaseError,
    BacktestOrderRecord,
    BacktestOrders,
)
from quantos.core.enums import OrderStatus, OrderType, Side, Timeframe
from quantos.core.models import Order
from quantos.data.snapshot import InstrumentKey

NOW = datetime(2026, 1, 5, 2, tzinfo=timezone.utc)


def order_record(
    *,
    sequence: int,
    symbol: str = "TEST_A",
    side: Side = Side.BUY,
    status: OrderStatus = OrderStatus.CREATED,
) -> BacktestOrderRecord:
    quantity = Decimal("2")
    return BacktestOrderRecord(
        sequence=sequence,
        exchange="TESTEX",
        timeframe=Timeframe.ONE_DAY,
        intent_created_at=NOW,
        order=Order(
            order_id=UUID(int=sequence),
            order_intent_id=UUID(int=sequence + 100),
            strategy_id="synthetic-test",
            symbol=symbol,
            side=side,
            order_type=OrderType.MARKET,
            quantity=quantity,
            filled_quantity=(
                quantity if status is OrderStatus.FILLED else Decimal("0")
            ),
            status=status,
            created_at=NOW,
            updated_at=NOW,
        ),
    )


def facade(
    records: tuple[BacktestOrderRecord, ...], *, active: bool = True
) -> BacktestOrders:
    def guard() -> None:
        if not active:
            raise BacktestContextPhaseError(
                "Pending orders may be accessed only during on_bar."
            )

    return BacktestOrders(lambda: records, guard)


def test_pending_views_are_filtered_and_immutable() -> None:
    orders = facade(
        (
            order_record(sequence=1),
            order_record(sequence=2, status=OrderStatus.FILLED),
            order_record(sequence=3, status=OrderStatus.REJECTED),
            order_record(sequence=4, status=OrderStatus.CANCELLED),
        )
    )

    assert len(orders.pending) == 1
    assert orders.pending[0].status is OrderStatus.CREATED
    assert orders.pending[0].quantity == Decimal("2")
    with pytest.raises(ValidationError):
        orders.pending[0].quantity = Decimal("3")
    assert not hasattr(orders, "cancel")
    assert not hasattr(orders, "modify")


def test_has_pending_is_instrument_and_side_specific() -> None:
    orders = facade(
        (
            order_record(sequence=1, side=Side.BUY),
            order_record(sequence=2, symbol="TEST_B", side=Side.SELL),
        )
    )
    first = InstrumentKey(symbol="TEST_A", exchange="TESTEX")
    second = InstrumentKey(symbol="TEST_B", exchange="TESTEX")

    assert orders.has_pending(first)
    assert orders.has_pending(first, Side.BUY)
    assert not orders.has_pending(first, Side.SELL)
    assert orders.has_pending(second, Side.SELL)
    assert not orders.has_pending(
        InstrumentKey(symbol="TEST_A", exchange="OTHER"), Side.BUY
    )


def test_pending_orders_are_callback_scoped() -> None:
    orders = facade((order_record(sequence=1),), active=False)

    with pytest.raises(BacktestContextPhaseError, match="only during on_bar"):
        orders.has_pending(InstrumentKey(symbol="TEST_A", exchange="TESTEX"))
