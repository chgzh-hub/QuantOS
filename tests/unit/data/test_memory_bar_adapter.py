"""MemoryBarAdapter filtering and reusable Raw adapter contract."""

import asyncio
from datetime import timedelta

from quantos.core.enums import Timeframe
from quantos.data.adapters import MemoryBarAdapter
from tests.unit.data.ingestion_factories import (
    INGESTION_TIME,
    make_ingestion_request,
    make_raw_bar,
)
from tests.unit.data.raw_adapter_contract import assert_raw_bar_adapter_contract


def test_memory_adapter_satisfies_raw_contract() -> None:
    adapter = MemoryBarAdapter(
        (
            make_raw_bar(symbol="TEST_B", timestamp=INGESTION_TIME + timedelta(days=1)),
            make_raw_bar(),
        )
    )
    assert_raw_bar_adapter_contract(adapter, make_ingestion_request())


def test_memory_adapter_filters_request_without_mutating_input() -> None:
    included = make_raw_bar()
    records = (
        included,
        make_raw_bar(timestamp=INGESTION_TIME - timedelta(days=2)),
        make_raw_bar(exchange="OTHER"),
        make_raw_bar(timeframe=Timeframe.ONE_MINUTE),
        make_raw_bar(symbol="EXTRA"),
    )
    adapter = MemoryBarAdapter(records)

    result = asyncio.run(adapter.fetch_bars(make_ingestion_request()))

    assert result == (included,)
    assert records[0] is included


def test_memory_adapter_preserves_deterministic_input_order() -> None:
    records = (
        make_raw_bar(symbol="TEST_B", timestamp=INGESTION_TIME + timedelta(days=1)),
        make_raw_bar(symbol="TEST_A"),
    )
    adapter = MemoryBarAdapter(records)

    result = asyncio.run(adapter.fetch_bars(make_ingestion_request()))

    assert result == records


def test_malformed_and_naive_values_reach_normalizer_for_explicit_rejection() -> None:
    records = (
        make_raw_bar(timestamp="not-a-timestamp"),
        make_raw_bar(timestamp=INGESTION_TIME.replace(tzinfo=None)),
        make_raw_bar(timeframe="unsupported"),
    )

    result = asyncio.run(MemoryBarAdapter(records).fetch_bars(make_ingestion_request()))

    assert result == records
