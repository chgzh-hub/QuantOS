"""Fail-closed builder for immutable Dataset Snapshots."""

from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from quantos.core.enums import AdjustmentType
from quantos.core.models import Instrument
from quantos.core.time import utc_now
from quantos.data.contracts import HistoricalBarsRequest
from quantos.data.reference import InstrumentReferenceService
from quantos.data.reference.action_store import (
    LocalAdjustmentFactorStore,
    LocalCorporateActionStore,
)
from quantos.data.reference.models import ReferenceFileMetadata, ReferenceSchema
from quantos.data.reference.store import LocalTradingCalendarStore
from quantos.data.snapshot.exceptions import SnapshotDataNotAvailableError
from quantos.data.snapshot.hashing import (
    compute_instrument_fingerprint,
    compute_snapshot_hash,
    instrument_component,
)
from quantos.data.snapshot.models import (
    DatasetComponent,
    DatasetComponentType,
    DatasetSnapshot,
    DatasetSnapshotRequest,
    InstrumentMasterFingerprint,
)
from quantos.data.snapshot.store import DatasetSnapshotStore
from quantos.data.storage.models import BarFileMetadata
from quantos.data.storage.store import LocalBarStore, compute_file_sha256


class DatasetSnapshotBuilder:
    """Resolve current committed files once, validate them, then pin them."""

    def __init__(
        self,
        *,
        bar_store: LocalBarStore,
        calendar_store: LocalTradingCalendarStore,
        instrument_reference: InstrumentReferenceService,
        snapshot_store: DatasetSnapshotStore,
        factor_store: LocalAdjustmentFactorStore | None = None,
        action_store: LocalCorporateActionStore | None = None,
    ) -> None:
        self._bar_store = bar_store
        self._calendar_store = calendar_store
        self._instrument_reference = instrument_reference
        self._snapshot_store = snapshot_store
        self._factor_store = factor_store
        self._action_store = action_store

    async def create(self, request: DatasetSnapshotRequest) -> DatasetSnapshot:
        instruments = await self._freeze_instruments(request)
        bar_entries = await self._select_bar_files(request)
        calendar_entries = await self._select_calendar_files(request)
        factor_entries = await self._select_factor_files(request, instruments)
        action_entries = await self._select_action_files(request)

        snapshot_id = uuid4()
        components = [self._bar_component(item) for item in bar_entries]
        components.extend(self._reference_component(item) for item in calendar_entries)
        components.extend(self._reference_component(item) for item in factor_entries)
        components.extend(self._reference_component(item) for item in action_entries)
        components.append(
            instrument_component(snapshot_id=snapshot_id, instruments=instruments)
        )
        ordered = tuple(sorted(components, key=self._component_sort_key))
        generated_at = utc_now()
        fingerprint = InstrumentMasterFingerprint(
            fingerprint=compute_instrument_fingerprint(instruments),
            record_count=len(instruments),
            generated_at=generated_at,
        )
        snapshot = DatasetSnapshot(
            snapshot_id=snapshot_id,
            name=request.name,
            description=request.description,
            created_at=generated_at,
            created_by=request.created_by,
            scope=request,
            components=ordered,
            instrument_fingerprint=fingerprint,
            snapshot_hash=compute_snapshot_hash(scope=request, components=ordered),
        )
        return self._snapshot_store.create(snapshot, instruments)

    async def _freeze_instruments(
        self, request: DatasetSnapshotRequest
    ) -> tuple[Instrument, ...]:
        instruments: list[Instrument] = []
        for key in request.instruments:
            instrument = await self._instrument_reference.get_instrument(
                key.symbol, key.exchange
            )
            if instrument is None:
                raise SnapshotDataNotAvailableError(
                    "A requested Instrument is absent from the authoritative registry."
                )
            instruments.append(instrument)
        return tuple(
            sorted(
                instruments,
                key=lambda item: (
                    item.exchange,
                    item.symbol,
                    item.instrument_id.hex,
                ),
            )
        )

    async def _select_bar_files(
        self, request: DatasetSnapshotRequest
    ) -> tuple[BarFileMetadata, ...]:
        all_entries = await self._bar_store.list_files()
        exchanges = {key.exchange for key in request.instruments}
        candidates = tuple(
            item
            for item in all_entries
            if item.exchange in exchanges
            and item.timeframe is request.timeframe
            and item.end_timestamp >= request.start
            and item.start_timestamp < request.end
        )
        entries: list[BarFileMetadata] = []
        symbols_by_exchange = {
            exchange: {
                key.symbol for key in request.instruments if key.exchange == exchange
            }
            for exchange in exchanges
        }
        for entry in candidates:
            path = self._bar_store.root / entry.relative_path
            self._verify_file(path, entry.content_hash)
            try:
                records = pq.read_table(
                    path, columns=["symbol", "timestamp"]
                ).to_pylist()
            except (OSError, ValueError, pa.ArrowException) as error:
                raise SnapshotDataNotAvailableError(
                    "A committed Bar component cannot be inspected."
                ) from error
            if any(
                row["symbol"] in symbols_by_exchange[entry.exchange]
                and request.start <= row["timestamp"] < request.end
                for row in records
            ):
                entries.append(entry)
        if not entries:
            raise SnapshotDataNotAvailableError(
                "No committed Bar file covers the requested snapshot scope."
            )
        for key in request.instruments:
            bars = await self._bar_store.read_bars(
                HistoricalBarsRequest(
                    symbols=(key.symbol,),
                    exchange=key.exchange,
                    start=request.start,
                    end=request.end,
                    timeframe=request.timeframe,
                )
            )
            if not bars:
                raise SnapshotDataNotAvailableError(
                    "A requested Instrument has no Bar data in the snapshot range."
                )
        return tuple(entries)

    async def _select_calendar_files(
        self, request: DatasetSnapshotRequest
    ) -> tuple[ReferenceFileMetadata, ...]:
        start_date = request.start.date()
        end_date = (request.end - timedelta(microseconds=1)).date()
        exchanges = {key.exchange for key in request.instruments}
        all_entries = await self._calendar_store.list_files()
        entries = tuple(
            item
            for item in all_entries
            if item.exchange in exchanges
            and start_date.year <= item.partition_year <= end_date.year
        )
        for exchange in exchanges:
            sessions = await self._calendar_store.get_calendar(
                exchange, start_date, end_date
            )
            if not sessions:
                raise SnapshotDataNotAvailableError(
                    "Trading Calendar is absent from the requested snapshot scope."
                )
        if not entries:
            raise SnapshotDataNotAvailableError(
                "No committed Calendar file covers the requested snapshot scope."
            )
        for entry in entries:
            self._verify_file(
                self._calendar_store.root / entry.relative_path,
                entry.content_hash,
            )
        return entries

    async def _select_factor_files(
        self,
        request: DatasetSnapshotRequest,
        instruments: tuple[Instrument, ...],
    ) -> tuple[ReferenceFileMetadata, ...]:
        if request.adjustment is AdjustmentType.NONE:
            return ()
        if self._factor_store is None:
            raise SnapshotDataNotAvailableError(
                "Adjusted snapshot requires an Adjustment Factor Store."
            )
        start_date = request.start.date()
        end_date = (request.end - timedelta(microseconds=1)).date()
        required: set[tuple[str, AdjustmentType, int]] = set()
        for instrument in instruments:
            factors = await self._factor_store.get_adjustment_factors(
                instrument.instrument_id,
                request.adjustment,
                end=end_date,
            )
            before_or_at_start = tuple(
                factor for factor in factors if factor.effective_date <= start_date
            )
            in_range = tuple(
                factor
                for factor in factors
                if start_date < factor.effective_date <= end_date
            )
            if not before_or_at_start:
                raise SnapshotDataNotAvailableError(
                    "No cumulative Factor is effective at the snapshot start."
                )
            selected = (
                max(before_or_at_start, key=lambda item: item.effective_date),
                *in_range,
            )
            required.update(
                (factor.exchange, factor.adjustment_type, factor.effective_date.year)
                for factor in selected
            )
        all_entries = await self._factor_store.list_files()
        entries = tuple(
            item
            for item in all_entries
            if item.adjustment_type is not None
            and (item.exchange, item.adjustment_type, item.partition_year) in required
        )
        present = {
            (item.exchange, item.adjustment_type, item.partition_year)
            for item in entries
        }
        if present != required:
            raise SnapshotDataNotAvailableError(
                "A required committed Factor file is absent."
            )
        for entry in entries:
            self._verify_file(
                self._factor_store.root / entry.relative_path, entry.content_hash
            )
        return entries

    async def _select_action_files(
        self, request: DatasetSnapshotRequest
    ) -> tuple[ReferenceFileMetadata, ...]:
        """Corporate Action is optional provenance; factors are executable input."""
        if self._action_store is None or request.adjustment is AdjustmentType.NONE:
            return ()
        start_year = request.start.year
        end_year = (request.end - timedelta(microseconds=1)).year
        exchanges = {key.exchange for key in request.instruments}
        entries = tuple(
            item
            for item in await self._action_store.list_files()
            if item.exchange in exchanges
            and start_year <= item.partition_year <= end_year
        )
        for entry in entries:
            self._verify_file(
                self._action_store.root / entry.relative_path, entry.content_hash
            )
        return entries

    @staticmethod
    def _verify_file(path: Path, expected_hash: str) -> None:
        if path.is_symlink() or not path.is_file():
            raise SnapshotDataNotAvailableError(
                "A committed DataHub component is missing or unsafe."
            )
        if compute_file_sha256(path) != expected_hash:
            raise SnapshotDataNotAvailableError(
                "A committed DataHub component failed hash validation."
            )

    @staticmethod
    def _bar_component(entry: BarFileMetadata) -> DatasetComponent:
        return DatasetComponent(
            component_type=DatasetComponentType.BAR_FILE,
            source=entry.source,
            relative_path=entry.relative_path,
            content_hash=entry.content_hash,
            schema_name="bars",
            schema_version=entry.schema_version,
            record_count=entry.record_count,
            exchange=entry.exchange,
            timeframe=entry.timeframe,
            year=entry.partition_year,
            ingestion_id=entry.ingestion_id,
            lineage_id=entry.lineage_id,
        )

    @staticmethod
    def _reference_component(entry: ReferenceFileMetadata) -> DatasetComponent:
        mapping = {
            ReferenceSchema.TRADING_SESSIONS: (
                DatasetComponentType.TRADING_CALENDAR_FILE
            ),
            ReferenceSchema.CORPORATE_ACTIONS: (
                DatasetComponentType.CORPORATE_ACTION_FILE
            ),
            ReferenceSchema.ADJUSTMENT_FACTORS: (
                DatasetComponentType.ADJUSTMENT_FACTOR_FILE
            ),
        }
        return DatasetComponent(
            component_type=mapping[entry.schema_name],
            source=entry.source,
            relative_path=f"reference/{entry.relative_path}",
            content_hash=entry.content_hash,
            schema_name=entry.schema_name.value,
            schema_version=entry.schema_version,
            record_count=entry.record_count,
            exchange=entry.exchange,
            year=entry.partition_year,
            adjustment_type=entry.adjustment_type,
            ingestion_id=entry.ingestion_id,
            lineage_id=entry.lineage_id,
        )

    @staticmethod
    def _component_sort_key(component: DatasetComponent) -> tuple[str, str, str]:
        return (
            component.component_type.value,
            component.relative_path,
            component.content_hash,
        )
