"""Dataset Snapshot integration with authoritative disposable PostgreSQL."""

import asyncio
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from quantos.config import Settings
from quantos.core.enums import AdjustmentType, Timeframe
from quantos.core.models import AdjustmentFactor, Bar
from quantos.data import HistoricalBarsRequest
from quantos.data.reference import (
    InstrumentReferenceService,
    LocalAdjustmentFactorStore,
    LocalTradingCalendarStore,
)
from quantos.data.snapshot import (
    DatasetSnapshotBuilder,
    DatasetSnapshotRequest,
    DatasetSnapshotStore,
    InstrumentKey,
    SnapshotDataProvider,
)
from quantos.data.storage import LocalBarStore
from quantos.db import create_database_resources
from quantos.persistence.repositories import SQLAlchemyInstrumentRepository
from tests.unit.data.reference_helpers import (
    make_reference_instrument,
    make_reference_session,
)


def test_builder_freezes_real_postgres_instrument_and_real_parquet(
    test_database_settings: Settings, tmp_path: Path
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemyInstrumentRepository(resources.session_factory)
        instrument = make_reference_instrument(
            symbol="SNAPSHOT_PG",
            instrument_id=uuid4(),
        ).model_copy(update={"name": "PostgreSQL Version A"})
        timestamp = datetime(2026, 1, 5, 2, tzinfo=timezone.utc)
        bar = Bar(
            symbol=instrument.symbol,
            exchange=instrument.exchange,
            timestamp=timestamp,
            open=Decimal("100"),
            high=Decimal("110"),
            low=Decimal("90"),
            close=Decimal("105"),
            volume=Decimal("1000"),
            timeframe=Timeframe.ONE_DAY,
        )
        factor = AdjustmentFactor(
            instrument_id=instrument.instrument_id,
            symbol=instrument.symbol,
            exchange=instrument.exchange,
            effective_date=date(2025, 12, 31),
            adjustment_type=AdjustmentType.FORWARD,
            factor=Decimal("0.5"),
            source="synthetic-postgres-snapshot",
        )
        bars = LocalBarStore(tmp_path)
        calendar = LocalTradingCalendarStore(tmp_path)
        factors = LocalAdjustmentFactorStore(tmp_path)
        snapshots = DatasetSnapshotStore(tmp_path)
        try:
            await repository.add(instrument)
            await bars.write_bars((bar,), source="synthetic-postgres-snapshot")
            await calendar.write_sessions(
                (make_reference_session(),), source="synthetic-postgres-snapshot"
            )
            await factors.write_adjustment_factors(
                (factor,), source="synthetic-postgres-snapshot"
            )
            builder = DatasetSnapshotBuilder(
                bar_store=bars,
                calendar_store=calendar,
                instrument_reference=InstrumentReferenceService(repository),
                factor_store=factors,
                snapshot_store=snapshots,
            )
            snapshot = await builder.create(
                DatasetSnapshotRequest(
                    name="real PostgreSQL snapshot",
                    created_by="test-suite",
                    instruments=(
                        InstrumentKey(
                            symbol=instrument.symbol,
                            exchange=instrument.exchange,
                        ),
                    ),
                    start=datetime(2026, 1, 5, tzinfo=timezone.utc),
                    end=datetime(2026, 1, 6, tzinfo=timezone.utc),
                    timeframe=Timeframe.ONE_DAY,
                    adjustment=AdjustmentType.FORWARD,
                )
            )
        finally:
            await resources.engine.dispose()

        provider = SnapshotDataProvider(snapshot.snapshot_id, snapshots)
        frozen_instrument = await provider.get_instrument(
            instrument.symbol, instrument.exchange
        )
        adjusted = await provider.get_bars(
            HistoricalBarsRequest(
                symbols=(instrument.symbol,),
                exchange=instrument.exchange,
                start=datetime(2026, 1, 5, tzinfo=timezone.utc),
                end=datetime(2026, 1, 6, tzinfo=timezone.utc),
                timeframe=Timeframe.ONE_DAY,
                adjustment=AdjustmentType.FORWARD,
            )
        )

        assert frozen_instrument == instrument
        assert adjusted.bars[0].open == Decimal("50.0")
        assert snapshots.validate(snapshot.snapshot_id).valid

    asyncio.run(scenario())
