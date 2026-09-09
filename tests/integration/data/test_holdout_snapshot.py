"""End-to-end frozen holdout Snapshot checks using only local fixture facts."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from quantos.core.enums import AdjustmentType, CorporateActionType, Timeframe
from quantos.core.models import Bar, CorporateAction
from quantos.data import HistoricalBarsRequest
from quantos.data.real_market.arcx_calendar_2022_2024 import multi_year_arcx_sessions
from quantos.data.real_market.arcx_calendar_2025 import arcx_2025_sessions
from quantos.data.real_market.holdout_scope import HOLDOUT_SNAPSHOT_START
from quantos.data.real_market.verification_scope import live_spy_instrument
from quantos.data.reference import (
    InstrumentReferenceService,
    LocalCorporateActionStore,
    LocalTradingCalendarStore,
)
from quantos.data.snapshot import (
    DatasetComponentType,
    DatasetSnapshotBuilder,
    DatasetSnapshotRequest,
    DatasetSnapshotStore,
    SnapshotDataProvider,
)
from quantos.data.storage import LocalBarStore
from quantos.research import (
    HOLDOUT_END,
    HOLDOUT_START,
    ResearchSplitType,
    ResearchTimeSplit,
    WarmupRangeResolver,
)
from quantos.research.holdout_dataset_models import EXPECTED_WARMUP_TIMESTAMPS
from tests.unit.data.reference_helpers import MemoryInstrumentRepository

UTC = timezone.utc
SOURCE = "fixture:tiingo:eod:v1"


def _bar(timestamp: datetime) -> Bar:
    return Bar(
        symbol="SPY",
        exchange="ARCX",
        timestamp=timestamp,
        open=Decimal("100"),
        high=Decimal("101"),
        low=Decimal("99"),
        close=Decimal("100"),
        volume=Decimal("1000"),
        timeframe=Timeframe.ONE_DAY,
    )


def test_holdout_snapshot_is_deterministic_offline_and_warmup_safe(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        instrument = live_spy_instrument()
        reference = InstrumentReferenceService(
            MemoryInstrumentRepository((instrument,))
        )
        bars = LocalBarStore(tmp_path)
        calendar = LocalTradingCalendarStore(tmp_path)
        actions = LocalCorporateActionStore(tmp_path)
        snapshots = DatasetSnapshotStore(tmp_path)
        context_sessions = tuple(
            item
            for item in multi_year_arcx_sessions()
            if item.close_time in EXPECTED_WARMUP_TIMESTAMPS
        )
        holdout_sessions = arcx_2025_sessions()
        await calendar.write_sessions(
            (*context_sessions, *holdout_sessions),
            source=SOURCE,
        )
        await bars.write_bars(
            tuple(
                _bar(item.close_time.astimezone(UTC))
                for item in (*context_sessions, *holdout_sessions)
            ),
            source=SOURCE,
        )
        await actions.write_corporate_actions(
            (
                CorporateAction(
                    instrument_id=instrument.instrument_id,
                    symbol="SPY",
                    exchange="ARCX",
                    action_type=CorporateActionType.CASH_DIVIDEND,
                    ex_date=datetime(2025, 3, 21, tzinfo=UTC).date(),
                    cash_amount=Decimal("1"),
                    currency="USD",
                    source=SOURCE,
                    created_at=datetime(2025, 3, 21, tzinfo=UTC),
                ),
            ),
            source=SOURCE,
        )
        builder = DatasetSnapshotBuilder(
            bar_store=bars,
            calendar_store=calendar,
            instrument_reference=reference,
            snapshot_store=snapshots,
            action_store=actions,
        )
        request = DatasetSnapshotRequest(
            name="fixture holdout",
            created_by="test-suite",
            instruments=(live_spy_mapping().instrument,),
            start=HOLDOUT_SNAPSHOT_START,
            end=HOLDOUT_END,
            timeframe=Timeframe.ONE_DAY,
            adjustment=AdjustmentType.NONE,
        )
        first = await builder.create(request)
        second = await builder.create(request)

        assert first.snapshot_id != second.snapshot_id
        assert first.snapshot_hash == second.snapshot_hash
        assert snapshots.require_valid(first.snapshot_id) == first
        assert any(
            component.component_type is DatasetComponentType.CORPORATE_ACTION_FILE
            and component.year == 2025
            for component in first.components
        )
        split = ResearchTimeSplit(
            split_type=ResearchSplitType.OUT_OF_SAMPLE,
            start=HOLDOUT_START,
            end=HOLDOUT_END,
        )
        resolved = await WarmupRangeResolver(snapshots).resolve(
            base_snapshot_id=first.snapshot_id,
            split=split,
            warmup_bars=5,
        )
        provider = SnapshotDataProvider(first.snapshot_id, snapshots)
        warmup = await provider.get_bars(
            HistoricalBarsRequest(
                symbols=("SPY",),
                exchange="ARCX",
                start=resolved.warmup_start,
                end=HOLDOUT_START,
                timeframe=Timeframe.ONE_DAY,
            )
        )
        holdout = await provider.get_bars(
            HistoricalBarsRequest(
                symbols=("SPY",),
                exchange="ARCX",
                start=HOLDOUT_START,
                end=HOLDOUT_END,
                timeframe=Timeframe.ONE_DAY,
            )
        )

        assert tuple(item.timestamp for item in warmup.bars) == (
            EXPECTED_WARMUP_TIMESTAMPS
        )
        assert all(item.timestamp < HOLDOUT_START for item in warmup.bars)
        assert len(holdout.bars) == 250

        bar_component = next(
            item
            for item in first.components
            if item.component_type is DatasetComponentType.BAR_FILE
            and item.year == 2025
        )
        component_path = snapshots.component_path(bar_component)
        original = component_path.read_bytes()
        component_path.write_bytes(original + b"tamper")
        assert not snapshots.validate(first.snapshot_id).valid

    from quantos.data.real_market.verification_scope import live_spy_mapping

    asyncio.run(scenario())
