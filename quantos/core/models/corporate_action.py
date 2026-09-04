"""Corporate-action and cumulative adjustment-factor domain facts."""

from datetime import date
from typing import Self
from uuid import UUID, uuid4

from pydantic import Field, field_validator, model_validator

from quantos.core.enums import AdjustmentType, CorporateActionType
from quantos.core.models.base import DomainModel
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, PositiveDecimal, UtcDateTime


class CorporateAction(DomainModel):
    """One reported company action; it is not an adjustment algorithm."""

    action_id: UUID = Field(default_factory=uuid4)
    instrument_id: UUID
    symbol: NonEmptyStr
    exchange: NonEmptyStr
    action_type: CorporateActionType
    ex_date: date
    record_date: date | None = None
    payment_date: date | None = None
    announced_at: UtcDateTime | None = None
    effective_at: UtcDateTime | None = None
    cash_amount: PositiveDecimal | None = None
    ratio_numerator: PositiveDecimal | None = None
    ratio_denominator: PositiveDecimal | None = None
    currency: str | None = None
    source: NonEmptyStr
    created_at: UtcDateTime = Field(default_factory=utc_now)

    @field_validator("exchange")
    @classmethod
    def normalize_exchange(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().upper()
        if len(normalized) != 3 or not normalized.isalpha():
            raise ValueError("currency must be a three-letter alphabetic code")
        return normalized

    @field_validator(
        "cash_amount", "ratio_numerator", "ratio_denominator", mode="before"
    )
    @classmethod
    def reject_float_decimal_inputs(cls, value: object) -> object:
        if isinstance(value, (float, bool)):
            raise ValueError("financial values must not use float or bool")
        return value

    @model_validator(mode="after")
    def validate_action_fields(self) -> Self:
        ratios_present = (
            self.ratio_numerator is not None,
            self.ratio_denominator is not None,
        )
        if ratios_present[0] != ratios_present[1]:
            raise ValueError("ratio numerator and denominator must appear together")
        if self.action_type is CorporateActionType.CASH_DIVIDEND:
            if self.cash_amount is None or self.currency is None:
                raise ValueError("cash dividend requires amount and currency")
            if any(ratios_present):
                raise ValueError("cash dividend must not contain split ratios")
            return self
        if self.cash_amount is not None or self.currency is not None:
            raise ValueError("non-cash action must not contain cash fields")
        if self.action_type in {
            CorporateActionType.STOCK_DIVIDEND,
            CorporateActionType.SPLIT,
            CorporateActionType.REVERSE_SPLIT,
            CorporateActionType.RIGHTS_ISSUE,
        } and not all(ratios_present):
            raise ValueError("share-based action requires a positive explicit ratio")
        return self


class AdjustmentFactor(DomainModel):
    """One directly applicable cumulative factor for one adjustment direction."""

    factor_id: UUID = Field(default_factory=uuid4)
    instrument_id: UUID
    symbol: NonEmptyStr
    exchange: NonEmptyStr
    effective_date: date
    adjustment_type: AdjustmentType
    factor: PositiveDecimal
    source: NonEmptyStr
    source_action_ids: tuple[UUID, ...] = ()
    created_at: UtcDateTime = Field(default_factory=utc_now)

    @field_validator("exchange")
    @classmethod
    def normalize_exchange(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("factor", mode="before")
    @classmethod
    def reject_float_factor(cls, value: object) -> object:
        if isinstance(value, (float, bool)):
            raise ValueError("adjustment factor must not use float or bool")
        return value

    @model_validator(mode="after")
    def validate_adjustment_fact(self) -> Self:
        if self.adjustment_type is AdjustmentType.NONE:
            raise ValueError("NONE does not have an Adjustment Factor")
        if len(set(self.source_action_ids)) != len(self.source_action_ids):
            raise ValueError("source_action_ids must not contain duplicates")
        return self
