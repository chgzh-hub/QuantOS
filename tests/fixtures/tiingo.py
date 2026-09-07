"""Tiingo-shaped EOD fixtures with explicit ARCX sessions and no credentials."""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from quantos.core.enums import Timeframe
from quantos.data.adapters import (
    ProviderInstrumentMappingRegistry,
    TiingoEodAdapter,
    TiingoJsonTransport,
)
from quantos.data.calendar import TradingSession
from quantos.data.ingestion import IngestionRequest
from quantos.data.real_market.verification_scope import live_spy_mapping
from quantos.data.reference import LocalTradingCalendarStore

TIINGO_DATES = (date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4))


class StaticTiingoTransport(TiingoJsonTransport):
    def __init__(
        self,
        *,
        prices: object | None = None,
        metadata: object | None = None,
    ) -> None:
        self.prices = tiingo_prices() if prices is None else prices
        self.metadata = tiingo_metadata() if metadata is None else metadata
        self.calls: list[tuple[str, str]] = []

    async def get_json(self, url: str, *, token: str, timeout_seconds: float) -> object:
        del timeout_seconds
        self.calls.append((url, token))
        return self.prices if "/prices?" in url else self.metadata


def tiingo_metadata() -> dict[str, object]:
    return {
        "ticker": "SPY",
        "name": "SPDR S&P 500 ETF Trust",
        "exchangeCode": "NYSE ARCA",
        "startDate": "1993-01-29",
        "endDate": "2026-09-04",
    }


def tiingo_prices(
    *,
    dates: tuple[date, ...] = TIINGO_DATES,
    reverse: bool = False,
) -> list[dict[str, object]]:
    rows = []
    for index, trading_date in enumerate(dates):
        base = 470 + index
        rows.append(
            {
                "date": f"{trading_date.isoformat()}T00:00:00.000Z",
                "open": f"{base}.10",
                "high": f"{base + 1}.20",
                "low": f"{base - 1}.30",
                "close": f"{base}.40",
                "volume": 80_000_000 + index,
                "adjOpen": f"{base - 100}.10",
                "adjHigh": f"{base - 99}.20",
                "adjLow": f"{base - 101}.30",
                "adjClose": f"{base - 100}.40",
                "adjVolume": 90_000_000 + index,
                "divCash": "0.25" if index == 1 else "0",
                "splitFactor": "2" if index == 2 else "1",
                "unknownFutureField": "ignored",
            }
        )
    return list(reversed(rows)) if reverse else rows


def session(trading_date: date, *, close_hour: int = 16) -> TradingSession:
    zone = ZoneInfo("America/New_York")
    return TradingSession(
        exchange="ARCX",
        trading_date=trading_date,
        open_time=datetime.combine(trading_date, time(9, 30), tzinfo=zone),
        close_time=datetime.combine(trading_date, time(close_hour), tzinfo=zone),
    )


def request(
    *,
    start: datetime = datetime(2024, 1, 2, tzinfo=timezone.utc),
    end: datetime = datetime(2024, 1, 5, tzinfo=timezone.utc),
) -> IngestionRequest:
    return IngestionRequest(
        source="tiingo",
        exchange="ARCX",
        timeframe=Timeframe.ONE_DAY,
        start=start,
        end=end,
        requested_symbols=("SPY",),
    )


async def adapter_fixture(
    root: Path,
    *,
    prices: object | None = None,
    metadata: object | None = None,
) -> tuple[TiingoEodAdapter, StaticTiingoTransport]:
    calendar = LocalTradingCalendarStore(root)
    await calendar.write_sessions(
        tuple(session(item) for item in TIINGO_DATES),
        source="fixture:explicit-arcx-calendar",
    )
    transport = StaticTiingoTransport(prices=prices, metadata=metadata)
    return (
        TiingoEodAdapter(
            token="fixture-tiingo-token",
            mappings=ProviderInstrumentMappingRegistry((live_spy_mapping(),)),
            calendar_store=calendar,
            transport=transport,
        ),
        transport,
    )
