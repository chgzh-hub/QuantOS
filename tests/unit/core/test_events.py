"""Tests for typed immutable event envelopes and serialization."""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.core.enums import EventType, Timeframe
from quantos.core.events import Event
from quantos.core.models import Bar, PortfolioSnapshot


def sample_bar() -> Bar:
    return Bar(
        symbol="AAPL",
        exchange="NASDAQ",
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
        open=Decimal("0.1"),
        high=Decimal("0.3"),
        low=Decimal("0.1"),
        close=Decimal("0.2"),
        volume=Decimal("10"),
        timeframe=Timeframe.ONE_MINUTE,
    )


def test_event_has_typed_payload_and_generated_uuid() -> None:
    value = Event(event_type=EventType.BAR, source="market-data", payload=sample_bar())

    assert isinstance(value.event_id, UUID)
    assert isinstance(value.payload, Bar)


def test_event_rejects_empty_source_and_naive_timestamp() -> None:
    with pytest.raises(ValidationError):
        Event(event_type=EventType.BAR, source=" ", payload=sample_bar())
    with pytest.raises(ValidationError):
        Event(
            event_type=EventType.BAR,
            source="market-data",
            timestamp=datetime(2026, 1, 1),
            payload=sample_bar(),
        )


def test_event_serializes_decimal_uuid_datetime_and_enum_stably() -> None:
    value = Event(event_type=EventType.BAR, source="market-data", payload=sample_bar())
    dumped = value.model_dump()
    encoded = value.model_dump_json()

    assert isinstance(dumped["event_id"], UUID)
    assert isinstance(dumped["timestamp"], datetime)
    assert '"event_type":"bar"' in encoded
    assert '"open":"0.1"' in encoded
    assert "+00:00" in encoded or "Z" in encoded


def test_nested_portfolio_serializes_positions() -> None:
    portfolio = PortfolioSnapshot(
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
        cash=Decimal("0.1"),
        market_value=Decimal("0"),
        total_equity=Decimal("0.1"),
        unrealized_pnl=Decimal("0"),
        realized_pnl=Decimal("0"),
        positions=(),
    )
    value = Event(
        event_type=EventType.PORTFOLIO_UPDATED,
        source="portfolio",
        payload=portfolio,
    )

    assert '"positions":[]' in value.model_dump_json()


def test_core_domain_models_are_frozen() -> None:
    value = sample_bar()

    with pytest.raises(ValidationError):
        value.close = Decimal("0.25")
