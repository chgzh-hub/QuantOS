"""Strict Reference normalization without float or timezone guessing."""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID

from pydantic import ValidationError

from quantos.core.enums import AdjustmentType, AssetType, CorporateActionType
from quantos.core.models import AdjustmentFactor, CorporateAction, Instrument
from quantos.core.time import is_timezone_aware
from quantos.data.calendar import TradingSession
from quantos.data.exceptions import DataValidationError
from quantos.data.reference.raw import (
    RawAdjustmentFactorRecord,
    RawAssetType,
    RawCorporateActionRecord,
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

    def normalize_corporate_actions(
        self, records: tuple[RawCorporateActionRecord, ...]
    ) -> tuple[CorporateAction, ...]:
        try:
            return tuple(self._corporate_action(record) for record in records)
        except (ValidationError, ValueError, InvalidOperation) as error:
            raise DataValidationError(
                "Raw Corporate Action batch could not be normalized strictly."
            ) from error

    def normalize_adjustment_factors(
        self, records: tuple[RawAdjustmentFactorRecord, ...]
    ) -> tuple[AdjustmentFactor, ...]:
        try:
            return tuple(self._adjustment_factor(record) for record in records)
        except (ValidationError, ValueError, InvalidOperation) as error:
            raise DataValidationError(
                "Raw Adjustment Factor batch could not be normalized strictly."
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

    def _corporate_action(self, record: RawCorporateActionRecord) -> CorporateAction:
        values: dict[str, object] = {
            "instrument_id": UUID(str(record.raw_instrument_id)),
            "symbol": record.raw_symbol.strip(),
            "exchange": record.raw_exchange.strip().upper(),
            "action_type": self._corporate_action_type(record.raw_action_type),
            "ex_date": self._date(record.raw_ex_date),
            "record_date": self._date(record.raw_record_date),
            "payment_date": self._date(record.raw_payment_date),
            "announced_at": self._optional_datetime(record.raw_announced_at),
            "effective_at": self._optional_datetime(record.raw_effective_at),
            "cash_amount": self._optional_decimal(record.raw_cash_amount),
            "ratio_numerator": self._optional_decimal(record.raw_ratio_numerator),
            "ratio_denominator": self._optional_decimal(record.raw_ratio_denominator),
            "currency": record.raw_currency,
            "source": record.raw_source.strip(),
        }
        if record.raw_action_id is not None:
            values["action_id"] = UUID(str(record.raw_action_id))
        if record.raw_created_at is not None:
            values["created_at"] = self._datetime(record.raw_created_at)
        return CorporateAction.model_validate(values)

    def _adjustment_factor(self, record: RawAdjustmentFactorRecord) -> AdjustmentFactor:
        values: dict[str, object] = {
            "instrument_id": UUID(str(record.raw_instrument_id)),
            "symbol": record.raw_symbol.strip(),
            "exchange": record.raw_exchange.strip().upper(),
            "effective_date": self._date(record.raw_effective_date),
            "adjustment_type": self._adjustment_type(record.raw_adjustment_type),
            "factor": self._decimal(record.raw_factor),
            "source_action_ids": tuple(
                UUID(str(item)) for item in record.raw_source_action_ids
            ),
            "source": record.raw_source.strip(),
        }
        if record.raw_factor_id is not None:
            values["factor_id"] = UUID(str(record.raw_factor_id))
        if record.raw_created_at is not None:
            values["created_at"] = self._datetime(record.raw_created_at)
        return AdjustmentFactor.model_validate(values)

    @staticmethod
    def _corporate_action_type(
        value: CorporateActionType | str,
    ) -> CorporateActionType:
        if isinstance(value, CorporateActionType):
            return value
        return CorporateActionType(value.strip().lower())

    @staticmethod
    def _adjustment_type(value: AdjustmentType | str) -> AdjustmentType:
        if isinstance(value, AdjustmentType):
            return value
        return AdjustmentType(value.strip().lower())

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

    @classmethod
    def _optional_decimal(cls, value: RawDecimal | None) -> Decimal | None:
        return None if value is None else cls._decimal(value)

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

    @classmethod
    def _optional_datetime(cls, value: RawDateTime | None) -> datetime | None:
        return None if value is None else cls._datetime(value)
