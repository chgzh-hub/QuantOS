"""Deterministic, Decimal-only Trade to portfolio accounting transitions."""

from __future__ import annotations

from decimal import Decimal

from quantos.core.enums import PositionSide, Side
from quantos.core.models import Position, Trade
from quantos.portfolio.accounting_enums import (
    AccountingPositionMode,
    PortfolioAccountingErrorCode,
    PortfolioTransitionType,
    TradeAccountingPolicyStatus,
    TradeApplicationStatus,
)
from quantos.portfolio.accounting_errors import PortfolioAccountingError
from quantos.portfolio.accounting_models import (
    AccountingPosition,
    AppliedTradeIdentity,
    PortfolioAccountingState,
    PortfolioTradeApplication,
    TradeAccountingContext,
    TradeAccountingPolicy,
    finalize_accounting_state,
    finalize_transition,
    trade_semantic_hash,
)
from quantos.portfolio.models import portfolio_semantic_hash

ZERO = Decimal("0")


class PortfolioAccountingEngine:
    """Apply completed Trade facts without Broker, Provider, or order behavior."""

    def apply_trade(
        self,
        *,
        prior_state: PortfolioAccountingState,
        trade: Trade,
        context: TradeAccountingContext,
        policy: TradeAccountingPolicy,
    ) -> PortfolioTradeApplication:
        self._validate_authority(prior_state, trade, context, policy)
        trade_hash = trade_semantic_hash(trade)
        duplicate = next(
            (
                item
                for item in prior_state.applied_trades
                if item.trade_id == trade.trade_id
            ),
            None,
        )
        current = self._find_position(prior_state, context)
        if duplicate is not None:
            if (
                duplicate.trade_hash != trade_hash
                or duplicate.accounting_context_hash != context.context_hash
            ):
                self._fail(
                    PortfolioAccountingErrorCode.TRADE_IDENTITY_CONFLICT,
                    "Trade identity was previously applied with different facts.",
                    trade,
                )
            transition = finalize_transition(
                {
                    "sequence": prior_state.sequence,
                    "prior_state_hash": prior_state.state_hash,
                    "trade_id": trade.trade_id,
                    "trade_hash": trade_hash,
                    "accounting_context_hash": context.context_hash,
                    "transition_type": PortfolioTransitionType.NOOP_DUPLICATE,
                    "signed_quantity_delta": ZERO,
                    "cash_delta": ZERO,
                    "realized_pnl_delta": ZERO,
                    "commission_delta": ZERO,
                    "position_before": current,
                    "position_after": current,
                    "resulting_state_hash": prior_state.state_hash,
                }
            )
            return PortfolioTradeApplication(
                status=TradeApplicationStatus.ALREADY_APPLIED,
                state=prior_state,
                transition=transition,
            )

        if trade.timestamp < prior_state.accounting_timestamp:
            self._fail(
                PortfolioAccountingErrorCode.OUT_OF_ORDER_TRADE,
                "Trade timestamp precedes the portfolio accounting timestamp.",
                trade,
            )

        signed_delta = trade.quantity if trade.side is Side.BUY else -trade.quantity
        cash_delta = (
            -(trade.quantity * trade.price) - trade.commission
            if trade.side is Side.BUY
            else trade.quantity * trade.price - trade.commission
        )
        resulting_cash = prior_state.cash + cash_delta
        if resulting_cash < ZERO:
            self._fail(
                PortfolioAccountingErrorCode.ACCOUNTING_CASH_CONSTRAINT_VIOLATION,
                "Current cash-only policy does not permit negative cash.",
                trade,
            )

        position_after, realized_delta, transition_type = self._transition_position(
            current=current,
            signed_delta=signed_delta,
            trade=trade,
            context=context,
        )
        positions = tuple(item for item in prior_state.positions if item is not current)
        if position_after is not None:
            positions = (*positions, position_after)
        positions = tuple(
            sorted(
                positions,
                key=lambda item: (
                    item.instrument.symbol,
                    item.instrument.exchange,
                    str(item.instrument.instrument_id),
                ),
            )
        )
        sequence = prior_state.sequence + 1
        applied_identity_hash = portfolio_semantic_hash(
            {
                "trade_id": str(trade.trade_id),
                "trade_hash": trade_hash,
                "accounting_context_hash": context.context_hash,
            }
        )
        applied = AppliedTradeIdentity(
            trade_id=trade.trade_id,
            trade_hash=trade_hash,
            accounting_context_hash=context.context_hash,
            applied_identity_hash=applied_identity_hash,
            sequence=sequence,
            timestamp=trade.timestamp,
        )
        state = finalize_accounting_state(
            {
                "portfolio_id": prior_state.portfolio_id,
                "base_currency": prior_state.base_currency,
                "cash": resulting_cash,
                "positions": positions,
                "realized_pnl": prior_state.realized_pnl + realized_delta,
                "cumulative_commission": (
                    prior_state.cumulative_commission + trade.commission
                ),
                "applied_trades": (*prior_state.applied_trades, applied),
                "accounting_timestamp": trade.timestamp,
                "sequence": sequence,
                "policy_id": policy.policy_id,
                "policy_version": policy.version,
                "policy_hash": policy.policy_hash,
            }
        )
        transition = finalize_transition(
            {
                "sequence": sequence,
                "prior_state_hash": prior_state.state_hash,
                "trade_id": trade.trade_id,
                "trade_hash": trade_hash,
                "accounting_context_hash": context.context_hash,
                "transition_type": transition_type,
                "signed_quantity_delta": signed_delta,
                "cash_delta": cash_delta,
                "realized_pnl_delta": realized_delta,
                "commission_delta": trade.commission,
                "position_before": current,
                "position_after": position_after,
                "resulting_state_hash": state.state_hash,
            }
        )
        return PortfolioTradeApplication(
            status=TradeApplicationStatus.APPLIED,
            state=state,
            transition=transition,
        )

    def apply_trades(
        self,
        *,
        prior_state: PortfolioAccountingState,
        trades: tuple[tuple[Trade, TradeAccountingContext], ...],
        policy: TradeAccountingPolicy,
    ) -> tuple[PortfolioTradeApplication, ...]:
        """Apply caller-ordered facts; equal timestamps preserve input sequence."""
        applications: list[PortfolioTradeApplication] = []
        state = prior_state
        for trade, context in trades:
            application = self.apply_trade(
                prior_state=state,
                trade=trade,
                context=context,
                policy=policy,
            )
            applications.append(application)
            state = application.state
        return tuple(applications)

    def _validate_authority(
        self,
        state: PortfolioAccountingState,
        trade: Trade,
        context: TradeAccountingContext,
        policy: TradeAccountingPolicy,
    ) -> None:
        if policy.status is not TradeAccountingPolicyStatus.TESTING:
            self._fail(
                PortfolioAccountingErrorCode.ACCOUNTING_POLICY_MISMATCH,
                "M3-03 accepts TESTING accounting policy only.",
                trade,
            )
        if (
            state.policy_id != policy.policy_id
            or state.policy_version != policy.version
            or state.policy_hash != policy.policy_hash
            or state.base_currency != policy.base_currency
        ):
            self._fail(
                PortfolioAccountingErrorCode.ACCOUNTING_POLICY_MISMATCH,
                "Portfolio state and accounting policy identities differ.",
                trade,
            )
        if (
            context.trade_id != trade.trade_id
            or context.instrument.symbol != trade.symbol
        ):
            self._fail(
                PortfolioAccountingErrorCode.INSTRUMENT_IDENTITY_MISMATCH,
                "Trade and supplied accounting context identities differ.",
                trade,
            )
        if context.instrument.currency != state.base_currency:
            self._fail(
                PortfolioAccountingErrorCode.FX_ACCOUNTING_CONTEXT_REQUIRED,
                "Trade currency differs from portfolio base currency.",
                trade,
            )

    def _find_position(
        self,
        state: PortfolioAccountingState,
        context: TradeAccountingContext,
    ) -> AccountingPosition | None:
        instrument_matches = tuple(
            item
            for item in state.positions
            if item.instrument.instrument_id == context.instrument.instrument_id
        )
        venue_matches = tuple(
            item
            for item in state.positions
            if (
                item.instrument.symbol,
                item.instrument.exchange,
            )
            == (
                context.instrument.symbol,
                context.instrument.exchange,
            )
        )
        matches = tuple(
            {id(item): item for item in (*instrument_matches, *venue_matches)}.values()
        )
        if len(matches) > 1:
            raise PortfolioAccountingError(
                PortfolioAccountingErrorCode.DUPLICATE_POSITION_STATE,
                "Portfolio contains conflicting position identities.",
                symbol=context.instrument.symbol,
            )
        if matches and matches[0].instrument != context.instrument:
            raise PortfolioAccountingError(
                PortfolioAccountingErrorCode.INSTRUMENT_IDENTITY_MISMATCH,
                "Accounting context differs from the existing position identity.",
                symbol=context.instrument.symbol,
            )
        return matches[0] if matches else None

    def _transition_position(
        self,
        *,
        current: AccountingPosition | None,
        signed_delta: Decimal,
        trade: Trade,
        context: TradeAccountingContext,
    ) -> tuple[AccountingPosition | None, Decimal, PortfolioTransitionType]:
        old_quantity = ZERO if current is None else current.position.quantity
        old_average = ZERO if current is None else current.position.average_price
        prior_position_realized = (
            ZERO if current is None else current.position.realized_pnl
        )
        new_quantity = old_quantity + signed_delta
        same_direction = old_quantity == ZERO or old_quantity * signed_delta > ZERO

        realized_delta = ZERO
        if same_direction:
            opening_unit_basis = self._opening_unit_basis(
                signed_delta=signed_delta,
                price=trade.price,
                commission=trade.commission,
            )
            if opening_unit_basis < ZERO:
                self._fail(
                    PortfolioAccountingErrorCode.POSITION_TRANSITION_INVALID,
                    "Opening commission produces an invalid cost basis.",
                    trade,
                )
            new_average = (
                opening_unit_basis
                if old_quantity == ZERO
                else (
                    abs(old_quantity) * old_average
                    + abs(signed_delta) * opening_unit_basis
                )
                / abs(new_quantity)
            )
            transition_type = (
                PortfolioTransitionType.OPEN
                if current is None
                else PortfolioTransitionType.INCREASE
            )
        else:
            closed_quantity = min(abs(old_quantity), abs(signed_delta))
            close_commission = trade.commission * closed_quantity / trade.quantity
            direction = Decimal("1") if old_quantity > ZERO else Decimal("-1")
            realized_delta = (
                direction * closed_quantity * (trade.price - old_average)
                - close_commission
            )
            if new_quantity == ZERO:
                return None, realized_delta, PortfolioTransitionType.CLOSE
            if old_quantity * new_quantity > ZERO:
                new_average = old_average
                transition_type = PortfolioTransitionType.REDUCE
            else:
                residual_commission = trade.commission - close_commission
                new_average = self._opening_unit_basis(
                    signed_delta=new_quantity,
                    price=trade.price,
                    commission=residual_commission,
                )
                if new_average < ZERO:
                    self._fail(
                        PortfolioAccountingErrorCode.POSITION_TRANSITION_INVALID,
                        "Residual opening commission produces an invalid cost basis.",
                        trade,
                    )
                transition_type = PortfolioTransitionType.CROSS_ZERO

        position_side = self._position_side(new_quantity, context.position_mode)
        position = Position(
            symbol=trade.symbol,
            quantity=new_quantity,
            average_price=new_average,
            market_price=trade.price,
            unrealized_pnl=new_quantity * (trade.price - new_average),
            realized_pnl=prior_position_realized + realized_delta,
            position_side=position_side,
        )
        return (
            AccountingPosition(instrument=context.instrument, position=position),
            realized_delta,
            transition_type,
        )

    @staticmethod
    def _opening_unit_basis(
        *, signed_delta: Decimal, price: Decimal, commission: Decimal
    ) -> Decimal:
        if signed_delta > ZERO:
            return price + commission / abs(signed_delta)
        return price - commission / abs(signed_delta)

    @staticmethod
    def _position_side(quantity: Decimal, mode: AccountingPositionMode) -> PositionSide:
        if mode is AccountingPositionMode.NET:
            return PositionSide.NET
        return PositionSide.LONG if quantity > ZERO else PositionSide.SHORT

    @staticmethod
    def _fail(
        code: PortfolioAccountingErrorCode,
        message: str,
        trade: Trade,
    ) -> None:
        raise PortfolioAccountingError(
            code,
            message,
            trade_id=trade.trade_id,
            symbol=trade.symbol,
        )
