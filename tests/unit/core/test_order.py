"""Tests for order intents and order facts."""

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from quantos.core.enums import (
    OrderIntentType,
    OrderStatus,
    OrderType,
    Side,
)
from quantos.core.models import Order, OrderIntent

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def intent(**changes: object) -> OrderIntent:
    values: dict[str, object] = {
        "strategy_id": "momentum",
        "symbol": "AAPL",
        "side": Side.BUY,
        "order_type": OrderType.MARKET,
        "intent_type": OrderIntentType.QUANTITY,
        "created_at": NOW,
        "quantity": "10",
    }
    values.update(changes)
    return OrderIntent.model_validate(values)


def order(**changes: object) -> Order:
    values: dict[str, object] = {
        "order_intent_id": uuid4(),
        "strategy_id": "momentum",
        "symbol": "AAPL",
        "side": Side.BUY,
        "order_type": OrderType.MARKET,
        "quantity": "10",
        "filled_quantity": "0",
        "status": OrderStatus.CREATED,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(changes)
    return Order.model_validate(values)


def test_quantity_intent_is_valid_and_gets_uuid() -> None:
    value = intent()

    assert isinstance(value.order_intent_id, UUID)
    assert value.quantity is not None


def test_quantity_intent_rejects_non_positive_quantity() -> None:
    with pytest.raises(ValidationError):
        intent(quantity="0")


def test_target_position_allows_zero_for_long_only_flat_target() -> None:
    value = intent(
        intent_type=OrderIntentType.TARGET_POSITION,
        quantity=None,
        target_quantity="0",
    )

    assert value.target_quantity == 0


def test_target_percent_accepts_unit_interval() -> None:
    value = intent(
        intent_type=OrderIntentType.TARGET_PERCENT,
        quantity=None,
        target_percent="0.25",
    )

    assert value.target_percent is not None


@pytest.mark.parametrize("target_percent", ["-0.01", "1.01"])
def test_target_percent_rejects_out_of_range(target_percent: str) -> None:
    with pytest.raises(ValidationError):
        intent(
            intent_type=OrderIntentType.TARGET_PERCENT,
            quantity=None,
            target_percent=target_percent,
        )


def test_limit_intent_requires_positive_limit_price() -> None:
    with pytest.raises(ValidationError):
        intent(order_type=OrderType.LIMIT)
    with pytest.raises(ValidationError):
        intent(order_type=OrderType.LIMIT, limit_price="0")

    assert intent(order_type=OrderType.LIMIT, limit_price="99.5").limit_price


def test_intent_rejects_fields_that_do_not_match_type() -> None:
    with pytest.raises(ValidationError):
        intent(target_quantity="10")


def test_intent_rejects_naive_created_at() -> None:
    with pytest.raises(ValidationError):
        intent(created_at=datetime(2026, 1, 1))


def test_market_and_limit_orders_are_valid() -> None:
    assert isinstance(order().order_id, UUID)
    assert order(order_type=OrderType.LIMIT, limit_price="99").limit_price


def test_limit_order_requires_limit_price() -> None:
    with pytest.raises(ValidationError):
        order(order_type=OrderType.LIMIT)


@pytest.mark.parametrize(
    ("field", "invalid"),
    [
        ("quantity", "0"),
        ("filled_quantity", "-1"),
        ("limit_price", "0"),
    ],
)
def test_order_rejects_invalid_precise_values(field: str, invalid: str) -> None:
    with pytest.raises(ValidationError):
        order(**{field: invalid})


def test_order_rejects_overfill() -> None:
    with pytest.raises(ValidationError):
        order(filled_quantity="11")


def test_order_rejects_updated_at_before_created_at() -> None:
    with pytest.raises(ValidationError):
        order(updated_at=NOW - timedelta(seconds=1))
