"""Tests for position snapshots."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from quantos.core.enums import PositionSide
from quantos.core.models import Position


def position(**changes: object) -> Position:
    values: dict[str, object] = {
        "symbol": "AAPL",
        "quantity": "10",
        "average_price": "100",
        "market_price": "95",
        "unrealized_pnl": "-50",
        "realized_pnl": "-10",
        "position_side": PositionSide.LONG,
    }
    values.update(changes)
    return Position.model_validate(values)


def test_position_allows_negative_pnl() -> None:
    value = position()

    assert value.unrealized_pnl == Decimal("-50")
    assert value.realized_pnl == Decimal("-10")


@pytest.mark.parametrize("field", ["average_price", "market_price"])
def test_position_rejects_negative_prices(field: str) -> None:
    with pytest.raises(ValidationError):
        position(**{field: "-0.01"})


def test_signed_quantity_matches_position_side() -> None:
    short = position(quantity="-3", position_side=PositionSide.SHORT)
    net = position(quantity="-3", position_side=PositionSide.NET)

    assert short.quantity == Decimal("-3")
    assert net.quantity == Decimal("-3")
    with pytest.raises(ValidationError):
        position(quantity="-1", position_side=PositionSide.LONG)
    with pytest.raises(ValidationError):
        position(quantity="1", position_side=PositionSide.SHORT)
