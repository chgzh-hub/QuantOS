"""Deterministic synthetic-only ingestion fixtures."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from quantos.core.enums import Timeframe
from quantos.data.ingestion import IngestionPolicy, IngestionRequest, RawBarRecord

INGESTION_TIME = datetime(2026, 3, 1, tzinfo=timezone.utc)
SYNTHETIC_SOURCE = "synthetic-test-data"
TEST_EXCHANGE = "TESTEX"


def make_raw_bar(
    *,
    symbol: str = "TEST_A",
    exchange: str = TEST_EXCHANGE,
    timestamp: datetime | str = INGESTION_TIME,
    open_price: Decimal | int | str = "10.10",
    high: Decimal | int | str = "11.20",
    low: Decimal | int | str = "9.90",
    close: Decimal | int | str = "10.30",
    volume: Decimal | int | str = "1000",
    timeframe: Timeframe | str = Timeframe.ONE_DAY,
    source: str = SYNTHETIC_SOURCE,
) -> RawBarRecord:
    return RawBarRecord(
        raw_symbol=symbol,
        raw_exchange=exchange,
        raw_timestamp=timestamp,
        raw_open=open_price,
        raw_high=high,
        raw_low=low,
        raw_close=close,
        raw_volume=volume,
        raw_timeframe=timeframe,
        source=source,
    )


def make_ingestion_request(
    *,
    policy: IngestionPolicy = IngestionPolicy.STRICT,
    symbols: tuple[str, ...] = ("TEST_A", "TEST_B"),
) -> IngestionRequest:
    return IngestionRequest(
        source=SYNTHETIC_SOURCE,
        exchange=TEST_EXCHANGE,
        timeframe=Timeframe.ONE_DAY,
        start=INGESTION_TIME - timedelta(days=1),
        end=INGESTION_TIME + timedelta(days=40),
        policy=policy,
        requested_symbols=symbols,
    )
