"""Small deterministic factories for precise, timezone-aware test data."""

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from quantos.core.enums import AssetType, Timeframe
from quantos.core.models import Bar, Instrument, Tick
from quantos.data import TradingSession

BASE_TIME = datetime(2026, 1, 5, tzinfo=timezone.utc)


def make_instrument(symbol: str = "AAA", exchange: str = "XTEST") -> Instrument:
    return Instrument(
        symbol=symbol,
        exchange=exchange,
        name=f"{symbol} Test Instrument",
        asset_type=AssetType.ETF,
        currency="USD",
        lot_size=Decimal("1"),
        tick_size=Decimal("0.01"),
    )


def make_bar(
    *,
    symbol: str = "AAA",
    exchange: str = "XTEST",
    timestamp: datetime = BASE_TIME,
    timeframe: Timeframe = Timeframe.ONE_DAY,
    close: Decimal = Decimal("10.5"),
) -> Bar:
    return Bar(
        symbol=symbol,
        exchange=exchange,
        timestamp=timestamp,
        open=Decimal("10"),
        high=Decimal("11"),
        low=Decimal("9"),
        close=close,
        volume=Decimal("100"),
        timeframe=timeframe,
    )


def make_tick(
    *,
    symbol: str = "AAA",
    exchange: str = "XTEST",
    timestamp: datetime = BASE_TIME,
    last_price: Decimal = Decimal("10.5"),
) -> Tick:
    return Tick(
        symbol=symbol,
        exchange=exchange,
        timestamp=timestamp,
        last_price=last_price,
        volume=Decimal("100"),
    )


def make_session(
    trading_date: date,
    exchange: str = "XTEST",
) -> TradingSession:
    open_time = datetime.combine(trading_date, time(9, 30), tzinfo=timezone.utc)
    return TradingSession(
        exchange=exchange,
        trading_date=trading_date,
        open_time=open_time,
        close_time=open_time + timedelta(hours=6),
    )
