"""Async provider-neutral market-data access interface."""

from abc import ABC, abstractmethod

from quantos.core.models import Instrument
from quantos.data.calendar import TradingCalendarRequest, TradingCalendarResult
from quantos.data.contracts import (
    BarsResult,
    DataProviderCapabilities,
    HistoricalBarsRequest,
    LatestTickRequest,
    TicksResult,
)


class DataProvider(ABC):
    """Contract that adapters implement without exposing vendor SDK objects."""

    @property
    @abstractmethod
    def provider_name(self) -> str: ...

    @property
    @abstractmethod
    def capabilities(self) -> DataProviderCapabilities: ...

    @abstractmethod
    async def get_bars(self, request: HistoricalBarsRequest) -> BarsResult: ...

    @abstractmethod
    async def get_latest_ticks(self, request: LatestTickRequest) -> TicksResult: ...

    @abstractmethod
    async def get_trading_calendar(
        self, request: TradingCalendarRequest
    ) -> TradingCalendarResult: ...

    @abstractmethod
    async def get_instrument(self, symbol: str, exchange: str) -> Instrument | None: ...
