"""Frozen M1-07 SPY/ARCX live-verification scope and explicit sessions."""

from datetime import date, datetime, time, timezone
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid5
from zoneinfo import ZoneInfo

from quantos.core.enums import AssetType, Timeframe
from quantos.core.models import Instrument
from quantos.data.calendar import TradingSession
from quantos.data.ingestion import IngestionRequest
from quantos.data.real_market.models import (
    ProviderInstrumentMapping,
    RealMarketDatasetRequest,
)
from quantos.data.snapshot import InstrumentKey

LIVE_START = datetime(2026, 8, 3, tzinfo=timezone.utc)
LIVE_END = datetime(2026, 9, 1, tzinfo=timezone.utc)
SPY_INSTRUMENT_ID = UUID("00000000-0000-0000-0000-000000001601")
SPY_KEY = InstrumentKey(symbol="SPY", exchange="ARCX")
ARCX_CALENDAR_SOURCE = (
    "research-static:NYSE-2026-published-holiday-schedule-reviewed-v1"
)
ARCX_TRADING_DATES = tuple(
    date(2026, 8, day)
    for day in (
        3,
        4,
        5,
        6,
        7,
        10,
        11,
        12,
        13,
        14,
        17,
        18,
        19,
        20,
        21,
        24,
        25,
        26,
        27,
        28,
        31,
    )
)


def live_arcx_sessions() -> tuple[TradingSession, ...]:
    """Return reviewed regular sessions; never derive them from weekdays."""
    zone = ZoneInfo("America/New_York")
    return tuple(
        TradingSession(
            session_id=uuid5(
                NAMESPACE_URL,
                f"quantos:ARCX:{trading_date.isoformat()}:regular",
            ),
            exchange="ARCX",
            trading_date=trading_date,
            open_time=datetime.combine(trading_date, time(9, 30), tzinfo=zone),
            close_time=datetime.combine(trading_date, time(16), tzinfo=zone),
        )
        for trading_date in ARCX_TRADING_DATES
    )


def live_ingestion_request() -> IngestionRequest:
    """Build the immutable external-test request without a credential field."""
    return IngestionRequest(
        source="alpha_vantage",
        exchange="ARCX",
        timeframe=Timeframe.ONE_DAY,
        start=LIVE_START,
        end=LIVE_END,
        requested_symbols=("SPY",),
    )


def live_dataset_request() -> RealMarketDatasetRequest:
    """Build the frozen persistent-import request."""
    return RealMarketDatasetRequest.create(
        instruments=(SPY_KEY,),
        start=LIVE_START,
        end=LIVE_END,
        created_by="human:m1-07-live-verification",
    )


def live_spy_instrument() -> Instrument:
    """Return the explicit authoritative Instrument candidate."""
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


def live_spy_mapping() -> ProviderInstrumentMapping:
    """Return the immutable Provider mapping; metadata cannot override it."""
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
