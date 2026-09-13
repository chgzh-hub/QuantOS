"""Reviewed deterministic U.S. equity sessions for the M1-17 fixed scope."""

from __future__ import annotations

import hashlib
from collections import Counter
from datetime import date, datetime, timezone
from uuid import NAMESPACE_URL, uuid5

import exchange_calendars as xcals  # type: ignore[import-untyped]

from quantos.data.calendar import TradingSession
from quantos.data.snapshot.hashing import canonical_json_bytes

CALENDAR_IMPLEMENTATION_VERSION = 1
CALENDAR_LIBRARY_VERSION = xcals.__version__
CALENDAR_SOURCE = (
    f"exchange-calendars:{CALENDAR_LIBRARY_VERSION}:XNYS:"
    "official-us-equities-reviewed-m1-17-v1"
)
CALENDAR_AUTHORITY_URLS = (
    "https://www.nyse.com/markets/hours-calendars",
    "https://www.nasdaqtrader.com/Trader.aspx?id=Calendar",
    "https://www.nasdaqtrader.com/content/technicalsupport/2021tradingcalendar.pdf",
)
CALENDAR_START = date(2009, 12, 1)
CALENDAR_END = date(2021, 12, 31)
SUPPORTED_EXCHANGES = ("ARCX", "XNAS")
EXPECTED_SESSIONS_BY_YEAR = {
    2009: 22,
    2010: 252,
    2011: 252,
    2012: 250,
    2013: 252,
    2014: 252,
    2015: 252,
    2016: 252,
    2017: 251,
    2018: 251,
    2019: 252,
    2020: 253,
    2021: 252,
}
SPECIAL_CLOSURES = frozenset(
    {
        date(2012, 10, 29),
        date(2012, 10, 30),
        date(2018, 12, 5),
    }
)
EARLY_CLOSE_DATES = frozenset(
    {
        date(2009, 12, 24),
        date(2010, 11, 26),
        date(2011, 11, 25),
        date(2012, 7, 3),
        date(2012, 11, 23),
        date(2012, 12, 24),
        date(2013, 7, 3),
        date(2013, 11, 29),
        date(2013, 12, 24),
        date(2014, 7, 3),
        date(2014, 11, 28),
        date(2014, 12, 24),
        date(2015, 11, 27),
        date(2015, 12, 24),
        date(2016, 11, 25),
        date(2017, 7, 3),
        date(2017, 11, 24),
        date(2018, 7, 3),
        date(2018, 11, 23),
        date(2018, 12, 24),
        date(2019, 7, 3),
        date(2019, 11, 29),
        date(2019, 12, 24),
        date(2020, 11, 27),
        date(2020, 12, 24),
        date(2021, 11, 26),
    }
)


def reviewed_us_equity_sessions(exchange: str) -> tuple[TradingSession, ...]:
    """Materialize a bounded reviewed schedule; never infer from provider Bars."""
    if exchange not in SUPPORTED_EXCHANGES:
        raise ValueError("M1-17 calendar exchange is outside the frozen universe.")
    calendar = xcals.get_calendar(
        "XNYS",
        start=CALENDAR_START.isoformat(),
        end=CALENDAR_END.isoformat(),
    )
    sessions: list[TradingSession] = []
    for label, row in calendar.schedule.iterrows():
        trading_date = label.date()
        open_time = row["open"].to_pydatetime().astimezone(timezone.utc)
        close_time = row["close"].to_pydatetime().astimezone(timezone.utc)
        sessions.append(
            TradingSession(
                session_id=uuid5(
                    NAMESPACE_URL,
                    f"quantos:{exchange}:{trading_date.isoformat()}:regular",
                ),
                exchange=exchange,
                trading_date=trading_date,
                open_time=open_time,
                close_time=close_time,
            )
        )
    result = tuple(sessions)
    _validate_reviewed_schedule(result)
    return result


def _validate_reviewed_schedule(sessions: tuple[TradingSession, ...]) -> None:
    if not sessions:
        raise RuntimeError("Reviewed M1-17 calendar is empty.")
    counts = Counter(item.trading_date.year for item in sessions)
    if dict(sorted(counts.items())) != EXPECTED_SESSIONS_BY_YEAR:
        raise RuntimeError("Reviewed M1-17 annual session counts changed.")
    dates = {item.trading_date for item in sessions}
    if dates & SPECIAL_CLOSURES:
        raise RuntimeError("Reviewed M1-17 calendar includes a special closure.")
    early = {
        item.trading_date
        for item in sessions
        if (item.close_time - item.open_time).total_seconds() < 6.5 * 60 * 60
    }
    if early != EARLY_CLOSE_DATES:
        raise RuntimeError("Reviewed M1-17 early-close schedule changed.")
    if min(dates) != CALENDAR_START or max(dates) != CALENDAR_END:
        raise RuntimeError("Reviewed M1-17 calendar boundaries changed.")


def calendar_hash(sessions: tuple[TradingSession, ...]) -> str:
    payload = [
        {
            "close": item.close_time.isoformat(),
            "exchange": item.exchange,
            "open": item.open_time.isoformat(),
            "session": item.session_name,
            "trading_date": item.trading_date.isoformat(),
        }
        for item in sessions
    ]
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def sessions_by_year(
    sessions: tuple[TradingSession, ...],
) -> dict[int, tuple[TradingSession, ...]]:
    return {
        year: tuple(item for item in sessions if item.trading_date.year == year)
        for year in EXPECTED_SESSIONS_BY_YEAR
    }


def is_early_close(session: TradingSession) -> bool:
    return session.trading_date in EARLY_CLOSE_DATES


def utc_close_for(sessions: tuple[TradingSession, ...], value: date) -> datetime:
    matches = tuple(item.close_time for item in sessions if item.trading_date == value)
    if len(matches) != 1:
        raise ValueError("Requested reviewed session is absent or ambiguous.")
    return matches[0]
