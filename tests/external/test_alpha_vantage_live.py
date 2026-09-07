"""One bounded opt-in Alpha Vantage schema compatibility check."""

import asyncio
import os
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest

from quantos.data.adapters import AlphaVantageDailyAdapter
from quantos.data.real_market.verification_scope import (
    ARCX_CALENDAR_SOURCE,
    ARCX_TRADING_DATES,
    LIVE_END,
    LIVE_START,
    live_arcx_sessions,
    live_ingestion_request,
)
from tests.fixtures.real_market import real_market_components


@pytest.mark.external
def test_alpha_vantage_daily_schema_when_credential_is_available(
    tmp_path: Path,
) -> None:
    if not os.getenv("QUANTOS_ALPHA_VANTAGE_API_KEY"):
        pytest.skip("QUANTOS_ALPHA_VANTAGE_API_KEY is not configured")

    async def scenario() -> None:
        components = await real_market_components(tmp_path)
        await components.calendar.write_sessions(
            live_arcx_sessions(), source=ARCX_CALENDAR_SOURCE
        )
        adapter = AlphaVantageDailyAdapter.from_environment(
            mappings=components.mappings,
            calendar_store=components.calendar,
            timeout_seconds=15.0,
        )
        records = await adapter.fetch_bars(live_ingestion_request())
        assert records
        assert len(records) == len(ARCX_TRADING_DATES)
        assert all(record.raw_symbol == "SPY" for record in records)
        assert all(record.raw_exchange == "ARCX" for record in records)
        assert all(
            LIVE_START <= datetime.fromisoformat(str(record.raw_timestamp)) < LIVE_END
            for record in records
        )
        assert tuple(record.raw_timestamp for record in records) == tuple(
            sorted(record.raw_timestamp for record in records)
        )
        assert all(record.raw_timeframe == "1d" for record in records)
        assert all(str(record.raw_volume).isdigit() for record in records)
        assert all(Decimal(str(record.raw_open)) > 0 for record in records)
        assert all(Decimal(str(record.raw_high)) > 0 for record in records)
        assert all(Decimal(str(record.raw_low)) > 0 for record in records)
        assert all(Decimal(str(record.raw_close)) > 0 for record in records)

    asyncio.run(scenario())
