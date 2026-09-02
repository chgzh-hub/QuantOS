"""Strict batch orchestration for Reference master data."""

from uuid import UUID

from quantos.core.models import Instrument
from quantos.data.exceptions import DataValidationError
from quantos.data.quality import InstrumentQualityValidator
from quantos.data.reference.adapter import ReferenceDataAdapter
from quantos.data.reference.models import (
    CalendarWriteResult,
    InstrumentIngestionResult,
)
from quantos.data.reference.normalization import ReferenceNormalizer
from quantos.data.reference.quality import TradingCalendarQualityValidator
from quantos.data.reference.store import LocalTradingCalendarStore
from quantos.persistence.repositories import InstrumentRepository


class ReferenceIngestionService:
    """Normalize and quality-gate complete batches; partial mode is unsupported."""

    def __init__(
        self,
        *,
        adapter: ReferenceDataAdapter,
        instrument_repository: InstrumentRepository,
        calendar_store: LocalTradingCalendarStore,
        normalizer: ReferenceNormalizer | None = None,
    ) -> None:
        self._adapter = adapter
        self._instrument_repository = instrument_repository
        self._calendar_store = calendar_store
        self._normalizer = normalizer or ReferenceNormalizer()
        self._instrument_quality = InstrumentQualityValidator()
        self._calendar_quality = TradingCalendarQualityValidator()

    async def ingest_instruments(self) -> InstrumentIngestionResult:
        raw = await self._adapter.fetch_instruments()
        instruments = self._normalizer.normalize_instruments(raw)
        report = self._instrument_quality.validate_instruments(instruments)
        if not report.is_valid:
            raise DataValidationError(
                "Instrument batch failed the strict Reference quality gate."
            )
        await self._preflight_instrument_conflicts(instruments)
        written = await self._instrument_repository.add_many(instruments)
        return InstrumentIngestionResult(
            received_records=len(raw),
            records_written=len(written),
            quality_report=report,
        )

    async def ingest_trading_sessions(
        self, *, ingestion_id: UUID | None = None
    ) -> CalendarWriteResult:
        raw = await self._adapter.fetch_trading_sessions()
        sessions = self._normalizer.normalize_sessions(raw)
        report = self._calendar_quality.validate_sessions(sessions)
        if not report.is_valid:
            raise DataValidationError(
                "Trading Calendar batch failed the strict Reference quality gate."
            )
        return await self._calendar_store.write_sessions(
            sessions,
            source=self._adapter.source_name,
            ingestion_id=ingestion_id,
        )

    async def _preflight_instrument_conflicts(
        self, instruments: tuple[Instrument, ...]
    ) -> None:
        for instrument in instruments:
            by_id = await self._instrument_repository.get_by_id(
                instrument.instrument_id
            )
            by_identity = await self._instrument_repository.get_by_symbol_exchange(
                instrument.symbol, instrument.exchange
            )
            if by_id is not None or by_identity is not None:
                raise DataValidationError(
                    "Instrument batch conflicts with the authoritative registry."
                )
