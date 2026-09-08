"""Explicit reviewed NYSE/ARCX regular sessions for December 2021."""

from datetime import date, datetime, time
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from quantos.data.calendar import TradingSession

ARCX_DECEMBER_2021_CALENDAR_SOURCE = "nyse-published-calendar:2021-12:reviewed-v1"
ARCX_DECEMBER_2021_EXPECTED_SESSIONS = 22
ARCX_DECEMBER_2021_HOLIDAYS = (date(2021, 12, 24),)
ARCX_DECEMBER_2021_EARLY_CLOSE_DATES: frozenset[date] = frozenset()

# Explicit dates copied into a reviewed static reference; no runtime weekday inference.
_SESSION_DATE_TEXT = """
2021-12-01
2021-12-02
2021-12-03
2021-12-06
2021-12-07
2021-12-08
2021-12-09
2021-12-10
2021-12-13
2021-12-14
2021-12-15
2021-12-16
2021-12-17
2021-12-20
2021-12-21
2021-12-22
2021-12-23
2021-12-27
2021-12-28
2021-12-29
2021-12-30
2021-12-31
"""


def december_2021_arcx_session_dates() -> tuple[date, ...]:
    """Return the explicit reviewed session dates and fail on drift."""
    dates = tuple(date.fromisoformat(value) for value in _SESSION_DATE_TEXT.split())
    if len(dates) != ARCX_DECEMBER_2021_EXPECTED_SESSIONS:
        raise RuntimeError("Frozen December 2021 ARCX Calendar count changed.")
    if any(value in dates for value in ARCX_DECEMBER_2021_HOLIDAYS):
        raise RuntimeError("A reviewed ARCX holiday appears as a trading session.")
    return dates


def december_2021_arcx_sessions() -> tuple[TradingSession, ...]:
    """Build timezone-aware regular sessions from the reviewed date list."""
    zone = ZoneInfo("America/New_York")
    sessions = []
    for trading_date in december_2021_arcx_session_dates():
        close = (
            time(13)
            if trading_date in ARCX_DECEMBER_2021_EARLY_CLOSE_DATES
            else time(16)
        )
        sessions.append(
            TradingSession(
                session_id=uuid5(
                    NAMESPACE_URL,
                    f"quantos:ARCX:{trading_date.isoformat()}:regular",
                ),
                exchange="ARCX",
                trading_date=trading_date,
                open_time=datetime.combine(trading_date, time(9, 30), tzinfo=zone),
                close_time=datetime.combine(trading_date, close, tzinfo=zone),
            )
        )
    return tuple(sessions)


__all__ = [
    "ARCX_DECEMBER_2021_CALENDAR_SOURCE",
    "ARCX_DECEMBER_2021_EARLY_CLOSE_DATES",
    "ARCX_DECEMBER_2021_EXPECTED_SESSIONS",
    "ARCX_DECEMBER_2021_HOLIDAYS",
    "december_2021_arcx_session_dates",
    "december_2021_arcx_sessions",
]
