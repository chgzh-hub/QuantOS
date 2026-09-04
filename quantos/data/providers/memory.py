"""Deterministic in-memory DataProvider for tests and local development."""

from collections.abc import Iterable

from quantos.core.enums import AdjustmentType, DataSourceType
from quantos.core.models import Bar, Instrument, Tick
from quantos.core.time import utc_now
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
from quantos.data.exceptions import UnsupportedDataCapabilityError
from quantos.data.provider import DataProvider


class MemoryDataProvider(DataProvider):
    """Serve only explicitly supplied immutable objects; never infer data."""

    _CAPABILITIES = DataProviderCapabilities(
        supports_bars=True,
        supports_ticks=True,
        supports_calendar=True,
        supports_instruments=True,
        supported_adjustments=(AdjustmentType.NONE,),
    )
    _SOURCE = DataSourceInfo(
        provider_name="memory",
        source_type=DataSourceType.MEMORY,
        version="1.0.0",
        description="Deterministic in-memory development provider.",
    )

    def __init__(
        self,
        *,
        instruments: Iterable[Instrument] = (),
        bars: Iterable[Bar] = (),
        ticks: Iterable[Tick] = (),
        trading_sessions: Iterable[TradingSession] = (),
    ) -> None:
        self._instruments = tuple(instruments)
        self._bars = tuple(bars)
        self._ticks = tuple(ticks)
        self._trading_sessions = tuple(trading_sessions)

    @property
    def provider_name(self) -> str:
        return self._SOURCE.provider_name

    @property
    def capabilities(self) -> DataProviderCapabilities:
        return self._CAPABILITIES

    async def get_bars(self, request: HistoricalBarsRequest) -> BarsResult:
        if request.adjustment is not AdjustmentType.NONE:
            raise UnsupportedDataCapabilityError(
                "MemoryDataProvider does not implement price adjustment."
            )
        requested_at = utc_now()
        requested_symbols = set(request.symbols)
        selected = [
            bar
            for bar in self._bars
            if bar.symbol in requested_symbols
            and request.start <= bar.timestamp < request.end
            and bar.timeframe is request.timeframe
            and (
                request.exchange is None
                or bar.exchange.strip().upper() == request.exchange
            )
        ]
        selected.sort(key=lambda bar: (bar.symbol, bar.timestamp, bar.exchange))
        if request.limit is not None:
            selected = selected[: request.limit]
        return BarsResult(
            bars=tuple(selected),
            source=self._SOURCE,
            requested_at=requested_at,
            received_at=utc_now(),
            adjustment=AdjustmentType.NONE,
        )

    async def get_latest_ticks(self, request: LatestTickRequest) -> TicksResult:
        requested_at = utc_now()
        requested_symbols = set(request.symbols)
        latest_by_symbol: dict[str, Tick] = {}
        for tick in self._ticks:
            if tick.symbol not in requested_symbols or tick.timestamp > requested_at:
                continue
            if (
                request.exchange is not None
                and tick.exchange.strip().upper() != request.exchange
            ):
                continue
            current = latest_by_symbol.get(tick.symbol)
            if current is None or (tick.timestamp, tick.exchange) > (
                current.timestamp,
                current.exchange,
            ):
                latest_by_symbol[tick.symbol] = tick
        return TicksResult(
            ticks=tuple(
                latest_by_symbol[symbol] for symbol in sorted(latest_by_symbol)
            ),
            source=self._SOURCE,
            requested_at=requested_at,
            received_at=utc_now(),
        )

    async def get_trading_calendar(
        self, request: TradingCalendarRequest
    ) -> TradingCalendarResult:
        requested_at = utc_now()
        sessions = tuple(
            sorted(
                (
                    session
                    for session in self._trading_sessions
                    if session.exchange == request.exchange
                    and request.start <= session.trading_date <= request.end
                ),
                key=lambda session: (session.trading_date, session.open_time),
            )
        )
        return TradingCalendarResult(
            exchange=request.exchange,
            sessions=sessions,
            source=self._SOURCE,
            requested_at=requested_at,
            received_at=utc_now(),
        )

    async def get_instrument(self, symbol: str, exchange: str) -> Instrument | None:
        normalized_symbol = symbol.strip()
        normalized_exchange = normalize_exchange(exchange)
        if not normalized_symbol:
            return None
        return next(
            (
                instrument
                for instrument in self._instruments
                if instrument.symbol == normalized_symbol
                and instrument.exchange.strip().upper() == normalized_exchange
            ),
            None,
        )
