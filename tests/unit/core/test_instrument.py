"""Tests for instrument descriptions."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from quantos.core.enums import AssetType
from quantos.core.models import Instrument


def instrument(**changes: object) -> Instrument:
    values: dict[str, object] = {
        "symbol": "AAPL",
        "exchange": "NASDAQ",
        "name": "Apple Inc.",
        "asset_type": AssetType.STOCK,
        "currency": "usd",
        "lot_size": "1",
        "tick_size": "0.01",
    }
    values.update(changes)
    return Instrument.model_validate(values)


def test_instrument_normalizes_currency_and_generates_unique_ids() -> None:
    first = instrument()
    second = instrument()

    assert first.currency == "USD"
    assert first.lot_size == Decimal("1")
    assert first.instrument_id != second.instrument_id


@pytest.mark.parametrize("field", ["symbol", "exchange"])
def test_instrument_rejects_empty_identity_fields(field: str) -> None:
    with pytest.raises(ValidationError):
        instrument(**{field: "  "})


@pytest.mark.parametrize("field", ["lot_size", "tick_size"])
@pytest.mark.parametrize("value", ["0", "-0.01"])
def test_instrument_rejects_non_positive_sizes(field: str, value: str) -> None:
    with pytest.raises(ValidationError):
        instrument(**{field: value})


def test_instrument_rejects_invalid_currency() -> None:
    with pytest.raises(ValidationError):
        instrument(currency="US")
