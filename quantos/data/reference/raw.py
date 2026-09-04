"""Provider-neutral raw Reference records kept outside domain models."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import field_validator

from quantos.core.enums import (
    AdjustmentType,
    AssetType,
    CorporateActionType,
)
from quantos.core.models.base import DomainModel

RawDecimal = Decimal | int | str
RawDate = date | str
RawDateTime = datetime | str
RawAssetType = AssetType | str


class RawInstrumentRecord(DomainModel):
    raw_instrument_id: UUID | str | None = None
    raw_symbol: str
    raw_exchange: str
    raw_name: str
    raw_asset_type: RawAssetType
    raw_currency: str
    raw_lot_size: RawDecimal
    raw_tick_size: RawDecimal
    raw_listing_date: RawDate | None = None
    raw_delisting_date: RawDate | None = None

    @field_validator("raw_lot_size", "raw_tick_size", mode="before")
    @classmethod
    def reject_float_and_bool(cls, value: object) -> object:
        if isinstance(value, bool) or not isinstance(value, (Decimal, int, str)):
            raise ValueError("raw sizes must be Decimal, int, or numeric strings")
        return value


class RawTradingSessionRecord(DomainModel):
    raw_session_id: UUID | str | None = None
    raw_session_name: str = "regular"
    raw_exchange: str
    raw_trading_date: RawDate
    raw_open_time: RawDateTime
    raw_close_time: RawDateTime


class RawCorporateActionRecord(DomainModel):
    raw_action_id: UUID | str | None = None
    raw_instrument_id: UUID | str
    raw_symbol: str
    raw_exchange: str
    raw_action_type: CorporateActionType | str
    raw_ex_date: RawDate
    raw_record_date: RawDate | None = None
    raw_payment_date: RawDate | None = None
    raw_announced_at: RawDateTime | None = None
    raw_effective_at: RawDateTime | None = None
    raw_cash_amount: RawDecimal | None = None
    raw_ratio_numerator: RawDecimal | None = None
    raw_ratio_denominator: RawDecimal | None = None
    raw_currency: str | None = None
    raw_source: str
    raw_created_at: RawDateTime | None = None

    @field_validator(
        "raw_cash_amount",
        "raw_ratio_numerator",
        "raw_ratio_denominator",
        mode="before",
    )
    @classmethod
    def reject_float_and_bool(cls, value: object) -> object:
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, (Decimal, int, str))
        ):
            raise ValueError("raw financial values must not use float or bool")
        return value


class RawAdjustmentFactorRecord(DomainModel):
    raw_factor_id: UUID | str | None = None
    raw_instrument_id: UUID | str
    raw_symbol: str
    raw_exchange: str
    raw_effective_date: RawDate
    raw_adjustment_type: AdjustmentType | str
    raw_factor: RawDecimal
    raw_source_action_ids: tuple[UUID | str, ...] = ()
    raw_source: str
    raw_created_at: RawDateTime | None = None

    @field_validator("raw_factor", mode="before")
    @classmethod
    def reject_float_and_bool(cls, value: object) -> object:
        if isinstance(value, bool) or not isinstance(value, (Decimal, int, str)):
            raise ValueError("raw factor must not use float or bool")
        return value
