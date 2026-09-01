"""Position snapshots without pricing or accounting behavior."""

from decimal import Decimal
from typing import Self

from pydantic import model_validator

from quantos.core.enums import PositionSide
from quantos.core.models.base import DomainModel
from quantos.core.types import NonEmptyStr, NonNegativeDecimal


class Position(DomainModel):
    """A position snapshot using explicit signed-quantity semantics."""

    symbol: NonEmptyStr
    quantity: Decimal
    average_price: NonNegativeDecimal
    market_price: NonNegativeDecimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    position_side: PositionSide = PositionSide.NET

    @model_validator(mode="after")
    def validate_quantity_side(self) -> Self:
        """Keep signed quantity consistent with a directional side."""
        if self.position_side is PositionSide.LONG and self.quantity < 0:
            raise ValueError("LONG position quantity must not be negative")
        if self.position_side is PositionSide.SHORT and self.quantity > 0:
            raise ValueError("SHORT position quantity must not be positive")
        return self
