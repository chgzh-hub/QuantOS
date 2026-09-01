"""Tests for strategy signal facts."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.core.enums import SignalType
from quantos.core.models import Signal


def signal(**changes: object) -> Signal:
    values: dict[str, object] = {
        "strategy_id": "momentum",
        "strategy_version": "1.0.0",
        "symbol": "AAPL",
        "signal_type": SignalType.BUY,
        "value": "0.1",
        "reason": "example signal",
    }
    values.update(changes)
    return Signal.model_validate(values)


def test_signal_is_a_non_executing_typed_fact() -> None:
    value = signal()

    assert isinstance(value.signal_id, UUID)
    assert value.value == Decimal("0.1")
    assert not hasattr(value, "submit")
    assert not hasattr(value, "execute")


@pytest.mark.parametrize("field", ["strategy_id", "symbol"])
def test_signal_rejects_empty_required_fields(field: str) -> None:
    with pytest.raises(ValidationError):
        signal(**{field: ""})


def test_signal_rejects_naive_timestamp() -> None:
    with pytest.raises(ValidationError):
        signal(timestamp=datetime(2026, 1, 1))
