"""Unified provider test with real disposable PostgreSQL and real Parquet."""

import asyncio
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from quantos.config import Settings
from quantos.data import HistoricalBarsRequest, TradingCalendarRequest
from quantos.data.providers import ParquetDataProvider
from quantos.data.reference import (
    InstrumentReferenceService,
    LocalTradingCalendarStore,
    is_instrument_active_on,
)
from quantos.data.storage import LocalBarStore
from quantos.db import create_database_resources
from quantos.persistence import DuplicateEntityError
from quantos.persistence.repositories import SQLAlchemyInstrumentRepository
from tests.unit.data.factories import BASE_TIME, make_bar
from tests.unit.data.reference_helpers import (
    make_reference_instrument,
    make_reference_session,
)


def test_unified_provider_uses_authoritative_postgres_and_real_parquet(
    test_database_settings: Settings, tmp_path: Path
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemyInstrumentRepository(resources.session_factory)
        instrument = make_reference_instrument()
        instrument_service = InstrumentReferenceService(repository)
        bar_store = LocalBarStore(tmp_path)
        calendar_store = LocalTradingCalendarStore(tmp_path)
        provider = ParquetDataProvider(bar_store, calendar_store, instrument_service)
        try:
            await repository.add(instrument)
            await bar_store.write_bars(
                (make_bar(symbol="TEST_A", exchange="TESTEX", timestamp=BASE_TIME),),
                source="synthetic-provider-test",
            )
            await calendar_store.write_sessions(
                (make_reference_session(),), source="synthetic-provider-test"
            )

            found = await provider.get_instrument(" TEST_A ", " testex ")
            missing = await provider.get_instrument("MISSING", "TESTEX")
            bars = await provider.get_bars(
                HistoricalBarsRequest(
                    symbols=("TEST_A",),
                    exchange="TESTEX",
                    start=BASE_TIME,
                    end=BASE_TIME + timedelta(days=1),
                    timeframe=make_bar().timeframe,
                )
            )
            calendar = await provider.get_trading_calendar(
                TradingCalendarRequest(
                    exchange="TESTEX",
                    start=date(2026, 1, 5),
                    end=date(2026, 1, 5),
                )
            )

            assert found == instrument
            assert missing is None
            assert len(bars.bars) == 1
            assert len(calendar.sessions) == 1
            assert provider.capabilities.supports_instruments
            assert provider.capabilities.supports_calendar
            assert not hasattr(provider, "session")
            assert is_instrument_active_on(instrument, date(2026, 1, 1))
            assert not is_instrument_active_on(instrument, date(2025, 12, 31))

            duplicate = instrument.model_copy(update={"instrument_id": uuid4()})
            with pytest.raises(DuplicateEntityError):
                await repository.add(duplicate)

            rebound_uuid = make_reference_instrument(
                symbol="TEST_B",
                instrument_id=instrument.instrument_id,
            )
            with pytest.raises(DuplicateEntityError):
                await repository.add(rebound_uuid)

            batch_first = make_reference_instrument(
                symbol="TEST_BATCH",
                instrument_id=uuid4(),
            )
            batch_conflict = make_reference_instrument(
                symbol="TEST_BATCH",
                instrument_id=uuid4(),
            )
            with pytest.raises(DuplicateEntityError):
                await repository.add_many((batch_first, batch_conflict))
            assert (
                await repository.get_by_id(batch_first.instrument_id)
                is None
            )
            assert (
                await repository.get_by_id(batch_conflict.instrument_id)
                is None
            )
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())
