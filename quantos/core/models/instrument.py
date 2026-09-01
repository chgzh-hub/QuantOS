"""Tradable-instrument identity and static descriptive data."""

from datetime import date
from typing import Self
from uuid import UUID, uuid4

from pydantic import Field, field_validator, model_validator

from quantos.core.enums import AssetType
from quantos.core.models.base import DomainModel
from quantos.core.types import NonEmptyStr, PositiveDecimal


class Instrument(DomainModel):
    """A validated instrument description without exchange behavior."""

    instrument_id: UUID = Field(default_factory=uuid4)
    symbol: NonEmptyStr
    exchange: NonEmptyStr
    name: NonEmptyStr
    asset_type: AssetType
    currency: str
    lot_size: PositiveDecimal
    tick_size: PositiveDecimal
    listing_date: date | None = None
    delisting_date: date | None = None

    @field_validator("exchange")
    @classmethod
    def normalize_exchange(cls, value: str) -> str:
        """Use an explicit uppercase exchange without inferring from symbol."""
        return value.strip().upper()

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str) -> str:
        """Normalize and validate an ISO-style three-letter currency code."""
        normalized = value.strip().upper()
        if len(normalized) != 3 or not normalized.isalpha():
            raise ValueError("currency must be a three-letter alphabetic code")
        return normalized

    @model_validator(mode="after")
    def validate_dates(self) -> Self:
        """Reject a delisting date earlier than the listing date."""
        if (
            self.listing_date is not None
            and self.delisting_date is not None
            and self.delisting_date < self.listing_date
        ):
            raise ValueError("delisting_date must not be earlier than listing_date")
        return self
