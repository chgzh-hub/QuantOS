"""Tiingo fixture E2E across Bar, Corporate Action, and Snapshot boundaries."""

import asyncio
from datetime import datetime, timezone
from pathlib import Path

import pytest

from quantos.core.enums import AdjustmentType, Timeframe
from quantos.data import HistoricalBarsRequest
from quantos.data.adapters import ProviderInstrumentMappingRegistry, TiingoEodAdapter
from quantos.data.real_market import RealDataSource, RealMarketDatasetRequest
from quantos.data.real_market.qualification import RealMarketResearchRange
from quantos.data.real_market.tiingo_service import TiingoMultiYearImportService
from quantos.data.real_market.verification_scope import (
    SPY_KEY,
    live_spy_instrument,
    live_spy_mapping,
)
from quantos.data.reference import (
    InstrumentReferenceService,
    LocalCorporateActionStore,
    LocalTradingCalendarStore,
)
from quantos.data.revision import (
    HistoricalDataRevisionConflict,
    HistoricalRevisionRegistry,
    ReviewDecision,
    VerificationEvidence,
    VerificationSourceType,
    review_revision,
)
from quantos.data.snapshot import (
    DatasetComponentType,
    DatasetSnapshotBuilder,
    DatasetSnapshotRequest,
    DatasetSnapshotStore,
    SnapshotDataProvider,
)
from quantos.data.storage import LocalBarStore
from tests.fixtures.tiingo import (
    TIINGO_DATES,
    StaticTiingoTransport,
    session,
    tiingo_prices,
)
from tests.unit.data.reference_helpers import MemoryInstrumentRepository

START = datetime(2024, 1, 2, tzinfo=timezone.utc)
END = datetime(2024, 1, 5, tzinfo=timezone.utc)


class Fixture:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.repository = MemoryInstrumentRepository((live_spy_instrument(),))
        self.reference = InstrumentReferenceService(self.repository)
        self.calendar = LocalTradingCalendarStore(root)
        self.bars = LocalBarStore(root)
        self.actions = LocalCorporateActionStore(root)
        self.mappings = ProviderInstrumentMappingRegistry((live_spy_mapping(),))
        self.transport = StaticTiingoTransport()
        self.adapter = TiingoEodAdapter(
            token="fixture-tiingo-token",
            mappings=self.mappings,
            calendar_store=self.calendar,
            transport=self.transport,
        )
        self.request = RealMarketDatasetRequest.create(
            instruments=(SPY_KEY,),
            start=START,
            end=END,
            created_by="human:test",
            source=RealDataSource.TIINGO,
            adapter_version=1,
        )
        self.research_range = RealMarketResearchRange.create(
            instrument=SPY_KEY,
            start=START,
            end=END,
            source=RealDataSource.TIINGO,
            adapter_version=1,
        )

    async def prepare(self) -> None:
        await self.calendar.write_sessions(
            tuple(session(value) for value in TIINGO_DATES),
            source="fixture:explicit-arcx-calendar",
        )

    def service(
        self, revision_registry: HistoricalRevisionRegistry | None = None
    ) -> TiingoMultiYearImportService:
        return TiingoMultiYearImportService(
            adapter=self.adapter,
            mappings=self.mappings,
            instrument_reference=self.reference,
            calendar_store=self.calendar,
            bar_store=self.bars,
            action_store=self.actions,
            revision_registry=revision_registry,
        )


def bars_request() -> HistoricalBarsRequest:
    return HistoricalBarsRequest(
        symbols=("SPY",),
        exchange="ARCX",
        start=START,
        end=END,
        timeframe=Timeframe.ONE_DAY,
        adjustment=AdjustmentType.NONE,
    )


def test_incremental_import_and_actions_are_idempotent(tmp_path: Path) -> None:
    async def scenario() -> None:
        fixture = Fixture(tmp_path)
        await fixture.prepare()
        first = await fixture.service().import_dataset(
            request=fixture.request,
            research_range=fixture.research_range,
        )
        second = await fixture.service().import_dataset(
            request=fixture.request,
            research_range=fixture.research_range,
        )
        actions = await fixture.actions.list_corporate_actions(
            instrument_id=live_spy_instrument().instrument_id
        )

        assert first.bars_written == 3
        assert first.bars_skipped == 0
        assert first.actions_written == 2
        assert first.actions_skipped == 0
        assert first.dividends_detected == 1
        assert first.splits_detected == 1
        assert second.bars_written == 0
        assert second.bars_skipped == 3
        assert second.actions_written == 0
        assert second.actions_skipped == 2
        assert len(actions) == 2
        assert first.bar_content_hash == second.bar_content_hash
        assert first.action_content_hash == second.action_content_hash

    asyncio.run(scenario())


def test_action_revision_conflict_fails_before_bar_reimport(tmp_path: Path) -> None:
    async def scenario() -> None:
        fixture = Fixture(tmp_path)
        await fixture.prepare()
        await fixture.service().import_dataset(
            request=fixture.request,
            research_range=fixture.research_range,
        )
        before = await fixture.bars.read_bars(bars_request())
        actions_before = await fixture.actions.list_corporate_actions(
            instrument_id=live_spy_instrument().instrument_id
        )
        changed = tiingo_prices()
        changed[1]["divCash"] = "0.30"
        fixture.transport.prices = changed

        with pytest.raises(
            HistoricalDataRevisionConflict, match="explicit review"
        ) as caught:
            await fixture.service().import_dataset(
                request=fixture.request,
                research_range=fixture.research_range,
            )
        assert await fixture.bars.read_bars(bars_request()) == before
        staged = caught.value.registry
        assert staged is not None
        conflict = staged.conflicts[0]
        old_observation = next(
            item
            for item in staged.observations
            if item.observation_id == conflict.old_observation_id
        )
        evidence = VerificationEvidence.create(
            source_name="fixture issuer",
            source_type=VerificationSourceType.ISSUER,
            source_location="https://issuer.test/official.xlsx",
            document_identity="fixture official distribution",
            document_as_of="fixture-v1",
            retrieved_at=datetime(2026, 9, 12, tzinfo=timezone.utc),
            logical_action_id=conflict.logical_action_id,
            verified_fields=old_observation.observed_fields,
            source_document_hash="1" * 64,
        )
        reviewed = review_revision(
            staged,
            conflict_id=conflict.conflict_id,
            decision=ReviewDecision.CONFIRM_EXISTING,
            evidence=(evidence,),
            reviewed_by="human:test",
            reviewed_at=datetime(2026, 9, 12, tzinfo=timezone.utc),
            rationale="Fixture issuer evidence confirms the frozen fact.",
        )
        resumed = await fixture.service(reviewed).import_dataset(
            request=fixture.request, research_range=fixture.research_range
        )
        assert resumed.actions_skipped == 2
        assert len(resumed.revision_bindings) == 1
        assert resumed.revision_bindings[0].canonical_version == 1
        assert await fixture.actions.list_corporate_actions(
            instrument_id=live_spy_instrument().instrument_id
        ) == actions_before

    asyncio.run(scenario())


def test_raw_snapshot_pins_actions_reloads_and_reads_offline(tmp_path: Path) -> None:
    async def scenario() -> None:
        fixture = Fixture(tmp_path)
        await fixture.prepare()
        await fixture.service().import_dataset(
            request=fixture.request,
            research_range=fixture.research_range,
        )
        snapshots = DatasetSnapshotStore(tmp_path)
        builder = DatasetSnapshotBuilder(
            bar_store=fixture.bars,
            calendar_store=fixture.calendar,
            instrument_reference=fixture.reference,
            snapshot_store=snapshots,
            action_store=fixture.actions,
        )
        declaration = DatasetSnapshotRequest(
            name="Tiingo fixture archival raw Snapshot",
            description="Fixture only; no strategy evaluation.",
            created_by="human:test",
            instruments=(SPY_KEY,),
            start=START,
            end=END,
            timeframe=Timeframe.ONE_DAY,
            adjustment=AdjustmentType.NONE,
        )
        first = await builder.create(declaration)
        second = await builder.create(declaration)
        snapshot_path = (
            tmp_path / "snapshots" / str(first.snapshot_id) / "snapshot.json"
        )
        frozen_before_drift = snapshot_path.read_bytes()
        manifest_before_drift = (tmp_path / "manifest.json").read_bytes()
        await fixture.service().import_dataset(
            request=fixture.request,
            research_range=fixture.research_range,
        )
        reloaded = DatasetSnapshotStore(tmp_path)
        offline = await SnapshotDataProvider(first.snapshot_id, reloaded).get_bars(
            bars_request()
        )
        component_types = {item.component_type for item in first.components}

        assert DatasetComponentType.CORPORATE_ACTION_FILE in component_types
        assert first.snapshot_id != second.snapshot_id
        assert first.snapshot_hash == second.snapshot_hash
        assert (tmp_path / "manifest.json").read_bytes() != manifest_before_drift
        assert snapshot_path.read_bytes() == frozen_before_drift
        assert reloaded.validate(first.snapshot_id).valid
        assert len(offline.bars) == 3

    asyncio.run(scenario())


def test_existing_subset_extends_without_overwriting_history(tmp_path: Path) -> None:
    async def scenario() -> None:
        fixture = Fixture(tmp_path)
        await fixture.prepare()
        subset_end = datetime(2024, 1, 4, tzinfo=timezone.utc)
        subset_request = RealMarketDatasetRequest.create(
            instruments=(SPY_KEY,),
            start=START,
            end=subset_end,
            created_by="human:test",
            source=RealDataSource.TIINGO,
            adapter_version=1,
        )
        subset_range = RealMarketResearchRange.create(
            instrument=SPY_KEY,
            start=START,
            end=subset_end,
            source=RealDataSource.TIINGO,
            adapter_version=1,
        )

        subset = await fixture.service().import_dataset(
            request=subset_request,
            research_range=subset_range,
        )
        extended = await fixture.service().import_dataset(
            request=fixture.request,
            research_range=fixture.research_range,
        )
        bars = await fixture.bars.read_bars(bars_request())
        actions = await fixture.actions.list_corporate_actions(
            instrument_id=live_spy_instrument().instrument_id
        )

        assert subset.bars_written == 2
        assert subset.actions_written == 1
        assert extended.bars_written == 1
        assert extended.bars_skipped == 2
        assert extended.actions_written == 1
        assert extended.actions_skipped == 1
        assert len(bars) == 3
        assert len(actions) == 2

    asyncio.run(scenario())
