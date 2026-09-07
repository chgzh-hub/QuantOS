"""One bounded opt-in Alpha Vantage schema compatibility check."""

import asyncio
import os
from pathlib import Path

import pytest

from quantos.data.adapters import AlphaVantageDailyAdapter
from tests.fixtures.real_market import real_market_components
from tests.unit.data.test_real_market_adapter import ingestion_request


@pytest.mark.external
def test_alpha_vantage_daily_schema_when_credential_is_available(
    tmp_path: Path,
) -> None:
    if not os.getenv("QUANTOS_ALPHA_VANTAGE_API_KEY"):
        pytest.skip("QUANTOS_ALPHA_VANTAGE_API_KEY is not configured")

    async def scenario() -> None:
        components = await real_market_components(tmp_path)
        adapter = AlphaVantageDailyAdapter.from_environment(
            mappings=components.mappings,
            calendar_store=components.calendar,
            timeout_seconds=15.0,
        )
        records = await adapter.fetch_bars(ingestion_request())
        assert records
        assert all(record.raw_symbol == "SPY" for record in records)
        assert all(record.raw_exchange == "ARCX" for record in records)

    asyncio.run(scenario())
