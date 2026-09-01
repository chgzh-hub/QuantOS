"""Tests for completed trade facts."""

from datetime import datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from quantos.core.enums import Side
from quantos.core.models import Trade


def trade(**changes: object) -> Trade:
    values: dict[str, object] = {
        "order_id": uuid4(),
        "symbol": "AAPL",
        "side": Side.BUY,
        "quantity": "3",
        "price": "100.1",
        "commission": "0.25",
    }
    values.update(changes)
    return Trade.model_validate(values)


def test_trade_represents_completed_fill() -> None:
    value = trade()

    assert value.price == Decimal("100.1")
    assert not hasattr(value, "submit")


@pytest.mark.parametrize(
    ("field", "invalid"),
    [("quantity", "0"), ("price", "0"), ("commission", "-0.01")],
)
def test_trade_rejects_invalid_values(field: str, invalid: str) -> None:
    with pytest.raises(ValidationError):
        trade(**{field: invalid})


def test_trade_rejects_naive_timestamp() -> None:
    with pytest.raises(ValidationError):
        trade(timestamp=datetime(2026, 1, 1))
