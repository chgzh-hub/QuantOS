"""Reusable behavioral contract for every future QuantOS DataProvider."""

import asyncio
from datetime import date, datetime, timedelta, timezone

from quantos.core.enums import Timeframe
from quantos.data import (
    BarsResult,
    DataProvider,
    HistoricalBarsRequest,
    LatestTickRequest,
    TicksResult,
    TradingCalendarRequest,
    TradingCalendarResult,
)
from tests.unit.data.factories import BASE_TIME


class DataProviderContractTests:
    """Mixin inherited by concrete providers to enforce common semantics."""

    def create_provider(self) -> DataProvider:
        raise NotImplementedError

    def test_get_bars_filters_and_uses_left_closed_right_open_range(self) -> None:
        provider = self.create_provider()
        request = HistoricalBarsRequest(
            symbols=("AAA",),
            exchange=" xtest ",
            start=BASE_TIME,
            end=BASE_TIME + timedelta(days=2),
            timeframe=Timeframe.ONE_DAY,
        )

        result = asyncio.run(provider.get_bars(request))

        assert isinstance(result, BarsResult)
        assert [(bar.symbol, bar.timestamp) for bar in result.bars] == [
            ("AAA", BASE_TIME),
            ("AAA", BASE_TIME + timedelta(days=1)),
        ]
        assert result.source.provider_name == provider.provider_name

    def test_get_bars_empty_result_does_not_forward_fill(self) -> None:
        provider = self.create_provider()
        request = HistoricalBarsRequest(
            symbols=("MISSING",),
            start=BASE_TIME,
            end=BASE_TIME + timedelta(days=5),
            timeframe=Timeframe.ONE_DAY,
        )

        result = asyncio.run(provider.get_bars(request))

        assert result.bars == ()
        assert result.warnings == ()

    def test_get_bars_order_and_limit_are_deterministic(self) -> None:
        provider = self.create_provider()
        request = HistoricalBarsRequest(
            symbols=("BBB", "AAA"),
            start=BASE_TIME,
            end=BASE_TIME + timedelta(days=2),
            timeframe=Timeframe.ONE_DAY,
            limit=2,
        )

        first = asyncio.run(provider.get_bars(request))
        second = asyncio.run(provider.get_bars(request))

        assert first.bars == second.bars
        assert tuple(bar.symbol for bar in first.bars) == ("AAA", "AAA")

    def test_get_latest_ticks_returns_latest_without_fabricating_symbols(self) -> None:
        provider = self.create_provider()
        request = LatestTickRequest(symbols=("AAA", "BBB", "MISSING"))

        result = asyncio.run(provider.get_latest_ticks(request))

        assert isinstance(result, TicksResult)
        assert tuple(tick.symbol for tick in result.ticks) == ("AAA", "BBB")
        assert result.ticks[0].timestamp == BASE_TIME + timedelta(minutes=2)
        assert all(tick.timestamp.year < 2099 for tick in result.ticks)

    def test_get_trading_calendar_filters_explicit_sessions_only(self) -> None:
        provider = self.create_provider()
        request = TradingCalendarRequest(
            exchange="xtest",
            start=date(2026, 1, 5),
            end=date(2026, 1, 9),
        )

        result = asyncio.run(provider.get_trading_calendar(request))

        assert isinstance(result, TradingCalendarResult)
        assert tuple(session.trading_date for session in result.sessions) == (
            date(2026, 1, 5),
            date(2026, 1, 7),
            date(2026, 1, 9),
        )
        assert date(2026, 1, 6) not in {
            session.trading_date for session in result.sessions
        }

    def test_get_trading_calendar_empty_range_is_valid(self) -> None:
        provider = self.create_provider()
        request = TradingCalendarRequest(
            exchange="XTEST",
            start=date(2026, 2, 1),
            end=date(2026, 2, 2),
        )

        result = asyncio.run(provider.get_trading_calendar(request))

        assert result.sessions == ()

    def test_get_instrument_returns_match_or_none(self) -> None:
        provider = self.create_provider()

        found = asyncio.run(provider.get_instrument(" AAA ", " xtest "))
        missing = asyncio.run(provider.get_instrument("MISSING", "XTEST"))

        assert found is not None
        assert found.symbol == "AAA"
        assert missing is None

    def test_provider_contract_timestamps_are_aware_utc(self) -> None:
        provider = self.create_provider()
        result = asyncio.run(
            provider.get_latest_ticks(LatestTickRequest(symbols=("AAA",)))
        )

        assert result.requested_at.tzinfo is timezone.utc
        assert result.received_at.tzinfo is timezone.utc
        assert result.received_at >= result.requested_at

    def test_provider_methods_return_awaitables_by_contract(self) -> None:
        provider = self.create_provider()
        request = TradingCalendarRequest(
            exchange="XTEST",
            start=date(2026, 1, 5),
            end=date(2026, 1, 5),
        )
        coroutine = provider.get_trading_calendar(request)

        assert hasattr(coroutine, "__await__")
        asyncio.run(coroutine)


FUTURE_TIME = datetime(2099, 1, 1, tzinfo=timezone.utc)
