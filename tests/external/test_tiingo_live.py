"""Real Tiingo capability test; never persists Provider data in the repository."""

import asyncio
from pathlib import Path

import pytest

from quantos.data.adapters import (
    ProviderInstrumentMappingRegistry,
    TiingoEodAdapter,
)
from quantos.data.real_market.arcx_calendar_2022_2024 import (
    ARCX_CALENDAR_SOURCE,
    multi_year_arcx_sessions,
)
from quantos.data.real_market.tiingo_scope import (
    live_spy_mapping,
    tiingo_capability_request,
)
from quantos.data.reference import LocalTradingCalendarStore

pytestmark = pytest.mark.external


def test_tiingo_live_eod_schema_and_fixed_capability(tmp_path: Path) -> None:
    async def scenario() -> None:
        calendar = LocalTradingCalendarStore(tmp_path)
        await calendar.write_sessions(
            multi_year_arcx_sessions(),
            source=ARCX_CALENDAR_SOURCE,
        )
        adapter = TiingoEodAdapter.from_environment(
            mappings=ProviderInstrumentMappingRegistry((live_spy_mapping(),)),
            calendar_store=calendar,
            timeout_seconds=20.0,
        )
        metadata = await adapter.fetch_metadata("SPY", "ARCX")
        dataset = await adapter.fetch_dataset(tiingo_capability_request())

        assert metadata.ticker == "SPY"
        assert metadata.start_date < tiingo_capability_request().start.date()
        assert metadata.end_date >= tiingo_capability_request().end.date()
        assert dataset.provider_received_count >= len(dataset.records)
        assert len(dataset.records) == 7
        assert tuple(item.trading_date for item in dataset.records) == tuple(
            sorted(item.trading_date for item in dataset.records)
        )
        assert all(item.open != item.adjusted_open for item in dataset.records)
        assert all(item.dividend_cash for item in dataset.records)
        assert all(item.split_factor for item in dataset.records)
        assert all(item.raw_symbol == "SPY" for item in dataset.bars)
        assert not dataset.actions

    asyncio.run(scenario())
