"""Strict offline Reference ingestion orchestration tests."""

import asyncio
from pathlib import Path

import pytest

from quantos.data.exceptions import DataValidationError
from quantos.data.reference import (
    LocalTradingCalendarStore,
    MemoryReferenceDataAdapter,
    RawInstrumentRecord,
    RawTradingSessionRecord,
    ReferenceIngestionService,
)
from tests.unit.data.reference_helpers import MemoryInstrumentRepository


def instrument_raw() -> RawInstrumentRecord:
    return RawInstrumentRecord(
        raw_symbol=" TEST_A ",
        raw_exchange=" testex ",
        raw_name="Synthetic A",
        raw_asset_type="stock",
        raw_currency="CNY",
        raw_lot_size="100",
        raw_tick_size="0.01",
        raw_listing_date="2026-01-01",
    )


def session_raw() -> RawTradingSessionRecord:
    return RawTradingSessionRecord(
        raw_exchange="testex",
        raw_trading_date="2026-01-05",
        raw_open_time="2026-01-05T09:30:00+08:00",
        raw_close_time="2026-01-05T15:00:00+08:00",
    )


def test_strict_pipeline_ingests_instrument_and_calendar(tmp_path: Path) -> None:
    repository = MemoryInstrumentRepository()
    store = LocalTradingCalendarStore(tmp_path)
    adapter = MemoryReferenceDataAdapter(
        instruments=(instrument_raw(),), trading_sessions=(session_raw(),)
    )
    service = ReferenceIngestionService(
        adapter=adapter,
        instrument_repository=repository,
        calendar_store=store,
    )

    instrument_result = asyncio.run(service.ingest_instruments())
    calendar_result = asyncio.run(service.ingest_trading_sessions())

    assert instrument_result.received_records == 1
    assert instrument_result.records_written == 1
    assert repository.instruments[0].symbol == "TEST_A"
    assert calendar_result.records_written == 1


def test_strict_instrument_batch_rejects_all_before_writing_duplicates(
    tmp_path: Path,
) -> None:
    repository = MemoryInstrumentRepository()
    service = ReferenceIngestionService(
        adapter=MemoryReferenceDataAdapter(
            instruments=(instrument_raw(), instrument_raw())
        ),
        instrument_repository=repository,
        calendar_store=LocalTradingCalendarStore(tmp_path),
    )

    with pytest.raises(DataValidationError):
        asyncio.run(service.ingest_instruments())

    assert repository.instruments == []
