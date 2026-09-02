"""Reusable explicit-session contract for calendar-capable providers."""

import asyncio
from datetime import date

from quantos.data import DataProvider, TradingCalendarRequest, TradingCalendarResult


def assert_calendar_provider_contract(provider: DataProvider) -> None:
    result = asyncio.run(
        provider.get_trading_calendar(
            TradingCalendarRequest(
                exchange=" xtest ",
                start=date(2026, 1, 5),
                end=date(2026, 1, 9),
            )
        )
    )
    empty = asyncio.run(
        provider.get_trading_calendar(
            TradingCalendarRequest(
                exchange="XTEST",
                start=date(2026, 2, 1),
                end=date(2026, 2, 2),
            )
        )
    )

    assert isinstance(result, TradingCalendarResult)
    assert tuple(item.trading_date for item in result.sessions) == (
        date(2026, 1, 5),
        date(2026, 1, 7),
        date(2026, 1, 9),
    )
    assert date(2026, 1, 6) not in {item.trading_date for item in result.sessions}
    assert empty.sessions == ()
    assert result.source.provider_name == provider.provider_name
