"""Decimal-only long cash-accounting for simulated backtest trades."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from quantos.backtest.corporate_actions import ScheduledCorporateAction
from quantos.backtest.exceptions import (
    BacktestAccountingError,
    BacktestInvariantError,
    UnsupportedCorporateActionError,
)
from quantos.backtest.models import (
    BacktestPortfolioSnapshot,
    BacktestPositionSnapshot,
)
from quantos.backtest.performance_models import (
    CorporateActionAppliedEvent,
    RealizedPnLEvent,
)
from quantos.core.enums import CorporateActionType, PositionSide, Side
from quantos.core.models import Bar, Trade

ZERO = Decimal("0")
COST_BASIS_QUANTUM = Decimal("0.000000000000000001")


@dataclass(slots=True)
class _PositionState:
    symbol: str
    exchange: str
    quantity: Decimal
    average_price: Decimal
    cost_basis: Decimal


class CashLedger:
    """Single-currency net cash movements with no reservation or interest."""

    def __init__(self, opening_cash: Decimal) -> None:
        if opening_cash <= ZERO:
            raise BacktestAccountingError("Opening cash must be positive.")
        self._opening_cash = opening_cash
        self._current_cash = opening_cash
        self._total_buys = ZERO
        self._total_sells = ZERO
        self._total_dividends = ZERO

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
    def total_dividends(self) -> Decimal:
        return self._total_dividends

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

    def credit_dividend(self, amount: Decimal) -> None:
        if amount <= ZERO:
            raise BacktestAccountingError("Dividend cash credit must be positive.")
        self._current_cash += amount
        self._total_dividends += amount
        self._validate()

    def _validate(self) -> None:
        if self._current_cash < ZERO:
            raise BacktestInvariantError("Cash accounting produced negative cash.")
        expected = (
            self._opening_cash
            - self._total_buys
            + self._total_sells
            + self._total_dividends
        )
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
        self._dividend_income = ZERO
        self._timestamp: datetime | None = None
        self._next_realized_sequence = 1
        self._validate_invariants()

    @property
    def cash_ledger(self) -> CashLedger:
        return self._cash

    def apply_trade(self, trade: Trade, *, exchange: str) -> RealizedPnLEvent | None:
        """Apply one cost-aware Trade atomically using long average cost."""
        key = (trade.symbol, exchange)
        quantity = trade.quantity
        notional = quantity * trade.price
        current = self._positions.get(key)
        realized_event: RealizedPnLEvent | None = None
        if trade.side is Side.BUY:
            required_cash = notional + trade.commission
            if required_cash > self._cash.current_cash:
                raise BacktestAccountingError("Simulated cash is insufficient.")
            old_quantity = ZERO if current is None else current.quantity
            old_cost_basis = ZERO if current is None else current.cost_basis
            new_quantity = old_quantity + quantity
            new_cost_basis = old_cost_basis + notional + trade.commission
            new_average = new_cost_basis / new_quantity
            self._cash.debit(required_cash)
            self._positions[key] = _PositionState(
                symbol=trade.symbol,
                exchange=exchange,
                quantity=new_quantity,
                average_price=new_average,
                cost_basis=new_cost_basis,
            )
        else:
            if current is None or quantity > current.quantity:
                raise BacktestAccountingError(
                    "Simulated long position is insufficient for SELL."
                )
            net_proceeds = notional - trade.commission
            sold_cost_basis = (
                current.cost_basis
                if quantity == current.quantity
                else (current.cost_basis * quantity / current.quantity).quantize(
                    COST_BASIS_QUANTUM
                )
            )
            realized = net_proceeds - sold_cost_basis
            remaining = current.quantity - quantity
            self._cash.credit(net_proceeds)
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
                current.cost_basis -= sold_cost_basis
                current.average_price = current.cost_basis / remaining
        self._marks.setdefault(key, trade.price)
        self._timestamp = trade.timestamp
        self._validate_invariants()
        return realized_event

    def apply_corporate_action(
        self,
        scheduled: ScheduledCorporateAction,
        *,
        sequence: int,
    ) -> CorporateActionAppliedEvent:
        """Apply one validated action at the frozen session opening."""
        action = scheduled.action
        key = (action.symbol, action.exchange)
        current = self._positions.get(key)
        quantity_before = ZERO if current is None else current.quantity
        average_before = None if current is None else current.average_price
        cash_before = self._cash.current_cash
        dividend_income = ZERO
        split_factor: Decimal | None = None

        if action.action_type is CorporateActionType.CASH_DIVIDEND:
            assert action.cash_amount is not None
            dividend_income = quantity_before * action.cash_amount
            if dividend_income > ZERO:
                self._cash.credit_dividend(dividend_income)
        elif action.action_type in {
            CorporateActionType.SPLIT,
            CorporateActionType.REVERSE_SPLIT,
        }:
            assert action.ratio_numerator is not None
            assert action.ratio_denominator is not None
            split_factor = action.ratio_numerator / action.ratio_denominator
            if current is not None:
                current.quantity *= split_factor
                current.average_price = current.cost_basis / current.quantity
                if key in self._marks:
                    self._marks[key] /= split_factor
        else:
            raise UnsupportedCorporateActionError(
                "Corporate Action type has no portfolio accounting semantics."
            )

        current_after = self._positions.get(key)
        quantity_after = ZERO if current_after is None else current_after.quantity
        average_after = None if current_after is None else current_after.average_price
        self._dividend_income += dividend_income
        self._timestamp = scheduled.effective_timestamp
        event = CorporateActionAppliedEvent(
            sequence=sequence,
            action_id=action.action_id,
            action_type=action.action_type,
            instrument_id=action.instrument_id,
            symbol=action.symbol,
            exchange=action.exchange,
            effective_date=action.ex_date,
            effective_timestamp=scheduled.effective_timestamp,
            quantity_before=quantity_before,
            quantity_after=quantity_after,
            average_cost_before=average_before,
            average_cost_after=average_after,
            cash_before=cash_before,
            cash_after=self._cash.current_cash,
            cash_amount_per_share=action.cash_amount,
            split_factor=split_factor,
            dividend_income=dividend_income,
            source_action_hash=scheduled.source_action_hash,
        )
        self._validate_invariants()
        return event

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
            unrealized = mark * state.quantity - state.cost_basis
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
            dividend_income=self._dividend_income,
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
        pnl = view.realized_pnl + view.unrealized_pnl + view.dividend_income
        if view.equity - view.initial_cash != pnl:
            raise BacktestInvariantError("Portfolio PnL conservation invariant failed.")
