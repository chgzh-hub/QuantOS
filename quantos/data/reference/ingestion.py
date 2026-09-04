"""Strict batch orchestration for Reference master data."""

from collections.abc import Sequence
from uuid import UUID

from quantos.core.models import AdjustmentFactor, CorporateAction, Instrument
from quantos.data.exceptions import DataValidationError
from quantos.data.quality import InstrumentQualityValidator
from quantos.data.reference.action_quality import (
    AdjustmentFactorQualityValidator,
    CorporateActionQualityValidator,
)
from quantos.data.reference.action_store import (
    LocalAdjustmentFactorStore,
    LocalCorporateActionStore,
)
from quantos.data.reference.adapter import ReferenceDataAdapter
from quantos.data.reference.instruments import InstrumentReferenceService
from quantos.data.reference.models import (
    CalendarWriteResult,
    InstrumentIngestionResult,
    ReferenceWriteResult,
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
        instrument_reference: InstrumentReferenceService | None = None,
        corporate_action_store: LocalCorporateActionStore | None = None,
        adjustment_factor_store: LocalAdjustmentFactorStore | None = None,
        normalizer: ReferenceNormalizer | None = None,
    ) -> None:
        self._adapter = adapter
        self._instrument_repository = instrument_repository
        self._calendar_store = calendar_store
        self._instrument_reference = instrument_reference
        self._corporate_action_store = corporate_action_store
        self._adjustment_factor_store = adjustment_factor_store
        self._normalizer = normalizer or ReferenceNormalizer()
        self._instrument_quality = InstrumentQualityValidator()
        self._calendar_quality = TradingCalendarQualityValidator()
        self._action_quality = CorporateActionQualityValidator()
        self._factor_quality = AdjustmentFactorQualityValidator()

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

    async def ingest_corporate_actions(
        self, *, ingestion_id: UUID | None = None
    ) -> ReferenceWriteResult:
        if self._instrument_reference is None or self._corporate_action_store is None:
            raise DataValidationError(
                "Corporate Action ingestion dependencies are not configured."
            )
        raw = await self._adapter.fetch_corporate_actions()
        actions = self._normalizer.normalize_corporate_actions(raw)
        report = self._action_quality.validate_actions(actions)
        if not report.is_valid:
            raise DataValidationError(
                "Corporate Action batch failed the strict Reference quality gate."
            )
        await self._validate_instrument_identities(actions)
        return await self._corporate_action_store.write_corporate_actions(
            actions,
            source=self._adapter.source_name,
            ingestion_id=ingestion_id,
        )

    async def ingest_adjustment_factors(
        self, *, ingestion_id: UUID | None = None
    ) -> ReferenceWriteResult:
        if self._instrument_reference is None or self._adjustment_factor_store is None:
            raise DataValidationError(
                "Adjustment Factor ingestion dependencies are not configured."
            )
        raw = await self._adapter.fetch_adjustment_factors()
        factors = self._normalizer.normalize_adjustment_factors(raw)
        report = self._factor_quality.validate_factors(factors)
        if not report.is_valid:
            raise DataValidationError(
                "Adjustment Factor batch failed the strict Reference quality gate."
            )
        await self._validate_instrument_identities(factors)
        return await self._adjustment_factor_store.write_adjustment_factors(
            factors,
            source=self._adapter.source_name,
            ingestion_id=ingestion_id,
        )

    async def _validate_instrument_identities(
        self,
        facts: Sequence[CorporateAction | AdjustmentFactor],
    ) -> None:
        if self._instrument_reference is None:
            raise DataValidationError(
                "Authoritative Instrument Reference is not configured."
            )
        for fact in facts:
            instrument = await self._instrument_reference.get_instrument(
                fact.symbol, fact.exchange
            )
            if instrument is None or instrument.instrument_id != fact.instrument_id:
                raise DataValidationError(
                    "Reference fact does not match the authoritative Instrument."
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
