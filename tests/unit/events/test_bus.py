"""Tests for deterministic asynchronous EventBus behavior."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from structlog.testing import capture_logs

from quantos.core.enums import EventType, SignalType, Timeframe
from quantos.core.events import Event
from quantos.core.models import Bar, Signal
from quantos.events import EventBus, EventHandlerError


def bar_event() -> Event:
    bar = Bar(
        symbol="AAPL",
        exchange="NASDAQ",
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
        open=Decimal("100"),
        high=Decimal("101"),
        low=Decimal("99"),
        close=Decimal("100.5"),
        volume=Decimal("10"),
        timeframe=Timeframe.ONE_MINUTE,
    )
    return Event(event_type=EventType.BAR, source="test", payload=bar)


def signal_event(reason: str = "test signal") -> Event:
    signal = Signal(
        strategy_id="test-strategy",
        strategy_version="1.0.0",
        symbol="AAPL",
        signal_type=SignalType.BUY,
        value=Decimal("1"),
        reason=reason,
    )
    return Event(event_type=EventType.SIGNAL, source="test", payload=signal)


def test_new_bus_has_no_subscribers() -> None:
    bus = EventBus()

    assert bus.subscriber_count(EventType.BAR) == 0


def test_subscribe_counts_once_and_prevents_duplicate_handler() -> None:
    bus = EventBus()

    async def handler(_event: Event) -> None:
        return None

    assert bus.subscribe(EventType.BAR, handler)
    assert not bus.subscribe(EventType.BAR, handler)
    assert bus.subscriber_count(EventType.BAR) == 1


def test_repeated_bound_method_subscription_is_not_duplicated() -> None:
    class Receiver:
        async def handle(self, _event: Event) -> None:
            return None

    bus = EventBus()
    receiver = Receiver()

    assert bus.subscribe(EventType.BAR, receiver.handle)
    assert not bus.subscribe(EventType.BAR, receiver.handle)
    assert bus.subscriber_count(EventType.BAR) == 1


def test_one_event_type_supports_multiple_handlers_in_order() -> None:
    async def scenario() -> None:
        bus = EventBus()
        calls: list[str] = []

        async def first(_event: Event) -> None:
            calls.append("first")

        async def second(_event: Event) -> None:
            calls.append("second")

        bus.subscribe(EventType.BAR, first)
        bus.subscribe(EventType.BAR, second)
        await bus.publish(bar_event())

        assert calls == ["first", "second"]

    asyncio.run(scenario())


def test_publish_only_calls_matching_event_type() -> None:
    async def scenario() -> None:
        bus = EventBus()
        calls: list[EventType] = []

        async def signal_handler(event: Event) -> None:
            calls.append(event.event_type)

        bus.subscribe(EventType.SIGNAL, signal_handler)
        await bus.publish(bar_event())

        assert calls == []

    asyncio.run(scenario())


def test_publish_without_subscribers_completes_normally() -> None:
    asyncio.run(EventBus().publish(bar_event()))


def test_async_handler_is_awaited() -> None:
    async def scenario() -> None:
        bus = EventBus()
        completed = False

        async def handler(_event: Event) -> None:
            nonlocal completed
            await asyncio.sleep(0)
            completed = True

        bus.subscribe(EventType.BAR, handler)
        await bus.publish(bar_event())

        assert completed

    asyncio.run(scenario())


def test_unsubscribe_removes_handler_and_missing_is_stable() -> None:
    async def scenario() -> None:
        bus = EventBus()
        calls = 0

        async def handler(_event: Event) -> None:
            nonlocal calls
            calls += 1

        assert not bus.unsubscribe(EventType.BAR, handler)
        bus.subscribe(EventType.BAR, handler)
        assert bus.unsubscribe(EventType.BAR, handler)
        assert not bus.unsubscribe(EventType.BAR, handler)
        await bus.publish(bar_event())

        assert calls == 0

    asyncio.run(scenario())


def test_clear_only_affects_current_bus_instance() -> None:
    first = EventBus()
    second = EventBus()

    async def handler(_event: Event) -> None:
        return None

    first.subscribe(EventType.BAR, handler)
    second.subscribe(EventType.BAR, handler)
    first.clear()

    assert first.subscriber_count(EventType.BAR) == 0
    assert second.subscriber_count(EventType.BAR) == 1


def test_publish_does_not_modify_event() -> None:
    async def scenario() -> None:
        bus = EventBus()
        event = bar_event()
        before = event.model_dump()

        async def handler(received: Event) -> None:
            assert received is event

        bus.subscribe(EventType.BAR, handler)
        await bus.publish(event)

        assert event.model_dump() == before

    asyncio.run(scenario())


def test_handler_error_is_wrapped_and_stops_later_handlers() -> None:
    async def scenario() -> None:
        bus = EventBus()
        calls: list[str] = []

        async def failing(_event: Event) -> None:
            calls.append("failing")
            raise RuntimeError("internal failure")

        async def later(_event: Event) -> None:
            calls.append("later")

        bus.subscribe(EventType.BAR, failing)
        bus.subscribe(EventType.BAR, later)

        with pytest.raises(EventHandlerError) as captured:
            await bus.publish(bar_event())

        assert isinstance(captured.value.__cause__, RuntimeError)
        assert captured.value.event_type is EventType.BAR
        assert calls == ["failing"]

    asyncio.run(scenario())


def test_handler_error_log_does_not_expose_payload_or_error_message() -> None:
    async def scenario() -> None:
        bus = EventBus()

        async def failing(_event: Event) -> None:
            raise RuntimeError("ERROR_MESSAGE_MUST_NOT_LEAK")

        bus.subscribe(EventType.SIGNAL, failing)
        with pytest.raises(EventHandlerError):
            await bus.publish(signal_event("PAYLOAD_SECRET_MUST_NOT_LEAK"))

    with capture_logs() as logs:
        asyncio.run(scenario())

    serialized_logs = repr(logs)
    assert logs[0]["event"] == "event_handler_failed"
    assert logs[0]["event_type"] == "signal"
    assert "failing" in str(logs[0]["handler"])
    assert "PAYLOAD_SECRET_MUST_NOT_LEAK" not in serialized_logs
    assert "ERROR_MESSAGE_MUST_NOT_LEAK" not in serialized_logs
