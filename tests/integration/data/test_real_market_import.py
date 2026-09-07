"""Real-market fixture pipeline, atomicity, coverage, and snapshot E2E."""

import asyncio
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from quantos.core.enums import AdjustmentType, Timeframe
from quantos.core.models import Bar
from quantos.data import HistoricalBarsRequest
from quantos.data.adapters import DataSourceAdapter
from quantos.data.contracts import DataSourceInfo
from quantos.data.ingestion import IngestionRequest, RawBarRecord
from quantos.data.real_market.service import (
    RealMarketDataImportService,
    RealMarketEmptyResponseError,
    RealMarketImportError,
)
from quantos.data.snapshot import (
    DatasetSnapshotBuilder,
    DatasetSnapshotRequest,
    DatasetSnapshotStore,
    SnapshotDataProvider,
)
from tests.fixtures.real_market import (
    PRICES,
    SESSION_DATES,
    SPY_KEY,
    RealMarketComponents,
    alpha_vantage_payload,
    real_market_components,
)


class DuplicateAdapter(DataSourceAdapter):
    def __init__(self, base: DataSourceAdapter) -> None:
        self.base = base

    @property
    def adapter_name(self) -> str:
        return self.base.adapter_name

    @property
    def source_info(self) -> DataSourceInfo:
        return self.base.source_info

    async def fetch_bars(self, request: IngestionRequest) -> tuple[RawBarRecord, ...]:
        records = await self.base.fetch_bars(request)
        return records + (records[0],)


def service(components: RealMarketComponents) -> RealMarketDataImportService:
    return RealMarketDataImportService(
        adapter=components.adapter,
        mappings=components.mappings,
        instrument_reference=components.instrument_reference,
        calendar_store=components.calendar,
        bar_store=components.bar_store,
    )


def bars_request(components: RealMarketComponents) -> HistoricalBarsRequest:
    return HistoricalBarsRequest(
        symbols=("SPY",),
        exchange="ARCX",
        start=components.request.start,
        end=components.request.end,
        timeframe=Timeframe.ONE_DAY,
        adjustment=AdjustmentType.NONE,
    )


def test_full_fixture_import_is_atomic_factual_and_idempotent(tmp_path: Path) -> None:
    async def scenario() -> None:
        components = await real_market_components(tmp_path)
        importer = service(components)
        first = await importer.import_dataset(components.request)
        second = await importer.import_dataset(components.request)
        bars = await components.bar_store.read_bars(bars_request(components))
        assert len(bars) == 10
        assert first.received_count == first.normalized_count == 10
        assert first.written_count == 10
        assert first.skipped_count == 0
        assert second.written_count == 0
        assert second.skipped_count == 10
        assert first.request_hash == second.request_hash
        assert first.content_hash == second.content_hash
        assert first.lineage.source_content_hash == first.content_hash
        coverage = first.coverage.instruments[0]
        assert coverage.bar_count == coverage.trading_session_count == 10
        assert coverage.missing_session_count == 0
        assert coverage.coverage_ratio == Decimal("1")
        assert "fixture-credential" not in first.model_dump_json()
        assert (tmp_path / "manifest.json").is_file()
        assert not (tmp_path / ".staging").exists()

    asyncio.run(scenario())


def test_coverage_reports_missing_session_without_fabrication(tmp_path: Path) -> None:
    async def scenario() -> None:
        payload = alpha_vantage_payload(
            dates=SESSION_DATES[:-1],
            prices=PRICES[:-1],
        )
        components = await real_market_components(tmp_path, payload=payload)
        report = await service(components).import_dataset(components.request)
        coverage = report.coverage.instruments[0]
        assert coverage.bar_count == 9
        assert coverage.trading_session_count == 10
        assert coverage.missing_session_count == 1
        assert coverage.coverage_ratio == Decimal("0.9")

    asyncio.run(scenario())


def test_empty_response_fails_before_formal_write(tmp_path: Path) -> None:
    async def scenario() -> None:
        payload = {
            "Meta Data": {"2. Symbol": "SPY", "5. Time Zone": "US/Eastern"},
            "Time Series (Daily)": {},
        }
        components = await real_market_components(tmp_path, payload=payload)
        with pytest.raises(RealMarketEmptyResponseError, match="no Bars"):
            await service(components).import_dataset(components.request)
        assert await components.bar_store.list_files() == ()
        assert not (tmp_path / "manifest.json").exists()

    asyncio.run(scenario())


def test_duplicate_provider_record_fails_quality_without_write(tmp_path: Path) -> None:
    async def scenario() -> None:
        components = await real_market_components(tmp_path)
        importer = RealMarketDataImportService(
            adapter=DuplicateAdapter(components.adapter),
            mappings=components.mappings,
            instrument_reference=components.instrument_reference,
            calendar_store=components.calendar,
            bar_store=components.bar_store,
        )
        with pytest.raises(RealMarketImportError, match="quality gate"):
            await importer.import_dataset(components.request)
        assert await components.bar_store.list_files() == ()
        assert not (tmp_path / "manifest.json").exists()

    asyncio.run(scenario())


def test_reference_mismatch_fails_before_network_and_write(tmp_path: Path) -> None:
    async def scenario() -> None:
        components = await real_market_components(tmp_path)
        components.repository.instruments.clear()
        with pytest.raises(RealMarketImportError, match="Instrument Master"):
            await service(components).import_dataset(components.request)
        assert components.transport.calls == 0
        assert await components.bar_store.list_files() == ()

    asyncio.run(scenario())


def test_revision_conflict_does_not_overwrite_committed_bar(tmp_path: Path) -> None:
    async def scenario() -> None:
        components = await real_market_components(tmp_path)
        importer = service(components)
        await importer.import_dataset(components.request)
        before = await components.bar_store.read_bars(bars_request(components))
        changed = alpha_vantage_payload()
        series = changed["Time Series (Daily)"]
        assert isinstance(series, dict)
        row = series[SESSION_DATES[0].isoformat()]
        assert isinstance(row, dict)
        row["4. close"] = "471.00"
        components.transport.payload = changed
        with pytest.raises(RealMarketImportError, match="atomically"):
            await importer.import_dataset(components.request)
        after = await components.bar_store.read_bars(bars_request(components))
        assert before == after
        assert not (tmp_path / ".staging").exists()

    asyncio.run(scenario())


def test_snapshot_provider_is_frozen_and_reproducible(tmp_path: Path) -> None:
    async def scenario() -> None:
        components = await real_market_components(tmp_path)
        await service(components).import_dataset(components.request)
        store = DatasetSnapshotStore(tmp_path)
        builder = DatasetSnapshotBuilder(
            bar_store=components.bar_store,
            calendar_store=components.calendar,
            instrument_reference=components.instrument_reference,
            snapshot_store=store,
        )
        declaration = DatasetSnapshotRequest(
            name="M1-06 frozen SPY real-market fixture",
            description="Provider-shaped fixture; not a live download.",
            created_by="human:test-researcher",
            instruments=(SPY_KEY,),
            start=components.request.start,
            end=components.request.end,
            timeframe=Timeframe.ONE_DAY,
            adjustment=AdjustmentType.NONE,
        )
        first = await builder.create(declaration)
        second = await builder.create(declaration)
        provider = SnapshotDataProvider(first.snapshot_id, store)
        before = await provider.get_bars(bars_request(components))
        await components.bar_store.write_bars(
            (
                Bar(
                    symbol="SPY",
                    exchange="ARCX",
                    timestamp=components.request.end + timedelta(hours=20),
                    open=Decimal("500"),
                    high=Decimal("501"),
                    low=Decimal("499"),
                    close=Decimal("500"),
                    volume=Decimal("1"),
                    timeframe=Timeframe.ONE_DAY,
                ),
            ),
            source="fixture:provider-drift",
        )
        after = await provider.get_bars(bars_request(components))
        assert before.bars == after.bars
        assert len(before.bars) == 10
        assert before.adjustment is AdjustmentType.NONE
        assert first.snapshot_id != second.snapshot_id
        assert first.snapshot_hash == second.snapshot_hash
        assert store.validate(first.snapshot_id).valid

    asyncio.run(scenario())
