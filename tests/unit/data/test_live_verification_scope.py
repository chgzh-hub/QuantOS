"""Frozen-scope and calendar regressions for M1-07 live verification."""

import asyncio
from datetime import date, timezone
from pathlib import Path

from quantos.core.enums import AdjustmentType, AssetType, Timeframe
from quantos.data.real_market.verification_scope import (
    ARCX_CALENDAR_SOURCE,
    ARCX_TRADING_DATES,
    LIVE_END,
    LIVE_START,
    SPY_KEY,
    live_arcx_sessions,
    live_dataset_request,
    live_spy_instrument,
    live_spy_mapping,
)
from quantos.data.reference import LocalTradingCalendarStore
from scripts.verify_alpha_vantage_research import ensure_calendar


def test_live_scope_is_fixed_raw_daily_spy_arcx() -> None:
    first = live_dataset_request()
    second = live_dataset_request()
    assert first.request_hash == second.request_hash
    assert first.instruments == (SPY_KEY,)
    assert first.start == LIVE_START
    assert first.end == LIVE_END
    assert first.timeframe is Timeframe.ONE_DAY
    assert first.adjustment is AdjustmentType.NONE


def test_spy_identity_and_mapping_are_explicit() -> None:
    instrument = live_spy_instrument()
    mapping = live_spy_mapping()
    assert instrument.symbol == mapping.instrument.symbol == "SPY"
    assert instrument.exchange == mapping.instrument.exchange == "ARCX"
    assert instrument.instrument_id == mapping.instrument_id
    assert instrument.asset_type is mapping.asset_type is AssetType.ETF
    assert instrument.currency == mapping.currency == "USD"


def test_arcx_sessions_are_explicit_stable_and_dst_aligned() -> None:
    first = live_arcx_sessions()
    second = live_arcx_sessions()
    assert first == second
    assert tuple(item.trading_date for item in first) == ARCX_TRADING_DATES
    assert len(first) == 21
    assert all(item.close_time.astimezone(timezone.utc).hour == 20 for item in first)
    assert date(2026, 8, 1) not in ARCX_TRADING_DATES
    assert date(2026, 8, 2) not in ARCX_TRADING_DATES


def test_calendar_preparation_is_idempotent_and_source_is_explicit(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        store = LocalTradingCalendarStore(tmp_path)
        await ensure_calendar(store)
        await ensure_calendar(store)
        sessions = await store.get_calendar("ARCX", LIVE_START.date(), LIVE_END.date())
        assert sessions == live_arcx_sessions()
        assert "weekdays" not in ARCX_CALENDAR_SOURCE.lower()

    asyncio.run(scenario())
