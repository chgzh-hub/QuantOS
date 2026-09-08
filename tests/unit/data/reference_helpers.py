"""Synthetic TEST_A/TESTEX Reference facts and an in-memory Repository."""

from collections.abc import Sequence
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from quantos.core.enums import AssetType
from quantos.core.models import Instrument
from quantos.data.calendar import TradingSession
from quantos.persistence.repositories import InstrumentRepository

TEST_TZ = timezone(timedelta(hours=8))


def make_reference_instrument(
    *,
    symbol: str = "TEST_A",
    exchange: str = "TESTEX",
    instrument_id: UUID | None = None,
    lot_size: Decimal = Decimal("100"),
    listing_date: date | None = date(2026, 1, 1),
    delisting_date: date | None = None,
) -> Instrument:
    values: dict[str, object] = {
        "symbol": symbol,
        "exchange": exchange,
        "name": f"{symbol} Synthetic Instrument",
        "asset_type": AssetType.STOCK,
        "currency": "CNY",
        "lot_size": lot_size,
        "tick_size": Decimal("0.01"),
        "listing_date": listing_date,
        "delisting_date": delisting_date,
    }
    if instrument_id is not None:
        values["instrument_id"] = instrument_id
    return Instrument.model_validate(values)


def make_reference_session(
    trading_date: date = date(2026, 1, 5),
    *,
    exchange: str = "TESTEX",
    session_name: str = "regular",
    open_hour: int = 9,
    open_minute: int = 30,
    close_hour: int = 15,
    close_minute: int = 0,
    session_id: UUID | None = None,
) -> TradingSession:
    values: dict[str, object] = {
        "exchange": exchange,
        "session_name": session_name,
        "trading_date": trading_date,
        "open_time": datetime.combine(
            trading_date, time(open_hour, open_minute), tzinfo=TEST_TZ
        ),
        "close_time": datetime.combine(
            trading_date, time(close_hour, close_minute), tzinfo=TEST_TZ
        ),
    }
    if session_id is not None:
        values["session_id"] = session_id
    return TradingSession.model_validate(values)


class MemoryInstrumentRepository(InstrumentRepository):
    def __init__(self, instruments: tuple[Instrument, ...] = ()) -> None:
        self.instruments = list(instruments)

    async def add(self, entity: Instrument) -> Instrument:
        self.instruments.append(entity)
        return entity

    async def add_many(self, entities: Sequence[Instrument]) -> tuple[Instrument, ...]:
        frozen = tuple(entities)
        self.instruments.extend(frozen)
        return frozen

    async def get_by_id(self, entity_id: UUID) -> Instrument | None:
        return next(
            (
                instrument
                for instrument in self.instruments
                if instrument.instrument_id == entity_id
            ),
            None,
        )

    async def get_by_symbol_exchange(
        self, symbol: str, exchange: str
    ) -> Instrument | None:
        return next(
            (
                instrument
                for instrument in self.instruments
                if instrument.symbol == symbol and instrument.exchange == exchange
            ),
            None,
        )

    async def list(self) -> list[Instrument]:
        return list(self.instruments)
