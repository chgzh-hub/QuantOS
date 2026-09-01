"""Tests for immutable portfolio snapshots and nested serialization."""

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from quantos.core.enums import PositionSide
from quantos.core.models import PortfolioSnapshot, Position


def sample_position() -> Position:
    return Position(
        symbol="AAPL",
        quantity=Decimal("10"),
        average_price=Decimal("100"),
        market_price=Decimal("101"),
        unrealized_pnl=Decimal("10"),
        realized_pnl=Decimal("0"),
        position_side=PositionSide.LONG,
    )


def snapshot(**changes: object) -> PortfolioSnapshot:
    values: dict[str, object] = {
        "timestamp": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "cash": "1000.10",
        "market_value": "1010",
        "total_equity": "2010.10",
        "unrealized_pnl": "10",
        "realized_pnl": "0",
        "positions": [sample_position()],
    }
    values.update(changes)
    return PortfolioSnapshot.model_validate(values)


def test_portfolio_uses_immutable_typed_positions() -> None:
    value = snapshot()

    assert isinstance(value.positions, tuple)
    assert isinstance(value.positions[0], Position)
    assert value.cash == Decimal("1000.10")


def test_portfolio_rejects_naive_timestamp() -> None:
    with pytest.raises(ValidationError):
        snapshot(timestamp=datetime(2026, 1, 1))


def test_portfolio_does_not_share_mutable_input_container() -> None:
    positions = [sample_position()]
    value = snapshot(positions=positions)
    positions.clear()

    assert len(value.positions) == 1
