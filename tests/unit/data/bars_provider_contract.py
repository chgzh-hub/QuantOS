"""Reusable capability-scoped contract for Bar-capable DataProviders."""

import asyncio
from datetime import datetime, timedelta

from quantos.core.enums import Timeframe
from quantos.data import DataProvider, HistoricalBarsRequest


def assert_bars_provider_contract(
    provider: DataProvider, *, base_time: datetime
) -> None:
    """Check range, deterministic order, total limit, and source semantics."""
    request = HistoricalBarsRequest(
        symbols=("BBB", "AAA"),
        exchange="XTEST",
        start=base_time,
        end=base_time + timedelta(days=2),
        timeframe=Timeframe.ONE_DAY,
        limit=2,
    )
    first = asyncio.run(provider.get_bars(request))
    second = asyncio.run(provider.get_bars(request))

    assert provider.capabilities.supports_bars is True
    assert first.bars == second.bars
    assert tuple(bar.symbol for bar in first.bars) == ("AAA", "AAA")
    assert all(
        base_time <= bar.timestamp < base_time + timedelta(days=2)
        for bar in first.bars
    )
    assert first.source.provider_name == provider.provider_name
    assert first.received_at >= first.requested_at
