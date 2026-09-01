"""Validated market-data facts without aggregation or subscriptions."""

from typing import Self

from pydantic import field_validator, model_validator

from quantos.core.enums import Timeframe
from quantos.core.models.base import DomainModel
from quantos.core.types import (
    NonEmptyStr,
    NonNegativeDecimal,
    PositiveDecimal,
    UtcDateTime,
)


class Bar(DomainModel):
    """A completed OHLCV bar at one declared timeframe."""

    symbol: NonEmptyStr
    exchange: NonEmptyStr
    timestamp: UtcDateTime
    open: PositiveDecimal
    high: PositiveDecimal
    low: PositiveDecimal
    close: PositiveDecimal
    volume: NonNegativeDecimal
    timeframe: Timeframe

    @field_validator("exchange")
    @classmethod
    def normalize_exchange(cls, value: str) -> str:
        """Use an explicit uppercase exchange without inferring from symbol."""
        return value.strip().upper()

    @model_validator(mode="after")
    def validate_ohlc(self) -> Self:
        """Ensure high and low contain the open and close prices."""
        if self.high < self.low:
            raise ValueError("high must be greater than or equal to low")
        if self.open > self.high or self.close > self.high:
            raise ValueError("high must not be below open or close")
        if self.open < self.low or self.close < self.low:
            raise ValueError("low must not be above open or close")
        return self


class Tick(DomainModel):
    """A minimal point-in-time market quote."""

    symbol: NonEmptyStr
    exchange: NonEmptyStr
    timestamp: UtcDateTime
    last_price: PositiveDecimal
    volume: NonNegativeDecimal
    bid_price: PositiveDecimal | None = None
    ask_price: PositiveDecimal | None = None
    bid_size: NonNegativeDecimal | None = None
    ask_size: NonNegativeDecimal | None = None

    @field_validator("exchange")
    @classmethod
    def normalize_exchange(cls, value: str) -> str:
        """Use an explicit uppercase exchange without inferring from symbol."""
        return value.strip().upper()
