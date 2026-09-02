"""Read-only access to the authoritative PostgreSQL Instrument registry."""

from datetime import date

from quantos.core.enums import AssetType
from quantos.core.models import Instrument
from quantos.data.contracts import normalize_exchange
from quantos.persistence.repositories import InstrumentRepository


def is_instrument_active_on(instrument: Instrument, trading_date: date) -> bool:
    """Return lifecycle activity with inclusive listing/delisting boundaries.

    A missing listing date means the start is unknown rather than inferred,
    so it is treated as unbounded by this compatibility layer.
    """
    if instrument.listing_date is not None and trading_date < instrument.listing_date:
        return False
    return not (
        instrument.delisting_date is not None
        and trading_date > instrument.delisting_date
    )


class InstrumentReferenceService:
    """Expose domain Instruments without leaking Repository sessions."""

    def __init__(self, repository: InstrumentRepository) -> None:
        self._repository = repository

    async def get_instrument(self, symbol: str, exchange: str) -> Instrument | None:
        normalized_symbol = symbol.strip()
        if not normalized_symbol:
            return None
        normalized_exchange = normalize_exchange(exchange)
        return await self._repository.get_by_symbol_exchange(
            normalized_symbol, normalized_exchange
        )

    async def list_instruments(
        self,
        *,
        exchange: str | None = None,
        asset_type: AssetType | None = None,
        active_on: date | None = None,
    ) -> tuple[Instrument, ...]:
        normalized_exchange = None if exchange is None else normalize_exchange(exchange)
        instruments = await self._repository.list()
        selected = (
            instrument
            for instrument in instruments
            if (
                normalized_exchange is None
                or instrument.exchange == normalized_exchange
            )
            and (asset_type is None or instrument.asset_type is asset_type)
            and (active_on is None or is_instrument_active_on(instrument, active_on))
        )
        return tuple(sorted(selected, key=lambda item: (item.symbol, item.exchange)))

    async def is_active_on(
        self, symbol: str, exchange: str, trading_date: date
    ) -> bool:
        instrument = await self.get_instrument(symbol, exchange)
        return instrument is not None and is_instrument_active_on(
            instrument, trading_date
        )
