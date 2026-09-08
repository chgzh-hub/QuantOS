"""M1-10A fixed Context range and reviewed Calendar facts."""

from datetime import date, timezone

from quantos.core.enums import AdjustmentType, Timeframe
from quantos.data.real_market.arcx_calendar_2021_12 import (
    ARCX_DECEMBER_2021_EARLY_CLOSE_DATES,
    ARCX_DECEMBER_2021_EXPECTED_SESSIONS,
    ARCX_DECEMBER_2021_HOLIDAYS,
    december_2021_arcx_session_dates,
    december_2021_arcx_sessions,
)
from quantos.data.real_market.models import RealDataSource
from quantos.data.real_market.warmup_context_scope import (
    M1_10_EVALUATION_END,
    M1_10_EVALUATION_START,
    TIINGO_EXTENDED_BASE_RANGE,
    TIINGO_WARMUP_CONTEXT_RANGE,
    WARMUP_CONTEXT_BARS_REQUIRED,
    WARMUP_CONTEXT_START,
    tiingo_warmup_context_dataset_request,
    tiingo_warmup_context_ingestion_request,
)


def test_fixed_context_does_not_change_m1_10_evaluation_boundaries() -> None:
    assert WARMUP_CONTEXT_START.isoformat() == "2021-12-01T00:00:00+00:00"
    assert M1_10_EVALUATION_START.isoformat() == "2022-01-01T00:00:00+00:00"
    assert M1_10_EVALUATION_END.isoformat() == "2025-01-01T00:00:00+00:00"
    assert WARMUP_CONTEXT_BARS_REQUIRED == 5
    assert TIINGO_EXTENDED_BASE_RANGE.start == WARMUP_CONTEXT_START
    assert TIINGO_EXTENDED_BASE_RANGE.end == M1_10_EVALUATION_END


def test_december_2021_calendar_is_explicit_and_complete() -> None:
    dates = december_2021_arcx_session_dates()

    assert len(dates) == ARCX_DECEMBER_2021_EXPECTED_SESSIONS == 22
    assert dates == tuple(sorted(dates))
    assert len(dates) == len(set(dates))
    assert date(2021, 12, 1) == dates[0]
    assert date(2021, 12, 31) == dates[-1]


def test_december_24_is_closed_and_no_early_close_is_in_scope() -> None:
    dates = december_2021_arcx_session_dates()
    sessions = december_2021_arcx_sessions()

    assert ARCX_DECEMBER_2021_HOLIDAYS == (date(2021, 12, 24),)
    assert date(2021, 12, 24) not in dates
    assert not ARCX_DECEMBER_2021_EARLY_CLOSE_DATES
    assert all(item.close_time.astimezone(timezone.utc).hour == 21 for item in sessions)


def test_tiingo_request_is_context_only_raw_daily_spy() -> None:
    ingestion = tiingo_warmup_context_ingestion_request()
    dataset = tiingo_warmup_context_dataset_request()

    assert ingestion.start == dataset.start == WARMUP_CONTEXT_START
    assert ingestion.end == dataset.end == M1_10_EVALUATION_START
    assert ingestion.requested_symbols == ("SPY",)
    assert ingestion.exchange == "ARCX"
    assert ingestion.timeframe is Timeframe.ONE_DAY
    assert dataset.source is RealDataSource.TIINGO
    assert dataset.adjustment is AdjustmentType.NONE
    assert TIINGO_WARMUP_CONTEXT_RANGE.range_hash
