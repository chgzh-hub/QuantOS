"""Formal Tiingo EOD import orchestration across existing atomic component stores."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from pydantic import Field

from quantos.core.enums import CorporateActionType
from quantos.core.models import CorporateAction
from quantos.core.models.base import DomainModel
from quantos.core.types import UtcDateTime
from quantos.data.adapters import (
    DataSourceAdapter,
    ProviderInstrumentMappingRegistry,
    TiingoEodAdapter,
    TiingoEodDataset,
)
from quantos.data.contracts import DataSourceInfo
from quantos.data.exceptions import DataError
from quantos.data.ingestion import IngestionRequest, RawBarRecord
from quantos.data.real_market.models import (
    RealDataSource,
    RealMarketDatasetRequest,
    RealMarketImportReport,
)
from quantos.data.real_market.qualification import RealMarketResearchRange
from quantos.data.real_market.service import RealMarketDataImportService
from quantos.data.reference import (
    CorporateActionQualityValidator,
    InstrumentReferenceService,
    LocalCorporateActionStore,
    LocalTradingCalendarStore,
    ReferenceNormalizer,
)
from quantos.data.storage import LocalBarStore


class TiingoResearchImportError(DataError):
    """Safe terminal failure for a combined Tiingo research-data import."""


class TiingoMultiYearImportReport(DomainModel):
    source: RealDataSource
    request_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    range_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    ingestion_id: UUID
    provider_received_count: int = Field(ge=0)
    bars_received: int = Field(ge=0)
    bars_written: int = Field(ge=0)
    bars_skipped: int = Field(ge=0)
    dividends_detected: int = Field(ge=0)
    splits_detected: int = Field(ge=0)
    actions_written: int = Field(ge=0)
    actions_skipped: int = Field(ge=0)
    bar_content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    action_content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    completed_at: UtcDateTime
    bar_import: RealMarketImportReport


class _PreparedTiingoBarAdapter(DataSourceAdapter):
    def __init__(self, original: TiingoEodAdapter, bars: tuple[RawBarRecord, ...]):
        self._original = original
        self._bars = bars

    @property
    def adapter_name(self) -> str:
        return self._original.adapter_name

    @property
    def source_info(self) -> DataSourceInfo:
        return self._original.source_info

    async def fetch_bars(self, request: IngestionRequest) -> tuple[RawBarRecord, ...]:
        del request
        return self._bars


class TiingoMultiYearImportService:
    """Validate both components before committing a qualified import."""

    def __init__(
        self,
        *,
        adapter: TiingoEodAdapter,
        mappings: ProviderInstrumentMappingRegistry,
        instrument_reference: InstrumentReferenceService,
        calendar_store: LocalTradingCalendarStore,
        bar_store: LocalBarStore,
        action_store: LocalCorporateActionStore,
    ) -> None:
        self._adapter = adapter
        self._mappings = mappings
        self._instruments = instrument_reference
        self._calendar = calendar_store
        self._bars = bar_store
        self._actions = action_store
        self._reference_normalizer = ReferenceNormalizer()
        self._action_quality = CorporateActionQualityValidator()

    async def import_dataset(
        self,
        *,
        request: RealMarketDatasetRequest,
        research_range: RealMarketResearchRange,
        prepared_dataset: TiingoEodDataset | None = None,
    ) -> TiingoMultiYearImportReport:
        if request.source is not RealDataSource.TIINGO:
            raise TiingoResearchImportError("Tiingo import requires Tiingo source.")
        ingestion_request = IngestionRequest(
            source=request.source.value,
            exchange=request.instruments[0].exchange,
            timeframe=request.timeframe,
            start=request.start,
            end=request.end,
            requested_symbols=tuple(item.symbol for item in request.instruments),
        )
        dataset = prepared_dataset or await self._adapter.fetch_dataset(
            ingestion_request
        )
        actions = self._reference_normalizer.normalize_corporate_actions(
            dataset.actions
        )
        action_quality = self._action_quality.validate_actions(actions)
        if not action_quality.is_valid:
            raise TiingoResearchImportError(
                "Tiingo Corporate Actions failed strict quality validation."
            )
        await self._validate_action_instruments(actions)
        await self._preflight_action_conflicts(actions)

        bar_import = await RealMarketDataImportService(
            adapter=_PreparedTiingoBarAdapter(self._adapter, dataset.bars),
            mappings=self._mappings,
            instrument_reference=self._instruments,
            calendar_store=self._calendar,
            bar_store=self._bars,
        ).import_dataset(request)
        actions_written = 0
        actions_skipped = 0
        if actions:
            action_result = await self._actions.write_corporate_actions(
                actions,
                source=dataset.actions[0].raw_source,
                ingestion_id=bar_import.ingestion_id,
            )
            actions_written = action_result.records_written
            actions_skipped = action_result.records_skipped
        dividends = sum(
            item.action_type is CorporateActionType.CASH_DIVIDEND for item in actions
        )
        splits = sum(
            item.action_type
            in {CorporateActionType.SPLIT, CorporateActionType.REVERSE_SPLIT}
            for item in actions
        )
        return TiingoMultiYearImportReport(
            source=RealDataSource.TIINGO,
            request_hash=request.request_hash,
            range_hash=research_range.range_hash,
            ingestion_id=bar_import.ingestion_id,
            provider_received_count=dataset.provider_received_count,
            bars_received=len(dataset.bars),
            bars_written=bar_import.written_count,
            bars_skipped=bar_import.skipped_count,
            dividends_detected=dividends,
            splits_detected=splits,
            actions_written=actions_written,
            actions_skipped=actions_skipped,
            bar_content_hash=bar_import.content_hash,
            action_content_hash=dataset.action_content_hash,
            completed_at=bar_import.completed_at,
            bar_import=bar_import,
        )

    async def _validate_action_instruments(
        self, actions: Sequence[CorporateAction]
    ) -> None:
        for action in actions:
            instrument = await self._instruments.get_instrument(
                action.symbol, action.exchange
            )
            if instrument is None or instrument.instrument_id != action.instrument_id:
                raise TiingoResearchImportError(
                    "Tiingo action does not match Instrument Master."
                )

    async def _preflight_action_conflicts(
        self, actions: Sequence[CorporateAction]
    ) -> None:
        for action in actions:
            existing = await self._actions.list_corporate_actions(
                instrument_id=action.instrument_id,
                start=action.ex_date,
                end=action.ex_date,
                action_type=action.action_type,
            )
            if existing and action not in existing:
                raise TiingoResearchImportError(
                    "Stored Corporate Action conflicts with Tiingo history."
                )
