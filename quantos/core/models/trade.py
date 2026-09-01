"""Executed trade facts without matching or broker integration."""

from uuid import UUID, uuid4

from pydantic import Field

from quantos.core.enums import Side
from quantos.core.models.base import DomainModel
from quantos.core.time import utc_now
from quantos.core.types import (
    NonEmptyStr,
    NonNegativeDecimal,
    PositiveDecimal,
    UtcDateTime,
)


class Trade(DomainModel):
    """A completed fill fact."""

    trade_id: UUID = Field(default_factory=uuid4)
    order_id: UUID
    symbol: NonEmptyStr
    side: Side
    quantity: PositiveDecimal
    price: PositiveDecimal
    timestamp: UtcDateTime = Field(default_factory=utc_now)
    commission: NonNegativeDecimal
    strategy_id: NonEmptyStr | None = None
