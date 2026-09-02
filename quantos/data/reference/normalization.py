"""Strict Reference normalization without float or timezone guessing."""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID

from pydantic import ValidationError

from quantos.core.enums import AssetType
from quantos.core.models import Instrument
from quantos.core.time import is_timezone_aware
from quantos.data.calendar import TradingSession
from quantos.data.exceptions import DataValidationError
from quantos.data.reference.raw import (
    RawAssetType,
    RawDate,
    RawDateTime,
    RawDecimal,
    RawInstrumentRecord,
    RawTradingSessionRecord,
)


class ReferenceNormalizer:
    """Convert a complete batch or reject it without partial output."""

    def normalize_instruments(
        self, records: tuple[RawInstrumentRecord, ...]
    ) -> tuple[Instrument, ...]:
        try:
            return tuple(self._instrument(record) for record in records)
        except (ValidationError, ValueError, InvalidOperation) as error:
            raise DataValidationError(
                "Raw Instrument batch could not be normalized strictly."
            ) from error

    def normalize_sessions(
        self, records: tuple[RawTradingSessionRecord, ...]
    ) -> tuple[TradingSession, ...]:
        try:
            return tuple(self._session(record) for record in records)
        except (ValidationError, ValueError) as error:
            raise DataValidationError(
                "Raw Trading Session batch could not be normalized strictly."
            ) from error

    def _instrument(self, record: RawInstrumentRecord) -> Instrument:
        values: dict[str, object] = {
            "symbol": record.raw_symbol.strip(),
            "exchange": record.raw_exchange.strip().upper(),
            "name": record.raw_name.strip(),
            "asset_type": self._asset_type(record.raw_asset_type),
            "currency": record.raw_currency.strip().upper(),
            "lot_size": self._decimal(record.raw_lot_size),
            "tick_size": self._decimal(record.raw_tick_size),
            "listing_date": self._date(record.raw_listing_date),
            "delisting_date": self._date(record.raw_delisting_date),
        }
        if record.raw_instrument_id is not None:
            values["instrument_id"] = UUID(str(record.raw_instrument_id))
        return Instrument.model_validate(values)

    def _session(self, record: RawTradingSessionRecord) -> TradingSession:
        values: dict[str, object] = {
            "session_name": record.raw_session_name.strip(),
            "exchange": record.raw_exchange.strip().upper(),
            "trading_date": self._date(record.raw_trading_date),
            "open_time": self._datetime(record.raw_open_time),
            "close_time": self._datetime(record.raw_close_time),
        }
        if record.raw_session_id is not None:
            values["session_id"] = UUID(str(record.raw_session_id))
        return TradingSession.model_validate(values)

    @staticmethod
    def _asset_type(value: RawAssetType) -> AssetType:
        if isinstance(value, AssetType):
            return value
        return AssetType(value.strip().lower())

    @staticmethod
    def _decimal(value: RawDecimal) -> Decimal:
        if isinstance(value, bool):
            raise InvalidOperation
        parsed = value if isinstance(value, Decimal) else Decimal(str(value).strip())
        if not parsed.is_finite():
            raise InvalidOperation
        return parsed

    @staticmethod
    def _date(value: RawDate | None) -> date | None:
        if value is None or isinstance(value, date):
            return value
        return date.fromisoformat(value.strip())

    @staticmethod
    def _datetime(value: RawDateTime) -> datetime:
        parsed = (
            value
            if isinstance(value, datetime)
            else datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        )
        if not is_timezone_aware(parsed):
            raise ValueError("Reference datetimes must include a timezone")
        return parsed
