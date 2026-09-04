"""Unified provider test with real disposable PostgreSQL and real Parquet."""

import asyncio
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from quantos.config import Settings
from quantos.core.enums import AdjustmentType
from quantos.data import (
    DataValidationError,
    HistoricalBarsRequest,
    TradingCalendarRequest,
)
from quantos.data.providers import ParquetDataProvider
from quantos.data.reference import (
    InstrumentReferenceService,
    LocalAdjustmentFactorStore,
    LocalCorporateActionStore,
    LocalTradingCalendarStore,
    MemoryReferenceDataAdapter,
    RawAdjustmentFactorRecord,
    RawCorporateActionRecord,
    ReferenceIngestionService,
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
            assert await repository.get_by_id(batch_first.instrument_id) is None
            assert await repository.get_by_id(batch_conflict.instrument_id) is None
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_action_ingestion_uses_authoritative_postgres_instrument(
    test_database_settings: Settings, tmp_path: Path
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemyInstrumentRepository(resources.session_factory)
        instrument = make_reference_instrument(symbol="TEST_CA")
        instrument_service = InstrumentReferenceService(repository)
        action_store = LocalCorporateActionStore(tmp_path)
        factor_store = LocalAdjustmentFactorStore(tmp_path)
        source = "synthetic-postgres-reference"
        adapter = MemoryReferenceDataAdapter(
            source_name=source,
            corporate_actions=(
                RawCorporateActionRecord(
                    raw_instrument_id=instrument.instrument_id,
                    raw_symbol=instrument.symbol,
                    raw_exchange=instrument.exchange,
                    raw_action_type="cash_dividend",
                    raw_ex_date="2026-01-05",
                    raw_cash_amount="0.1",
                    raw_currency="CNY",
                    raw_source=source,
                ),
            ),
            adjustment_factors=(
                RawAdjustmentFactorRecord(
                    raw_instrument_id=instrument.instrument_id,
                    raw_symbol=instrument.symbol,
                    raw_exchange=instrument.exchange,
                    raw_effective_date="2026-01-01",
                    raw_adjustment_type="forward",
                    raw_factor="0.99",
                    raw_source=source,
                ),
            ),
        )
        service = ReferenceIngestionService(
            adapter=adapter,
            instrument_repository=repository,
            calendar_store=LocalTradingCalendarStore(tmp_path),
            instrument_reference=instrument_service,
            corporate_action_store=action_store,
            adjustment_factor_store=factor_store,
        )
        try:
            await repository.add(instrument)
            action_result = await service.ingest_corporate_actions()
            factor_result = await service.ingest_adjustment_factors()
            selected = await factor_store.get_factor_for_date(
                instrument.instrument_id,
                date(2026, 1, 5),
                AdjustmentType.FORWARD,
            )

            assert action_result.records_written == 1
            assert factor_result.records_written == 1
            assert selected is not None and selected.factor == Decimal("0.99")

            mismatched = instrument.model_copy(update={"instrument_id": uuid4()})
            bad_adapter = MemoryReferenceDataAdapter(
                source_name=source,
                adjustment_factors=(
                    RawAdjustmentFactorRecord(
                        raw_instrument_id=mismatched.instrument_id,
                        raw_symbol=instrument.symbol,
                        raw_exchange=instrument.exchange,
                        raw_effective_date="2026-01-02",
                        raw_adjustment_type="forward",
                        raw_factor="0.98",
                        raw_source=source,
                    ),
                ),
            )
            bad_service = ReferenceIngestionService(
                adapter=bad_adapter,
                instrument_repository=repository,
                calendar_store=LocalTradingCalendarStore(tmp_path),
                instrument_reference=instrument_service,
                corporate_action_store=action_store,
                adjustment_factor_store=factor_store,
            )
            with pytest.raises(DataValidationError, match="authoritative Instrument"):
                await bad_service.ingest_adjustment_factors()
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())
