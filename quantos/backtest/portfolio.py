"""Decimal-only long cash-accounting for simulated backtest trades."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from quantos.backtest.exceptions import (
    BacktestAccountingError,
    BacktestInvariantError,
)
from quantos.backtest.models import (
    BacktestPortfolioSnapshot,
    BacktestPositionSnapshot,
)
from quantos.backtest.performance_models import RealizedPnLEvent
from quantos.core.enums import PositionSide, Side
from quantos.core.models import Bar, Trade

ZERO = Decimal("0")


@dataclass(slots=True)
class _PositionState:
    symbol: str
    exchange: str
    quantity: Decimal
    average_price: Decimal


class CashLedger:
    """Single-currency cash movements with no reservation, fees, or interest."""

    def __init__(self, opening_cash: Decimal) -> None:
        if opening_cash <= ZERO:
            raise BacktestAccountingError("Opening cash must be positive.")
        self._opening_cash = opening_cash
        self._current_cash = opening_cash
        self._total_buys = ZERO
        self._total_sells = ZERO

    @property
    def opening_cash(self) -> Decimal:
        return self._opening_cash

    @property
    def current_cash(self) -> Decimal:
        return self._current_cash

    @property
    def total_buys(self) -> Decimal:
        return self._total_buys

    @property
    def total_sells(self) -> Decimal:
        return self._total_sells

    @property
    def realized_cashflow(self) -> Decimal:
        return self._total_sells - self._total_buys

    def debit(self, amount: Decimal) -> None:
        if amount <= ZERO:
            raise BacktestAccountingError("Cash debit must be positive.")
        if amount > self._current_cash:
            raise BacktestAccountingError("Simulated cash is insufficient.")
        self._current_cash -= amount
        self._total_buys += amount
        self._validate()

    def credit(self, amount: Decimal) -> None:
        if amount <= ZERO:
            raise BacktestAccountingError("Cash credit must be positive.")
        self._current_cash += amount
        self._total_sells += amount
        self._validate()

    def _validate(self) -> None:
        if self._current_cash < ZERO:
            raise BacktestInvariantError("Cash accounting produced negative cash.")
        expected = self._opening_cash - self._total_buys + self._total_sells
        if self._current_cash != expected:
            raise BacktestInvariantError("Cash ledger conservation failed.")


class PortfolioAccounting:
    """Mutable internal state changed only by validated simulated Trade facts."""

    def __init__(self, initial_cash: Decimal, base_currency: str) -> None:
        self._cash = CashLedger(initial_cash)
        self._base_currency = base_currency
        self._positions: dict[tuple[str, str], _PositionState] = {}
        self._marks: dict[tuple[str, str], Decimal] = {}
        self._realized_by_position: dict[tuple[str, str], Decimal] = {}
        self._realized_pnl = ZERO
        self._timestamp: datetime | None = None
        self._next_realized_sequence = 1
        self._validate_invariants()

    @property
    def cash_ledger(self) -> CashLedger:
        return self._cash

    def apply_trade(self, trade: Trade, *, exchange: str) -> RealizedPnLEvent | None:
        """Apply one zero-commission Trade atomically using long average cost."""
        if trade.commission != ZERO:
            raise BacktestAccountingError(
                "M0-18 accounting accepts zero-commission simulated Trades only."
            )
        key = (trade.symbol, exchange)
        quantity = trade.quantity
        notional = quantity * trade.price
        current = self._positions.get(key)
        realized_event: RealizedPnLEvent | None = None
        if trade.side is Side.BUY:
            if notional > self._cash.current_cash:
                raise BacktestAccountingError("Simulated cash is insufficient.")
            old_quantity = ZERO if current is None else current.quantity
            old_average = ZERO if current is None else current.average_price
            new_quantity = old_quantity + quantity
            new_average = (
                trade.price
                if old_quantity == ZERO
                else (old_quantity * old_average + quantity * trade.price)
                / new_quantity
            )
            self._cash.debit(notional)
            self._positions[key] = _PositionState(
                symbol=trade.symbol,
                exchange=exchange,
                quantity=new_quantity,
                average_price=new_average,
            )
        else:
            if current is None or quantity > current.quantity:
                raise BacktestAccountingError(
                    "Simulated long position is insufficient for SELL."
                )
            realized = (trade.price - current.average_price) * quantity
            remaining = current.quantity - quantity
            self._cash.credit(notional)
            self._realized_pnl += realized
            self._realized_by_position[key] = (
                self._realized_by_position.get(key, ZERO) + realized
            )
            realized_event = RealizedPnLEvent(
                sequence=self._next_realized_sequence,
                trade_id=trade.trade_id,
                symbol=trade.symbol,
                timestamp=trade.timestamp,
                realized_pnl=realized,
            )
            self._next_realized_sequence += 1
            if remaining == ZERO:
                del self._positions[key]
            else:
                current.quantity = remaining
        self._timestamp = trade.timestamp
        self._validate_invariants()
        return realized_event

    def mark(self, bar: Bar) -> BacktestPortfolioSnapshot:
        """Update one last-known valuation mark without fabricating market data."""
        self._marks[(bar.symbol, bar.exchange)] = bar.close
        self._timestamp = bar.timestamp
        snapshot = self.snapshot()
        self._validate_invariants(snapshot)
        return snapshot

    def snapshot(self) -> BacktestPortfolioSnapshot:
        positions: list[BacktestPositionSnapshot] = []
        for key, state in sorted(self._positions.items()):
            mark = self._marks.get(key, state.average_price)
            unrealized = (mark - state.average_price) * state.quantity
            positions.append(
                BacktestPositionSnapshot(
                    symbol=state.symbol,
                    exchange=state.exchange,
                    quantity=state.quantity,
                    average_price=state.average_price,
                    market_price=mark,
                    unrealized_pnl=unrealized,
                    realized_pnl=self._realized_by_position.get(key, ZERO),
                    position_side=PositionSide.LONG,
                )
            )
        frozen = tuple(positions)
        market_value = sum(
            (item.quantity * item.market_price for item in frozen), start=ZERO
        )
        unrealized_pnl = sum((item.unrealized_pnl for item in frozen), start=ZERO)
        return BacktestPortfolioSnapshot(
            timestamp=self._timestamp,
            base_currency=self._base_currency,
            initial_cash=self._cash.opening_cash,
            cash=self._cash.current_cash,
            market_value=market_value,
            equity=self._cash.current_cash + market_value,
            realized_pnl=self._realized_pnl,
            unrealized_pnl=unrealized_pnl,
            positions=frozen,
        )

    def get_position(
        self, symbol: str, exchange: str
    ) -> BacktestPositionSnapshot | None:
        return self.snapshot().get_position(symbol, exchange)

    def _validate_invariants(
        self, snapshot: BacktestPortfolioSnapshot | None = None
    ) -> None:
        if self._cash.current_cash < ZERO:
            raise BacktestInvariantError("Cash must never be negative.")
        if any(position.quantity < ZERO for position in self._positions.values()):
            raise BacktestInvariantError(
                "Long position quantity must never be negative."
            )
        view = snapshot or self.snapshot()
        calculated_market_value = sum(
            (position.quantity * position.market_price for position in view.positions),
            start=ZERO,
        )
        if view.market_value != calculated_market_value:
            raise BacktestInvariantError("Portfolio market value invariant failed.")
        if view.equity != view.cash + view.market_value:
            raise BacktestInvariantError("Portfolio equity invariant failed.")
        pnl = view.realized_pnl + view.unrealized_pnl
        if view.equity - view.initial_cash != pnl:
            raise BacktestInvariantError("Portfolio PnL conservation invariant failed.")
