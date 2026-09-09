"""Explicit reviewed NYSE/ARCX regular sessions for calendar year 2025."""

from datetime import date, datetime, time
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from quantos.data.calendar import TradingSession

ARCX_2025_CALENDAR_SOURCE = (
    "nyse-2025-yearly-calendar+national-day-of-mourning:reviewed-v1"
)
ARCX_2025_CALENDAR_YEAR = 2025
ARCX_2025_EXPECTED_SESSIONS = 250
ARCX_2025_HOLIDAYS = (
    date(2025, 1, 1),
    date(2025, 1, 9),
    date(2025, 1, 20),
    date(2025, 2, 17),
    date(2025, 4, 18),
    date(2025, 5, 26),
    date(2025, 6, 19),
    date(2025, 7, 4),
    date(2025, 9, 1),
    date(2025, 11, 27),
    date(2025, 12, 25),
)
ARCX_2025_EARLY_CLOSE_DATES = frozenset(
    {
        date(2025, 7, 3),
        date(2025, 11, 28),
        date(2025, 12, 24),
    }
)

# Explicit reviewed dates; runtime code never infers sessions from weekdays.
_SESSION_DATE_TEXT = """
2025-01-02
2025-01-03
2025-01-06
2025-01-07
2025-01-08
2025-01-10
2025-01-13
2025-01-14
2025-01-15
2025-01-16
2025-01-17
2025-01-21
2025-01-22
2025-01-23
2025-01-24
2025-01-27
2025-01-28
2025-01-29
2025-01-30
2025-01-31
2025-02-03
2025-02-04
2025-02-05
2025-02-06
2025-02-07
2025-02-10
2025-02-11
2025-02-12
2025-02-13
2025-02-14
2025-02-18
2025-02-19
2025-02-20
2025-02-21
2025-02-24
2025-02-25
2025-02-26
2025-02-27
2025-02-28
2025-03-03
2025-03-04
2025-03-05
2025-03-06
2025-03-07
2025-03-10
2025-03-11
2025-03-12
2025-03-13
2025-03-14
2025-03-17
2025-03-18
2025-03-19
2025-03-20
2025-03-21
2025-03-24
2025-03-25
2025-03-26
2025-03-27
2025-03-28
2025-03-31
2025-04-01
2025-04-02
2025-04-03
2025-04-04
2025-04-07
2025-04-08
2025-04-09
2025-04-10
2025-04-11
2025-04-14
2025-04-15
2025-04-16
2025-04-17
2025-04-21
2025-04-22
2025-04-23
2025-04-24
2025-04-25
2025-04-28
2025-04-29
2025-04-30
2025-05-01
2025-05-02
2025-05-05
2025-05-06
2025-05-07
2025-05-08
2025-05-09
2025-05-12
2025-05-13
2025-05-14
2025-05-15
2025-05-16
2025-05-19
2025-05-20
2025-05-21
2025-05-22
2025-05-23
2025-05-27
2025-05-28
2025-05-29
2025-05-30
2025-06-02
2025-06-03
2025-06-04
2025-06-05
2025-06-06
2025-06-09
2025-06-10
2025-06-11
2025-06-12
2025-06-13
2025-06-16
2025-06-17
2025-06-18
2025-06-20
2025-06-23
2025-06-24
2025-06-25
2025-06-26
2025-06-27
2025-06-30
2025-07-01
2025-07-02
2025-07-03
2025-07-07
2025-07-08
2025-07-09
2025-07-10
2025-07-11
2025-07-14
2025-07-15
2025-07-16
2025-07-17
2025-07-18
2025-07-21
2025-07-22
2025-07-23
2025-07-24
2025-07-25
2025-07-28
2025-07-29
2025-07-30
2025-07-31
2025-08-01
2025-08-04
2025-08-05
2025-08-06
2025-08-07
2025-08-08
2025-08-11
2025-08-12
2025-08-13
2025-08-14
2025-08-15
2025-08-18
2025-08-19
2025-08-20
2025-08-21
2025-08-22
2025-08-25
2025-08-26
2025-08-27
2025-08-28
2025-08-29
2025-09-02
2025-09-03
2025-09-04
2025-09-05
2025-09-08
2025-09-09
2025-09-10
2025-09-11
2025-09-12
2025-09-15
2025-09-16
2025-09-17
2025-09-18
2025-09-19
2025-09-22
2025-09-23
2025-09-24
2025-09-25
2025-09-26
2025-09-29
2025-09-30
2025-10-01
2025-10-02
2025-10-03
2025-10-06
2025-10-07
2025-10-08
2025-10-09
2025-10-10
2025-10-13
2025-10-14
2025-10-15
2025-10-16
2025-10-17
2025-10-20
2025-10-21
2025-10-22
2025-10-23
2025-10-24
2025-10-27
2025-10-28
2025-10-29
2025-10-30
2025-10-31
2025-11-03
2025-11-04
2025-11-05
2025-11-06
2025-11-07
2025-11-10
2025-11-11
2025-11-12
2025-11-13
2025-11-14
2025-11-17
2025-11-18
2025-11-19
2025-11-20
2025-11-21
2025-11-24
2025-11-25
2025-11-26
2025-11-28
2025-12-01
2025-12-02
2025-12-03
2025-12-04
2025-12-05
2025-12-08
2025-12-09
2025-12-10
2025-12-11
2025-12-12
2025-12-15
2025-12-16
2025-12-17
2025-12-18
2025-12-19
2025-12-22
2025-12-23
2025-12-24
2025-12-26
2025-12-29
2025-12-30
2025-12-31
"""


def arcx_2025_session_dates() -> tuple[date, ...]:
    """Return frozen reviewed dates and reject any accidental drift."""
    dates = tuple(date.fromisoformat(value) for value in _SESSION_DATE_TEXT.split())
    if len(dates) != ARCX_2025_EXPECTED_SESSIONS or len(set(dates)) != len(dates):
        raise RuntimeError("Frozen 2025 ARCX Calendar count is inconsistent.")
    if dates != tuple(sorted(dates)) or any(
        value in dates for value in ARCX_2025_HOLIDAYS
    ):
        raise RuntimeError("Frozen 2025 ARCX Calendar facts are inconsistent.")
    return dates


def arcx_2025_sessions() -> tuple[TradingSession, ...]:
    """Build DST-aware close timestamps from explicit reviewed session dates."""
    zone = ZoneInfo("America/New_York")
    return tuple(
        TradingSession(
            session_id=uuid5(
                NAMESPACE_URL,
                f"quantos:ARCX:{trading_date.isoformat()}:regular",
            ),
            exchange="ARCX",
            trading_date=trading_date,
            open_time=datetime.combine(trading_date, time(9, 30), tzinfo=zone),
            close_time=datetime.combine(
                trading_date,
                time(13) if trading_date in ARCX_2025_EARLY_CLOSE_DATES else time(16),
                tzinfo=zone,
            ),
        )
        for trading_date in arcx_2025_session_dates()
    )


__all__ = [
    "ARCX_2025_CALENDAR_SOURCE",
    "ARCX_2025_CALENDAR_YEAR",
    "ARCX_2025_EARLY_CLOSE_DATES",
    "ARCX_2025_EXPECTED_SESSIONS",
    "ARCX_2025_HOLIDAYS",
    "arcx_2025_session_dates",
    "arcx_2025_sessions",
]
