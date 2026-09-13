"""Formal Tiingo EOD import orchestration across existing atomic component stores."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from pydantic import Field

from quantos.core.enums import CorporateActionType
from quantos.core.models import CorporateAction
from quantos.core.models.base import DomainModel
from quantos.core.time import utc_now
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
from quantos.data.revision import (
    CanonicalActionVersionReference,
    CorporateActionLogicalIdentity,
    HistoricalDataRevisionConflict,
    HistoricalRevisionRegistry,
    ProviderObservation,
    action_economic_fields,
    create_initial_registry,
    logical_identity_for_action,
    observation_from_action,
    register_revision,
    resolve_registered_revision,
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
    revision_bindings: tuple[CanonicalActionVersionReference, ...] = ()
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
        revision_registry: HistoricalRevisionRegistry | None = None,
    ) -> None:
        self._adapter = adapter
        self._mappings = mappings
        self._instruments = instrument_reference
        self._calendar = calendar_store
        self._bars = bar_store
        self._actions = action_store
        self._reference_normalizer = ReferenceNormalizer()
        self._action_quality = CorporateActionQualityValidator()
        self._revision_registry = revision_registry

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
        (
            actions_to_write,
            reviewed_skips,
            revision_bindings,
        ) = await self._preflight_action_conflicts(actions)

        bar_import = await RealMarketDataImportService(
            adapter=_PreparedTiingoBarAdapter(self._adapter, dataset.bars),
            mappings=self._mappings,
            instrument_reference=self._instruments,
            calendar_store=self._calendar,
            bar_store=self._bars,
        ).import_dataset(request)
        actions_written = 0
        actions_skipped = reviewed_skips
        if actions_to_write:
            action_result = await self._actions.write_corporate_actions(
                actions_to_write,
                source=dataset.actions[0].raw_source,
                ingestion_id=bar_import.ingestion_id,
            )
            actions_written = action_result.records_written
            actions_skipped += action_result.records_skipped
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
            revision_bindings=revision_bindings,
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
    ) -> tuple[
        tuple[CorporateAction, ...],
        int,
        tuple[CanonicalActionVersionReference, ...],
    ]:
        actions_to_write: list[CorporateAction] = []
        reviewed_skips = 0
        revision_bindings: list[CanonicalActionVersionReference] = []
        for action in actions:
            existing = await self._actions.list_corporate_actions(
                instrument_id=action.instrument_id,
                start=action.ex_date,
                end=action.ex_date,
                action_type=action.action_type,
            )
            if not existing or action in existing:
                actions_to_write.append(action)
                continue
            if len(existing) != 1:
                raise TiingoResearchImportError(
                    "Corporate Action logical identity is ambiguous; explicit "
                    "distribution distinguishing fields are required."
                )
            stored = existing[0]
            governed_identity = self._governed_identity(action)
            identity = governed_identity or logical_identity_for_action(
                stored,
                distribution_kind=self._distribution_kind(stored),
                distribution_sequence=1,
            )
            old_observation = observation_from_action(
                stored,
                logical_identity=identity,
                provider=stored.source.split(":", maxsplit=1)[0],
                provider_dataset="frozen-reference-parquet",
                retrieved_at=stored.created_at,
                adapter_version="legacy-immutable-v1",
            )
            new_observation = self._registered_observation(action, identity)
            if new_observation is None:
                new_observation = observation_from_action(
                    action,
                    logical_identity=identity,
                    provider="tiingo",
                    provider_dataset="eod",
                    retrieved_at=utc_now(),
                    adapter_version="1",
                )
            registry = (
                self._revision_registry
                if governed_identity is not None
                else create_initial_registry(
                    old_observation,
                    provenance=(
                        f"immutable-action-id:{stored.action_id}",
                        "frozen-reference-parquet",
                    ),
                )
            )
            if registry is None:
                raise TiingoResearchImportError(
                    "Historical Revision Registry selection failed."
                )
            staged, conflict = register_revision(
                registry, new_observation, detected_at=utc_now()
            )
            if conflict is None:
                resolution = resolve_registered_revision(
                    staged, new_observation=new_observation
                )
            else:
                try:
                    resolution = resolve_registered_revision(
                        staged, new_observation=new_observation
                    )
                except HistoricalDataRevisionConflict as error:
                    raise HistoricalDataRevisionConflict(
                        error.conflict, staged
                    ) from None
            revision_bindings.append(
                CanonicalActionVersionReference(
                    logical_action_id=resolution.logical_action_id,
                    canonical_version=resolution.canonical_version,
                    canonical_hash=resolution.canonical_hash,
                )
            )
            reviewed_skips += 1
        return (
            tuple(actions_to_write),
            reviewed_skips,
            tuple(
                sorted(
                    {
                        item.logical_action_id: item
                        for item in revision_bindings
                    }.values(),
                    key=lambda item: item.logical_action_id,
                )
            ),
        )

    def _governed_identity(
        self, action: CorporateAction
    ) -> CorporateActionLogicalIdentity | None:
        if self._revision_registry is None:
            return None
        identities = {
            item.logical_identity.logical_action_id: item.logical_identity
            for item in self._revision_registry.observations
            if item.logical_identity.instrument_id == action.instrument_id
            and item.logical_identity.symbol == action.symbol
            and item.logical_identity.exchange == action.exchange
            and item.logical_identity.action_type is action.action_type
            and item.logical_identity.anchor_ex_date == action.ex_date
        }
        if len(identities) > 1:
            raise TiingoResearchImportError(
                "Corporate Action matches multiple governed logical identities."
            )
        return next(iter(identities.values()), None)

    def _registered_observation(
        self,
        action: CorporateAction,
        identity: CorporateActionLogicalIdentity,
    ) -> ProviderObservation | None:
        if self._revision_registry is None:
            return None
        matches = tuple(
            item
            for item in self._revision_registry.observations
            if item.logical_identity.logical_action_id == identity.logical_action_id
            and item.provider == "tiingo"
            and item.adapter_version == "1"
            and item.observed_fields == action_economic_fields(action)
        )
        if len(matches) > 1:
            raise TiingoResearchImportError(
                "Corporate Action matches multiple registered Provider observations."
            )
        return matches[0] if matches else None

    @staticmethod
    def _distribution_kind(action: CorporateAction) -> str:
        if action.action_type is CorporateActionType.CASH_DIVIDEND:
            currency = action.currency or "unknown"
            record_date = action.record_date or "unknown"
            payment_date = action.payment_date or "unknown"
            return f"cash:{currency}:record={record_date}:payment={payment_date}"
        return (
            f"share:{action.action_type.value}:"
            f"record={action.record_date or 'unknown'}:"
            f"payment={action.payment_date or 'unknown'}"
        )
