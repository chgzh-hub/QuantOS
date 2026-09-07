"""Explicit SPY/ARCX Alpha Vantage-shaped fixture with authoritative sessions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

from quantos.core.enums import AssetType
from quantos.core.models import Instrument
from quantos.data.adapters import (
    AlphaVantageDailyAdapter,
    ProviderInstrumentMappingRegistry,
)
from quantos.data.adapters.alpha_vantage import JsonHttpTransport
from quantos.data.calendar import TradingSession
from quantos.data.real_market import (
    ProviderInstrumentMapping,
    RealMarketDatasetRequest,
)
from quantos.data.reference import InstrumentReferenceService, LocalTradingCalendarStore
from quantos.data.snapshot import InstrumentKey
from quantos.data.storage import LocalBarStore
from tests.unit.data.reference_helpers import MemoryInstrumentRepository

SPY_INSTRUMENT_ID = UUID("00000000-0000-0000-0000-000000001601")
SPY_KEY = InstrumentKey(symbol="SPY", exchange="ARCX")
SESSION_DATES = (
    date(2024, 1, 2),
    date(2024, 1, 3),
    date(2024, 1, 4),
    date(2024, 1, 5),
    date(2024, 1, 8),
    date(2024, 1, 9),
    date(2024, 1, 10),
    date(2024, 1, 11),
    date(2024, 1, 12),
    date(2024, 1, 16),
)
PRICES = (
    "470.00",
    "472.00",
    "474.00",
    "476.00",
    "478.00",
    "477.00",
    "480.00",
    "482.00",
    "479.00",
    "483.00",
)


@dataclass(frozen=True, slots=True)
class RealMarketComponents:
    instrument: Instrument
    repository: MemoryInstrumentRepository
    instrument_reference: InstrumentReferenceService
    calendar: LocalTradingCalendarStore
    bar_store: LocalBarStore
    mappings: ProviderInstrumentMappingRegistry
    transport: StaticJsonTransport
    adapter: AlphaVantageDailyAdapter
    request: RealMarketDatasetRequest


class StaticJsonTransport(JsonHttpTransport):
    def __init__(self, payload: object) -> None:
        self.payload = payload
        self.calls = 0

    async def get_json(self, url: str, *, timeout_seconds: float) -> object:
        del url, timeout_seconds
        self.calls += 1
        return self.payload


def spy_instrument() -> Instrument:
    return Instrument(
        instrument_id=SPY_INSTRUMENT_ID,
        symbol="SPY",
        exchange="ARCX",
        name="SPDR S&P 500 ETF Trust",
        asset_type=AssetType.ETF,
        currency="USD",
        lot_size=Decimal("1"),
        tick_size=Decimal("0.01"),
        listing_date=date(1993, 1, 22),
    )


def spy_mapping() -> ProviderInstrumentMapping:
    return ProviderInstrumentMapping(
        instrument_id=SPY_INSTRUMENT_ID,
        instrument=SPY_KEY,
        provider_symbol="SPY",
        provider_timezone="US/Eastern",
        exchange_timezone="America/New_York",
        currency="USD",
        asset_type=AssetType.ETF,
        lot_size=Decimal("1"),
        tick_size=Decimal("0.01"),
        listing_date=date(1993, 1, 22),
        price_unit="USD",
    )


def regular_session(trading_date: date) -> TradingSession:
    zone = ZoneInfo("America/New_York")
    return TradingSession(
        session_id=UUID(int=trading_date.toordinal()),
        exchange="ARCX",
        trading_date=trading_date,
        open_time=datetime.combine(trading_date, time(9, 30), tzinfo=zone),
        close_time=datetime.combine(trading_date, time(16), tzinfo=zone),
    )


def alpha_vantage_payload(
    *,
    dates: tuple[date, ...] = SESSION_DATES,
    prices: tuple[str, ...] = PRICES,
) -> dict[str, object]:
    return {
        "Meta Data": {
            "1. Information": "Daily Prices (open, high, low, close) and Volumes",
            "2. Symbol": "SPY",
            "3. Last Refreshed": dates[-1].isoformat(),
            "4. Output Size": "Full size",
            "5. Time Zone": "US/Eastern",
        },
        "Time Series (Daily)": {
            day.isoformat(): {
                "1. open": price,
                "2. high": str(Decimal(price) + Decimal("1.25")),
                "3. low": str(Decimal(price) - Decimal("1.50")),
                "4. close": str(Decimal(price) + Decimal("0.50")),
                "5. volume": str(80_000_000 + index),
            }
            for index, (day, price) in enumerate(zip(dates, prices, strict=True))
        },
    }


async def real_market_components(
    root: Path,
    *,
    payload: object | None = None,
    dates: tuple[date, ...] = SESSION_DATES,
) -> RealMarketComponents:
    instrument = spy_instrument()
    repository = MemoryInstrumentRepository((instrument,))
    instrument_reference = InstrumentReferenceService(repository)
    calendar = LocalTradingCalendarStore(root)
    await calendar.write_sessions(
        tuple(regular_session(item) for item in dates),
        source="fixture:explicit-nyse-arca-sessions",
    )
    mappings = ProviderInstrumentMappingRegistry((spy_mapping(),))
    transport = StaticJsonTransport(
        alpha_vantage_payload() if payload is None else payload
    )
    adapter = AlphaVantageDailyAdapter(
        api_key="fixture-credential",
        mappings=mappings,
        calendar_store=calendar,
        transport=transport,
    )
    request = RealMarketDatasetRequest.create(
        instruments=(SPY_KEY,),
        start=datetime(2024, 1, 2, tzinfo=timezone.utc),
        end=datetime(2024, 1, 17, tzinfo=timezone.utc),
        created_by="human:test-researcher",
    )
    return RealMarketComponents(
        instrument=instrument,
        repository=repository,
        instrument_reference=instrument_reference,
        calendar=calendar,
        bar_store=LocalBarStore(root),
        mappings=mappings,
        transport=transport,
        adapter=adapter,
        request=request,
    )
