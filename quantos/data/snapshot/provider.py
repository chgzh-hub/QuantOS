"""DataProvider exposing only one validated immutable Dataset Snapshot."""

from datetime import timedelta
from uuid import UUID

import pyarrow.parquet as pq  # type: ignore[import-untyped]

from quantos.core.enums import AdjustmentType, DataSourceType
from quantos.core.models import AdjustmentFactor, Bar, Instrument
from quantos.core.time import utc_now
from quantos.data.adjustment import BarAdjustmentService
from quantos.data.calendar import (
    TradingCalendarRequest,
    TradingCalendarResult,
    TradingSession,
)
from quantos.data.contracts import (
    BarsResult,
    DataProviderCapabilities,
    DataSourceInfo,
    HistoricalBarsRequest,
    LatestTickRequest,
    TicksResult,
    normalize_exchange,
)
from quantos.data.exceptions import (
    DataNotAvailableError,
    UnsupportedDataCapabilityError,
)
from quantos.data.provider import DataProvider
from quantos.data.quality import BarQualityValidator
from quantos.data.reference.action_codec import AdjustmentFactorParquetCodec
from quantos.data.reference.codec import TradingSessionParquetCodec
from quantos.data.snapshot.exceptions import SnapshotScopeError
from quantos.data.snapshot.models import DatasetComponentType, DatasetSnapshot
from quantos.data.snapshot.store import DatasetSnapshotStore
from quantos.data.storage.duckdb_query import DuckDBBarQuery


class SnapshotDataProvider(DataProvider):
    """Read a pinned dataset view without consulting any current manifest."""

    def __init__(self, snapshot_id: UUID, store: DatasetSnapshotStore) -> None:
        self._snapshot_id = snapshot_id
        self._store = store
        snapshot = store.require_valid(snapshot_id)
        self._capabilities = DataProviderCapabilities(
            supports_bars=True,
            supports_ticks=False,
            supports_calendar=True,
            supports_instruments=True,
            supported_adjustments=(snapshot.scope.adjustment,),
        )
        self._query = DuckDBBarQuery()
        self._bar_quality = BarQualityValidator()
        self._calendar_codec = TradingSessionParquetCodec()
        self._factor_codec = AdjustmentFactorParquetCodec()

    @property
    def snapshot_id(self) -> UUID:
        """Return the immutable snapshot identity this provider is pinned to."""
        return self._snapshot_id

    def require_valid_snapshot(self) -> DatasetSnapshot:
        """Revalidate pinned content before a controlled research run starts."""
        return self._validated_snapshot()

    @property
    def provider_name(self) -> str:
        return "dataset_snapshot"

    @property
    def capabilities(self) -> DataProviderCapabilities:
        return self._capabilities

    async def get_bars(self, request: HistoricalBarsRequest) -> BarsResult:
        snapshot = self._validated_snapshot()
        self._ensure_bar_scope(snapshot, request)
        requested_at = utc_now()
        components = tuple(
            item
            for item in snapshot.components
            if item.component_type is DatasetComponentType.BAR_FILE
            and item.exchange == request.exchange
            and item.timeframe is request.timeframe
        )
        bars = self._query.query(
            tuple(self._store.component_path(item) for item in components),
            symbols=request.symbols,
            exchange=request.exchange,
            timeframe=request.timeframe,
            start=request.start,
            end=request.end,
            limit=request.limit,
        )
        if not self._bar_quality.validate_bars(bars).is_valid:
            raise DataNotAvailableError("Snapshot Bars failed the strict quality gate.")
        adjustment_source: str | None = None
        if request.adjustment is not AdjustmentType.NONE:
            bars = self._adjust_bars(snapshot, bars, request.adjustment)
            sources = {
                item.source
                for item in snapshot.components
                if item.component_type is DatasetComponentType.ADJUSTMENT_FACTOR_FILE
            }
            adjustment_source = ",".join(sorted(sources))
        return BarsResult(
            bars=bars,
            source=self._source(snapshot),
            requested_at=requested_at,
            received_at=utc_now(),
            adjustment=request.adjustment,
            adjustment_source=adjustment_source,
        )

    async def get_latest_ticks(self, request: LatestTickRequest) -> TicksResult:
        raise UnsupportedDataCapabilityError(
            "SnapshotDataProvider does not support Tick data."
        )

    async def get_trading_calendar(
        self, request: TradingCalendarRequest
    ) -> TradingCalendarResult:
        snapshot = self._validated_snapshot()
        self._ensure_calendar_scope(snapshot, request)
        requested_at = utc_now()
        sessions = tuple(
            sorted(
                (
                    session
                    for session in self._read_calendar(snapshot)
                    if session.exchange == request.exchange
                    and request.start <= session.trading_date <= request.end
                ),
                key=lambda item: (
                    item.trading_date,
                    item.open_time,
                    item.session_name,
                    item.session_id.hex,
                ),
            )
        )
        return TradingCalendarResult(
            exchange=request.exchange,
            sessions=sessions,
            source=self._source(snapshot),
            requested_at=requested_at,
            received_at=utc_now(),
        )

    async def get_instrument(self, symbol: str, exchange: str) -> Instrument | None:
        snapshot = self._validated_snapshot()
        normalized_symbol = symbol.strip()
        normalized_exchange = normalize_exchange(exchange)
        allowed = {(item.symbol, item.exchange) for item in snapshot.scope.instruments}
        if (normalized_symbol, normalized_exchange) not in allowed:
            raise SnapshotScopeError("Instrument query is outside snapshot scope.")
        return next(
            (
                item
                for item in self._store.load_instruments(self._snapshot_id)
                if item.symbol == normalized_symbol
                and item.exchange == normalized_exchange
            ),
            None,
        )

    def _validated_snapshot(self) -> DatasetSnapshot:
        return self._store.require_valid(self._snapshot_id)

    @staticmethod
    def _source(snapshot: DatasetSnapshot) -> DataSourceInfo:
        return DataSourceInfo(
            provider_name="dataset_snapshot",
            source_type=DataSourceType.FILE,
            version=snapshot.snapshot_hash,
            description="Immutable QuantOS Dataset Snapshot.",
        )

    @staticmethod
    def _ensure_bar_scope(
        snapshot: DatasetSnapshot, request: HistoricalBarsRequest
    ) -> None:
        if request.exchange is None:
            raise SnapshotScopeError(
                "Snapshot Bar query requires an explicit exchange."
            )
        allowed = {(item.symbol, item.exchange) for item in snapshot.scope.instruments}
        if any((symbol, request.exchange) not in allowed for symbol in request.symbols):
            raise SnapshotScopeError(
                "Bar symbol or exchange is outside snapshot scope."
            )
        if request.timeframe is not snapshot.scope.timeframe:
            raise SnapshotScopeError("Bar timeframe is outside snapshot scope.")
        if request.adjustment is not snapshot.scope.adjustment:
            raise SnapshotScopeError("Bar adjustment is outside snapshot scope.")
        if request.start < snapshot.scope.start or request.end > snapshot.scope.end:
            raise SnapshotScopeError("Bar time range is outside snapshot scope.")

    @staticmethod
    def _ensure_calendar_scope(
        snapshot: DatasetSnapshot, request: TradingCalendarRequest
    ) -> None:
        exchanges = {item.exchange for item in snapshot.scope.instruments}
        last_date = (snapshot.scope.end - timedelta(microseconds=1)).date()
        if request.exchange not in exchanges:
            raise SnapshotScopeError("Calendar exchange is outside snapshot scope.")
        if request.start < snapshot.scope.start.date() or request.end > last_date:
            raise SnapshotScopeError("Calendar range is outside snapshot scope.")

    def _read_calendar(self, snapshot: DatasetSnapshot) -> tuple[TradingSession, ...]:
        sessions: list[TradingSession] = []
        for component in snapshot.components:
            if (
                component.component_type
                is not DatasetComponentType.TRADING_CALENDAR_FILE
            ):
                continue
            table = pq.ParquetFile(self._store.component_path(component)).read()
            sessions.extend(self._calendar_codec.table_to_sessions(table))
        return tuple(sessions)

    def _read_factors(self, snapshot: DatasetSnapshot) -> tuple[AdjustmentFactor, ...]:
        factors: list[AdjustmentFactor] = []
        for component in snapshot.components:
            if (
                component.component_type
                is not DatasetComponentType.ADJUSTMENT_FACTOR_FILE
            ):
                continue
            table = pq.ParquetFile(self._store.component_path(component)).read()
            factors.extend(self._factor_codec.table_to_factors(table))
        return tuple(factors)

    def _adjust_bars(
        self,
        snapshot: DatasetSnapshot,
        bars: tuple[Bar, ...],
        adjustment: AdjustmentType,
    ) -> tuple[Bar, ...]:
        sessions = self._read_calendar(snapshot)
        factors = self._read_factors(snapshot)
        instruments = {
            (item.symbol, item.exchange): item
            for item in self._store.load_instruments(self._snapshot_id)
        }
        adjusted: list[Bar] = []
        for bar in bars:
            matching_sessions = tuple(
                item
                for item in sessions
                if item.exchange == bar.exchange
                and item.open_time <= bar.timestamp < item.close_time
            )
            if len(matching_sessions) != 1:
                raise DataNotAvailableError(
                    "Snapshot has no unique Trading Session for a Bar."
                )
            instrument = instruments.get((bar.symbol, bar.exchange))
            if instrument is None:
                raise DataNotAvailableError("Snapshot Instrument is missing for a Bar.")
            trading_date = matching_sessions[0].trading_date
            eligible = tuple(
                item
                for item in factors
                if item.instrument_id == instrument.instrument_id
                and item.symbol == instrument.symbol
                and item.exchange == instrument.exchange
                and item.adjustment_type is adjustment
                and item.effective_date <= trading_date
            )
            if not eligible:
                raise DataNotAvailableError(
                    "Snapshot has no cumulative Factor effective for a Bar."
                )
            factor = max(
                eligible,
                key=lambda item: (item.effective_date, item.factor_id.hex),
            )
            adjusted.append(BarAdjustmentService._adjust_bar(bar, factor.factor))
        result = tuple(adjusted)
        if not self._bar_quality.validate_bars(result).is_valid:
            raise DataNotAvailableError(
                "Adjusted Snapshot Bars failed quality validation."
            )
        return result
