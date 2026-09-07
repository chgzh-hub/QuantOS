"""Fail-closed orchestration for small real-market research imports."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import structlog

from quantos.core.models import Bar, Instrument
from quantos.core.time import utc_now
from quantos.data.adapters import DataSourceAdapter
from quantos.data.adapters.alpha_vantage import (
    ProviderInstrumentMappingRegistry,
)
from quantos.data.contracts import DataSourceInfo
from quantos.data.exceptions import DataError
from quantos.data.ingestion import (
    IngestionPolicy,
    IngestionRequest,
    IngestionService,
    IngestionStatus,
    RawBarRecord,
)
from quantos.data.normalization import BarNormalizer
from quantos.data.quality import BarQualityValidator
from quantos.data.real_market.models import (
    DatasetCoverageReport,
    InstrumentCoverage,
    ProviderInstrumentMapping,
    RealMarketDatasetRequest,
    RealMarketImportReport,
    RealMarketSourceLineage,
)
from quantos.data.reference import (
    InstrumentReferenceService,
    LocalTradingCalendarStore,
    validate_bars_against_reference,
)
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.data.storage import LocalBarStore

logger = structlog.get_logger(__name__)


class RealMarketImportError(DataError):
    """Safe terminal import failure without provider payload details."""


class RealMarketEmptyResponseError(RealMarketImportError):
    """Raised when a declared request has no provider Bars."""


class _PreparedExternalBatch(DataSourceAdapter):
    """Replay an already-fetched batch through the existing ingestion service."""

    def __init__(self, original: DataSourceAdapter, records: tuple[RawBarRecord, ...]):
        self._original = original
        self._records = records

    @property
    def adapter_name(self) -> str:
        return self._original.adapter_name

    @property
    def source_info(self) -> DataSourceInfo:
        return self._original.source_info

    async def fetch_bars(self, request: IngestionRequest) -> tuple[RawBarRecord, ...]:
        del request
        return self._records


class RealMarketDataImportService:
    """Preflight, fetch, normalize, quality-check, and atomically ingest Bars."""

    def __init__(
        self,
        *,
        adapter: DataSourceAdapter,
        mappings: ProviderInstrumentMappingRegistry,
        instrument_reference: InstrumentReferenceService,
        calendar_store: LocalTradingCalendarStore,
        bar_store: LocalBarStore,
        normalizer: BarNormalizer | None = None,
        quality: BarQualityValidator | None = None,
    ) -> None:
        self._adapter = adapter
        self._mappings = mappings
        self._instruments = instrument_reference
        self._calendar = calendar_store
        self._bar_store = bar_store
        self._normalizer = normalizer or BarNormalizer()
        self._quality = quality or BarQualityValidator()

    async def import_dataset(
        self, request: RealMarketDatasetRequest
    ) -> RealMarketImportReport:
        """Import one predeclared request or fail without partial formal data."""
        mappings = tuple(
            self._mappings.resolve(item.symbol, item.exchange)
            for item in request.instruments
        )
        await self._validate_instrument_master(mappings)
        ingestion_id = uuid4()
        ingestion_request = IngestionRequest(
            ingestion_id=ingestion_id,
            source=request.source.value,
            exchange=request.instruments[0].exchange,
            timeframe=request.timeframe,
            start=request.start,
            end=request.end,
            policy=IngestionPolicy.STRICT,
            requested_symbols=tuple(item.symbol for item in request.instruments),
        )
        fetched_at = utc_now()
        try:
            raw = await self._adapter.fetch_bars(ingestion_request)
        except Exception as error:
            self._log_failure(request, ingestion_id, error)
            raise RealMarketImportError(
                "External market data fetch failed safely before ingestion."
            ) from None
        if not raw:
            empty_failure = RealMarketEmptyResponseError(
                "External Provider returned no Bars for the declared request."
            )
            self._log_failure(request, ingestion_id, empty_failure)
            raise empty_failure

        normalized = self._normalizer.normalize(raw)
        if normalized.rejected or not normalized.normalized:
            normalization_failure = RealMarketImportError(
                "External Bars failed strict normalization before ingestion."
            )
            self._log_failure(request, ingestion_id, normalization_failure)
            raise normalization_failure
        bars = normalized.normalized
        quality = self._quality.validate_bars(bars)
        if not quality.is_valid:
            quality_failure = RealMarketImportError(
                "External Bars failed the existing Bar quality gate."
            )
            self._log_failure(request, ingestion_id, quality_failure)
            raise quality_failure
        coverage = await self._validate_reference_and_coverage(request, bars)
        content_hash = self._content_hash(bars)
        ingestion = await IngestionService(
            adapter=_PreparedExternalBatch(self._adapter, raw),
            store=self._bar_store,
            normalizer=self._normalizer,
            quality_validator=self._quality,
        ).ingest(ingestion_request)
        if ingestion.status is not IngestionStatus.SUCCEEDED:
            commit_failure = RealMarketImportError(
                "External Bars could not be committed atomically."
            )
            self._log_failure(request, ingestion_id, commit_failure)
            raise commit_failure
        lineage = RealMarketSourceLineage(
            source=request.source,
            request_hash=request.request_hash,
            ingestion_id=ingestion_id,
            fetched_at=fetched_at,
            raw_source_identity="alpha_vantage:TIME_SERIES_DAILY:raw",
            source_content_hash=content_hash,
        )
        report = RealMarketImportReport(
            request_hash=request.request_hash,
            source=request.source,
            ingestion_id=ingestion_id,
            instruments=request.instruments,
            start=request.start,
            end=request.end,
            received_count=len(raw),
            normalized_count=len(bars),
            written_count=ingestion.written_records,
            skipped_count=ingestion.skipped_records,
            content_hash=content_hash,
            lineage=lineage,
            coverage=coverage,
            completed_at=ingestion.finished_at,
        )
        logger.info(
            "real_market_research_import_completed",
            source=request.source.value,
            request_hash=request.request_hash,
            ingestion_id=str(ingestion_id),
            instruments=tuple(
                f"{item.symbol}@{item.exchange}" for item in request.instruments
            ),
            start=request.start.isoformat(),
            end=request.end.isoformat(),
            instrument_count=len(request.instruments),
            received_count=len(raw),
            written_count=ingestion.written_records,
            skipped_count=ingestion.skipped_records,
        )
        return report

    async def _validate_instrument_master(
        self, mappings: Sequence[ProviderInstrumentMapping]
    ) -> None:
        for candidate in mappings:
            stored = await self._instruments.get_instrument(
                candidate.instrument.symbol, candidate.instrument.exchange
            )
            if stored is None or not self._instrument_matches(stored, candidate):
                raise RealMarketImportError(
                    "Declared Instrument mapping does not match Instrument Master."
                )

    @staticmethod
    def _instrument_matches(
        stored: Instrument, mapping: ProviderInstrumentMapping
    ) -> bool:
        return (
            stored.instrument_id == mapping.instrument_id
            and stored.symbol == mapping.instrument.symbol
            and stored.exchange == mapping.instrument.exchange
            and stored.currency == mapping.currency
            and stored.asset_type is mapping.asset_type
            and stored.lot_size == mapping.lot_size
            and stored.tick_size == mapping.tick_size
            and stored.listing_date == mapping.listing_date
            and stored.delisting_date == mapping.delisting_date
        )

    async def _validate_reference_and_coverage(
        self,
        request: RealMarketDatasetRequest,
        bars: tuple[Bar, ...],
    ) -> DatasetCoverageReport:
        start_date = request.start.date() - timedelta(days=1)
        end_date = request.end.date() + timedelta(days=1)
        sessions = tuple(
            item
            for item in await self._calendar.get_calendar(
                request.instruments[0].exchange, start_date, end_date
            )
            if item.session_name == "regular"
            and request.start <= item.close_time < request.end
        )
        if not sessions:
            raise RealMarketImportError(
                "No explicit regular Trading Sessions cover this request."
            )
        session_by_close = {item.close_time: item for item in sessions}
        if len(session_by_close) != len(sessions):
            raise RealMarketImportError(
                "Trading Calendar session closes are ambiguous."
            )
        trading_dates: dict[int, date] = {}
        for index, bar in enumerate(bars):
            session = session_by_close.get(bar.timestamp)
            if session is None:
                raise RealMarketImportError(
                    "A daily Bar timestamp does not match regular session close."
                )
            trading_dates[index] = session.trading_date
        reference = await validate_bars_against_reference(
            bars, self._instruments, trading_dates=trading_dates
        )
        if not reference.is_valid:
            raise RealMarketImportError(
                "External Bars failed Instrument Master validation."
            )
        facts: list[InstrumentCoverage] = []
        for key in request.instruments:
            selected = tuple(
                item
                for item in bars
                if item.symbol == key.symbol and item.exchange == key.exchange
            )
            if not selected:
                raise RealMarketEmptyResponseError(
                    "A declared Instrument has no Bars in the Provider response."
                )
            observed_dates = {
                session_by_close[item.timestamp].trading_date for item in selected
            }
            expected_dates = {item.trading_date for item in sessions}
            facts.append(
                InstrumentCoverage(
                    instrument=key,
                    first_bar=min(item.timestamp for item in selected),
                    last_bar=max(item.timestamp for item in selected),
                    bar_count=len(selected),
                    trading_session_count=len(expected_dates),
                    missing_session_count=len(expected_dates - observed_dates),
                    duplicate_count=0,
                    invalid_count=0,
                    coverage_ratio=Decimal(len(selected))
                    / Decimal(len(expected_dates)),
                )
            )
        return DatasetCoverageReport(
            request_hash=request.request_hash,
            instruments=tuple(facts),
        )

    @staticmethod
    def _content_hash(bars: Sequence[Bar]) -> str:
        payload = [
            {
                "close": str(item.close),
                "exchange": item.exchange,
                "high": str(item.high),
                "low": str(item.low),
                "open": str(item.open),
                "symbol": item.symbol,
                "timeframe": item.timeframe.value,
                "timestamp": item.timestamp.isoformat(),
                "volume": str(item.volume),
            }
            for item in sorted(
                bars,
                key=lambda bar: (
                    bar.exchange,
                    bar.symbol,
                    bar.timestamp,
                ),
            )
        ]
        return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()

    @staticmethod
    def _log_failure(
        request: RealMarketDatasetRequest, ingestion_id: UUID, error: Exception
    ) -> None:
        logger.error(
            "real_market_research_import_failed",
            source=request.source.value,
            request_hash=request.request_hash,
            ingestion_id=str(ingestion_id),
            instruments=tuple(
                f"{item.symbol}@{item.exchange}" for item in request.instruments
            ),
            start=request.start.isoformat(),
            end=request.end.isoformat(),
            error_type=type(error).__name__,
        )
