"""Reusable contract assertions for Raw Bar source adapters."""

import asyncio

from quantos.core.models import Bar
from quantos.data.adapters import DataSourceAdapter
from quantos.data.ingestion import IngestionRequest, RawBarRecord
from quantos.data.normalization import BarNormalizer


def assert_raw_bar_adapter_contract(
    adapter: DataSourceAdapter,
    request: IngestionRequest,
) -> None:
    """Verify async determinism, immutability, range, and Raw-only output."""
    snapshot = request.model_dump()
    first = asyncio.run(adapter.fetch_bars(request))
    second = asyncio.run(adapter.fetch_bars(request))

    assert first == second
    assert request.model_dump() == snapshot
    assert isinstance(first, tuple)
    assert all(isinstance(record, RawBarRecord) for record in first)
    assert not any(isinstance(record, Bar) for record in first)
    assert all(
        record.raw_exchange.strip().upper() == request.exchange for record in first
    )
    normalized = BarNormalizer().normalize(first)
    assert normalized.rejected == ()
    assert all(
        request.start <= bar.timestamp < request.end for bar in normalized.normalized
    )
    assert all(record.source == request.source for record in first)
    assert adapter.adapter_name
    assert adapter.source_info.provider_name == adapter.adapter_name
