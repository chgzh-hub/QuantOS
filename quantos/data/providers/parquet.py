"""Unified local DataHub provider backed by explicit injected stores."""

from quantos.core.enums import AdjustmentType, DataSourceType
from quantos.core.models import Instrument
from quantos.core.time import utc_now
from quantos.data.adjustment import BarAdjustmentService
from quantos.data.calendar import TradingCalendarRequest, TradingCalendarResult
from quantos.data.contracts import (
    BarsResult,
    DataProviderCapabilities,
    DataSourceInfo,
    HistoricalBarsRequest,
    LatestTickRequest,
    TicksResult,
)
from quantos.data.exceptions import UnsupportedDataCapabilityError
from quantos.data.provider import DataProvider
from quantos.data.reference import InstrumentReferenceService
from quantos.data.reference.action_store import LocalAdjustmentFactorStore
from quantos.data.reference.store import LocalTradingCalendarStore
from quantos.data.storage.store import LocalBarStore


class ParquetDataProvider(DataProvider):
    """Expose stored Bars without leaking paths, DuckDB, or SQL to callers."""

    _SOURCE = DataSourceInfo(
        provider_name="parquet",
        source_type=DataSourceType.FILE,
        version="1.1.0",
        description="Local QuantOS Bar, Calendar, and Instrument reference access.",
    )

    def __init__(
        self,
        bar_store: LocalBarStore,
        calendar_store: LocalTradingCalendarStore,
        instrument_reference: InstrumentReferenceService,
        factor_store: LocalAdjustmentFactorStore | None = None,
    ) -> None:
        self._bar_store = bar_store
        self._calendar_store = calendar_store
        self._instrument_reference = instrument_reference
        self._factor_store = factor_store
        self._adjustment_service = (
            None
            if factor_store is None
            else BarAdjustmentService(
                calendar_store=calendar_store,
                factor_store=factor_store,
                instrument_reference=instrument_reference,
            )
        )
        adjustments = (
            (AdjustmentType.NONE,)
            if factor_store is None
            else (
                AdjustmentType.NONE,
                AdjustmentType.FORWARD,
                AdjustmentType.BACKWARD,
            )
        )
        self._capabilities = DataProviderCapabilities(
            supports_bars=True,
            supports_ticks=False,
            supports_calendar=True,
            supports_instruments=True,
            supported_adjustments=adjustments,
        )

    @property
    def provider_name(self) -> str:
        return self._SOURCE.provider_name

    @property
    def capabilities(self) -> DataProviderCapabilities:
        return self._capabilities

    async def get_bars(self, request: HistoricalBarsRequest) -> BarsResult:
        if request.adjustment not in self._capabilities.supported_adjustments:
            raise UnsupportedDataCapabilityError(
                "ParquetDataProvider has no injected Adjustment Factor Store."
            )
        requested_at = utc_now()
        bars = await self._bar_store.read_bars(request)
        adjustment_source: str | None = None
        if request.adjustment is not AdjustmentType.NONE:
            if self._adjustment_service is None:
                raise UnsupportedDataCapabilityError(
                    "Adjusted Bar access is not configured."
                )
            bars, adjustment_source = await self._adjustment_service.adjust_bars(
                bars, request.adjustment
            )
        return BarsResult(
            bars=bars,
            source=self._SOURCE,
            requested_at=requested_at,
            received_at=utc_now(),
            adjustment=request.adjustment,
            adjustment_source=adjustment_source,
        )

    async def get_latest_ticks(self, request: LatestTickRequest) -> TicksResult:
        raise UnsupportedDataCapabilityError(
            "ParquetDataProvider does not support Tick storage."
        )

    async def get_trading_calendar(
        self, request: TradingCalendarRequest
    ) -> TradingCalendarResult:
        requested_at = utc_now()
        sessions = await self._calendar_store.get_calendar(
            request.exchange, request.start, request.end
        )
        return TradingCalendarResult(
            exchange=request.exchange,
            sessions=sessions,
            source=self._SOURCE,
            requested_at=requested_at,
            received_at=utc_now(),
        )

    async def get_instrument(self, symbol: str, exchange: str) -> Instrument | None:
        return await self._instrument_reference.get_instrument(symbol, exchange)
