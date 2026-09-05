"""Callback-scoped read-only views of simulated pending orders."""

from collections.abc import Callable
from decimal import Decimal

from quantos.backtest.models import BacktestOrderRecord
from quantos.core.enums import OrderStatus, Side
from quantos.core.models.base import DomainModel
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.data.snapshot import InstrumentKey


class BacktestOrderView(DomainModel):
    """Immutable strategy-safe order facts without mutation methods."""

    symbol: NonEmptyStr
    exchange: NonEmptyStr
    side: Side
    quantity: Decimal
    status: OrderStatus
    created_at: UtcDateTime


class BacktestOrders:
    """Read pending simulator state without exposing the simulator or Orders."""

    def __init__(
        self,
        provider: Callable[[], tuple[BacktestOrderRecord, ...]],
        phase_guard: Callable[[], None],
    ) -> None:
        self.__provider = provider
        self.__phase_guard = phase_guard

    @property
    def pending(self) -> tuple[BacktestOrderView, ...]:
        self.__phase_guard()
        return tuple(
            BacktestOrderView(
                symbol=item.order.symbol,
                exchange=item.exchange,
                side=item.order.side,
                quantity=item.order.quantity,
                status=item.order.status,
                created_at=item.order.created_at,
            )
            for item in self.__provider()
            if item.order.status is OrderStatus.CREATED
        )

    def has_pending(
        self,
        instrument: InstrumentKey,
        side: Side | None = None,
    ) -> bool:
        """Check one exact Instrument, optionally filtered by Side."""
        return any(
            item.symbol == instrument.symbol
            and item.exchange == instrument.exchange
            and (side is None or item.side is side)
            for item in self.pending
        )
