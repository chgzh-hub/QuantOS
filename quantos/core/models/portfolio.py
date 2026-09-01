"""Portfolio snapshots without valuation or accounting engines."""

from decimal import Decimal
from uuid import UUID, uuid4

from pydantic import Field

from quantos.core.models.base import DomainModel
from quantos.core.models.position import Position
from quantos.core.time import utc_now
from quantos.core.types import UtcDateTime


class PortfolioSnapshot(DomainModel):
    """An immutable collection of already-calculated portfolio facts."""

    portfolio_id: UUID = Field(default_factory=uuid4)
    timestamp: UtcDateTime = Field(default_factory=utc_now)
    cash: Decimal
    market_value: Decimal
    total_equity: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    positions: tuple[Position, ...] = ()
