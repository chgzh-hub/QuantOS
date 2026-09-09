"""Frozen 2025 ARCX Calendar and acquisition-scope tests."""

from datetime import date, timezone

from quantos.core.enums import AdjustmentType, Timeframe
from quantos.data.real_market.arcx_calendar_2025 import (
    ARCX_2025_EARLY_CLOSE_DATES,
    ARCX_2025_EXPECTED_SESSIONS,
    ARCX_2025_HOLIDAYS,
    arcx_2025_session_dates,
    arcx_2025_sessions,
)
from quantos.data.real_market.holdout_scope import (
    TIINGO_2025_HOLDOUT_RANGE,
    tiingo_2025_holdout_dataset_request,
    tiingo_2025_holdout_ingestion_request,
)
from quantos.data.real_market.models import RealDataSource
from quantos.research import HOLDOUT_END, HOLDOUT_START


def test_calendar_uses_exact_reviewed_sessions_and_special_closure() -> None:
    dates = arcx_2025_session_dates()

    assert len(dates) == ARCX_2025_EXPECTED_SESSIONS == 250
    assert dates == tuple(sorted(set(dates)))
    assert set(dates).isdisjoint(ARCX_2025_HOLIDAYS)
    assert date(2025, 1, 9) not in dates
    assert dates[0] == date(2025, 1, 2)
    assert dates[-1] == date(2025, 12, 31)


def test_calendar_preserves_dst_and_all_reviewed_early_closes() -> None:
    sessions = {item.trading_date: item for item in arcx_2025_sessions()}

    assert ARCX_2025_EARLY_CLOSE_DATES == {
        date(2025, 7, 3),
        date(2025, 11, 28),
        date(2025, 12, 24),
    }
    assert sessions[date(2025, 2, 3)].close_time.astimezone(timezone.utc).hour == 21
    assert sessions[date(2025, 6, 3)].close_time.astimezone(timezone.utc).hour == 20
    assert sessions[date(2025, 7, 3)].close_time.astimezone(timezone.utc).hour == 17
    assert sessions[date(2025, 11, 28)].close_time.astimezone(timezone.utc).hour == 18
    assert sessions[date(2025, 12, 24)].close_time.astimezone(timezone.utc).hour == 18


def test_acquisition_scope_is_exact_raw_daily_spy_arcx() -> None:
    ingestion = tiingo_2025_holdout_ingestion_request()
    dataset = tiingo_2025_holdout_dataset_request()

    assert ingestion.start == dataset.start == HOLDOUT_START
    assert ingestion.end == dataset.end == HOLDOUT_END
    assert ingestion.requested_symbols == ("SPY",)
    assert ingestion.exchange == "ARCX"
    assert ingestion.timeframe is Timeframe.ONE_DAY
    assert dataset.source is RealDataSource.TIINGO
    assert dataset.adjustment is AdjustmentType.NONE
    assert TIINGO_2025_HOLDOUT_RANGE.start == HOLDOUT_START
    assert TIINGO_2025_HOLDOUT_RANGE.end == HOLDOUT_END
