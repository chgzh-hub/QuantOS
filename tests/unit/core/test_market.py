"""Tests for bar and tick market-data facts."""

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from quantos.core.enums import Timeframe
from quantos.core.models import Bar, Tick

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def bar(**changes: object) -> Bar:
    values: dict[str, object] = {
        "symbol": "AAPL",
        "exchange": "NASDAQ",
        "timestamp": NOW,
        "open": "100.10",
        "high": "101.20",
        "low": "99.90",
        "close": "100.80",
        "volume": "1000",
        "timeframe": Timeframe.ONE_MINUTE,
    }
    values.update(changes)
    return Bar.model_validate(values)


def tick(**changes: object) -> Tick:
    values: dict[str, object] = {
        "symbol": "AAPL",
        "exchange": "NASDAQ",
        "timestamp": NOW,
        "last_price": "100.10",
        "volume": "10",
        "bid_price": "100.00",
        "ask_price": "100.20",
        "bid_size": "3",
        "ask_size": "4",
    }
    values.update(changes)
    return Tick.model_validate(values)


def test_bar_preserves_decimal_ohlcv_values() -> None:
    value = bar()

    assert value.open == Decimal("100.10")
    assert isinstance(value.volume, Decimal)


@pytest.mark.parametrize(
    ("changes"),
    [
        {"high": "99", "low": "100"},
        {"open": "102"},
        {"close": "102"},
        {"open": "99"},
        {"close": "99"},
        {"volume": "-1"},
    ],
)
def test_bar_rejects_invalid_ohlcv(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        bar(**changes)


def test_bar_rejects_naive_timestamp() -> None:
    with pytest.raises(ValidationError):
        bar(timestamp=datetime(2026, 1, 1))


def test_tick_accepts_valid_quote() -> None:
    value = tick()

    assert value.last_price == Decimal("100.10")
    assert value.ask_size == Decimal("4")


@pytest.mark.parametrize(
    ("field", "invalid"),
    [
        ("last_price", "0"),
        ("last_price", "-1"),
        ("volume", "-1"),
        ("bid_price", "0"),
        ("ask_price", "-1"),
        ("bid_size", "-1"),
        ("ask_size", "-1"),
    ],
)
def test_tick_rejects_invalid_prices_and_sizes(field: str, invalid: str) -> None:
    with pytest.raises(ValidationError):
        tick(**{field: invalid})


def test_tick_rejects_naive_timestamp() -> None:
    with pytest.raises(ValidationError):
        tick(timestamp=datetime(2026, 1, 1))
