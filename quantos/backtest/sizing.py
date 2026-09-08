"""Execution-time target-percent position sizing for cash-only backtests."""

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_FLOOR, Decimal
from typing import Self
from uuid import UUID

from pydantic import Field, model_validator

from quantos.backtest.costs import ExecutionCostModels
from quantos.backtest.models import BacktestPortfolioSnapshot
from quantos.core.enums import (
    OrderIntentType,
    PositionSizingStatus,
    Side,
    Timeframe,
)
from quantos.core.models import Bar, Instrument, OrderIntent
from quantos.core.models.base import DomainModel
from quantos.core.types import (
    NonEmptyStr,
    NonNegativeDecimal,
    PositiveDecimal,
    UnitDecimal,
    UtcDateTime,
)

ZERO = Decimal("0")
POSITION_SIZING_VERSION = 1


class PositionSizingDecision(DomainModel):
    """Immutable provenance for one execution-time target allocation decision."""

    sequence: int = Field(ge=1)
    intent_id: UUID
    timestamp: UtcDateTime
    target_percent: UnitDecimal
    current_quantity: NonNegativeDecimal
    pre_trade_equity: NonNegativeDecimal
    target_notional: NonNegativeDecimal
    reference_price: PositiveDecimal
    simulated_price: PositiveDecimal
    unconstrained_target_quantity: NonNegativeDecimal
    sized_target_quantity: NonNegativeDecimal
    delta_quantity: Decimal
    lot_size: PositiveDecimal
    affordability_adjusted: bool = False
    status: PositionSizingStatus
    reason: NonEmptyStr

    @model_validator(mode="after")
    def validate_decision(self) -> Self:
        if self.target_notional != self.pre_trade_equity * self.target_percent:
            raise ValueError("target_notional must equal equity times target_percent")
        if self.delta_quantity != (self.sized_target_quantity - self.current_quantity):
            raise ValueError("delta_quantity must match the sized target")
        if (
            self.status
            in {
                PositionSizingStatus.NO_CHANGE,
                PositionSizingStatus.INSUFFICIENT_CAPITAL,
                PositionSizingStatus.REJECT,
            }
            and self.delta_quantity != ZERO
        ):
            raise ValueError("non-execution sizing statuses require zero delta")
        if self.status is PositionSizingStatus.EXECUTE and self.delta_quantity == ZERO:
            raise ValueError("EXECUTE requires a non-zero delta")
        if self.status is PositionSizingStatus.LIQUIDATE and (
            self.target_percent != ZERO
            or self.sized_target_quantity != ZERO
            or self.delta_quantity >= ZERO
        ):
            raise ValueError("LIQUIDATE requires a zero target and negative delta")
        return self


@dataclass(frozen=True, slots=True)
class BacktestTargetPercentRequest:
    """A risk-approved Intent awaiting a future eligible execution Bar."""

    sequence: int
    exchange: str
    timeframe: Timeframe
    intent: OrderIntent
    instrument: Instrument

    @property
    def symbol(self) -> str:
        return self.intent.symbol

    @property
    def side(self) -> Side:
        return self.intent.side

    @property
    def created_at(self) -> datetime:
        return self.intent.created_at


class TargetPercentPositionSizer:
    """Convert one target percentage to an affordable execution-time delta."""

    def __init__(self, cost_models: ExecutionCostModels) -> None:
        self._cost_models = cost_models

    def size(
        self,
        *,
        sequence: int,
        intent: OrderIntent,
        instrument: Instrument,
        bar: Bar,
        portfolio: BacktestPortfolioSnapshot,
    ) -> PositionSizingDecision:
        if (
            intent.intent_type is not OrderIntentType.TARGET_PERCENT
            or intent.target_percent is None
        ):
            raise ValueError("Sizer requires a TARGET_PERCENT OrderIntent")
        if (intent.symbol, instrument.exchange) != (
            instrument.symbol,
            bar.exchange,
        ) or bar.symbol != instrument.symbol:
            raise ValueError("Sizer Instrument, Intent, and Bar identities differ")

        target_percent = intent.target_percent
        position = portfolio.get_position(intent.symbol, instrument.exchange)
        current_quantity = ZERO if position is None else position.quantity
        pre_trade_equity = portfolio.equity
        target_notional = pre_trade_equity * target_percent
        current_notional = current_quantity * bar.close
        side = Side.BUY if target_notional > current_notional else Side.SELL
        preview = self._cost_models.simulate_fill(
            side=side,
            reference_price=bar.close,
            quantity=instrument.lot_size,
            timestamp=bar.timestamp,
        )
        unconstrained = (
            ZERO if target_notional == ZERO else target_notional / preview.fill_price
        )

        if target_percent == ZERO:
            if current_quantity == ZERO:
                return self._decision(
                    sequence=sequence,
                    intent=intent,
                    bar=bar,
                    current_quantity=current_quantity,
                    pre_trade_equity=pre_trade_equity,
                    target_notional=target_notional,
                    simulated_price=preview.fill_price,
                    unconstrained=unconstrained,
                    sized=current_quantity,
                    status=PositionSizingStatus.NO_CHANGE,
                    reason="TARGET_ALREADY_FLAT",
                    lot_size=instrument.lot_size,
                )
            if intent.side is not Side.SELL:
                return self._rejected_side(
                    sequence, intent, instrument, bar, portfolio, preview.fill_price
                )
            return self._decision(
                sequence=sequence,
                intent=intent,
                bar=bar,
                current_quantity=current_quantity,
                pre_trade_equity=pre_trade_equity,
                target_notional=target_notional,
                simulated_price=preview.fill_price,
                unconstrained=unconstrained,
                sized=ZERO,
                status=PositionSizingStatus.LIQUIDATE,
                reason="TARGET_ZERO_FULL_LIQUIDATION",
                lot_size=instrument.lot_size,
            )

        if target_notional == current_notional:
            return self._decision(
                sequence=sequence,
                intent=intent,
                bar=bar,
                current_quantity=current_quantity,
                pre_trade_equity=pre_trade_equity,
                target_notional=target_notional,
                simulated_price=preview.fill_price,
                unconstrained=unconstrained,
                sized=current_quantity,
                status=PositionSizingStatus.NO_CHANGE,
                reason="TARGET_ALLOCATION_UNCHANGED",
                lot_size=instrument.lot_size,
            )

        if side is Side.BUY:
            desired_delta = max(unconstrained - current_quantity, ZERO)
            lot_delta = _round_down_to_lot(desired_delta, instrument.lot_size)
            affordable_delta = _maximum_affordable_buy_quantity(
                cost_models=self._cost_models,
                cash=portfolio.cash,
                reference_price=bar.close,
                lot_size=instrument.lot_size,
                timestamp=bar.timestamp,
            )
            sized_delta = min(lot_delta, affordable_delta)
            if sized_delta == ZERO:
                status = (
                    PositionSizingStatus.INSUFFICIENT_CAPITAL
                    if current_quantity == ZERO
                    else PositionSizingStatus.NO_CHANGE
                )
                reason = (
                    "INSUFFICIENT_CAPITAL_FOR_ONE_LOT"
                    if status is PositionSizingStatus.INSUFFICIENT_CAPITAL
                    else "TARGET_DELTA_BELOW_AFFORDABLE_LOT"
                )
                return self._decision(
                    sequence=sequence,
                    intent=intent,
                    bar=bar,
                    current_quantity=current_quantity,
                    pre_trade_equity=pre_trade_equity,
                    target_notional=target_notional,
                    simulated_price=preview.fill_price,
                    unconstrained=unconstrained,
                    sized=current_quantity,
                    status=status,
                    reason=reason,
                    lot_size=instrument.lot_size,
                    affordability_adjusted=affordable_delta < lot_delta,
                )
            if intent.side is not Side.BUY:
                return self._rejected_side(
                    sequence, intent, instrument, bar, portfolio, preview.fill_price
                )
            return self._decision(
                sequence=sequence,
                intent=intent,
                bar=bar,
                current_quantity=current_quantity,
                pre_trade_equity=pre_trade_equity,
                target_notional=target_notional,
                simulated_price=preview.fill_price,
                unconstrained=unconstrained,
                sized=current_quantity + sized_delta,
                status=PositionSizingStatus.EXECUTE,
                reason="TARGET_PERCENT_BUY_DELTA",
                lot_size=instrument.lot_size,
                affordability_adjusted=affordable_delta < lot_delta,
            )

        desired_sell = max(current_quantity - unconstrained, ZERO)
        sell_quantity = _round_down_to_lot(desired_sell, instrument.lot_size)
        if sell_quantity == ZERO:
            return self._decision(
                sequence=sequence,
                intent=intent,
                bar=bar,
                current_quantity=current_quantity,
                pre_trade_equity=pre_trade_equity,
                target_notional=target_notional,
                simulated_price=preview.fill_price,
                unconstrained=unconstrained,
                sized=current_quantity,
                status=PositionSizingStatus.NO_CHANGE,
                reason="TARGET_DELTA_BELOW_ONE_LOT",
                lot_size=instrument.lot_size,
            )
        if intent.side is not Side.SELL:
            return self._rejected_side(
                sequence, intent, instrument, bar, portfolio, preview.fill_price
            )
        return self._decision(
            sequence=sequence,
            intent=intent,
            bar=bar,
            current_quantity=current_quantity,
            pre_trade_equity=pre_trade_equity,
            target_notional=target_notional,
            simulated_price=preview.fill_price,
            unconstrained=unconstrained,
            sized=current_quantity - sell_quantity,
            status=PositionSizingStatus.EXECUTE,
            reason="TARGET_PERCENT_SELL_DELTA",
            lot_size=instrument.lot_size,
        )

    def _rejected_side(
        self,
        sequence: int,
        intent: OrderIntent,
        instrument: Instrument,
        bar: Bar,
        portfolio: BacktestPortfolioSnapshot,
        simulated_price: Decimal,
    ) -> PositionSizingDecision:
        position = portfolio.get_position(intent.symbol, instrument.exchange)
        current = ZERO if position is None else position.quantity
        target = portfolio.equity * (intent.target_percent or ZERO)
        unconstrained = ZERO if target == ZERO else target / simulated_price
        return self._decision(
            sequence=sequence,
            intent=intent,
            bar=bar,
            current_quantity=current,
            pre_trade_equity=portfolio.equity,
            target_notional=target,
            simulated_price=simulated_price,
            unconstrained=unconstrained,
            sized=current,
            status=PositionSizingStatus.REJECT,
            reason="INTENT_SIDE_DIFFERS_FROM_EXECUTION_DELTA",
            lot_size=instrument.lot_size,
        )

    @staticmethod
    def _decision(
        *,
        sequence: int,
        intent: OrderIntent,
        bar: Bar,
        current_quantity: Decimal,
        pre_trade_equity: Decimal,
        target_notional: Decimal,
        simulated_price: Decimal,
        unconstrained: Decimal,
        sized: Decimal,
        status: PositionSizingStatus,
        reason: str,
        lot_size: Decimal,
        affordability_adjusted: bool = False,
    ) -> PositionSizingDecision:
        assert intent.target_percent is not None
        return PositionSizingDecision(
            sequence=sequence,
            intent_id=intent.order_intent_id,
            timestamp=bar.timestamp,
            target_percent=intent.target_percent,
            current_quantity=current_quantity,
            pre_trade_equity=pre_trade_equity,
            target_notional=target_notional,
            reference_price=bar.close,
            simulated_price=simulated_price,
            unconstrained_target_quantity=unconstrained,
            sized_target_quantity=sized,
            delta_quantity=sized - current_quantity,
            lot_size=lot_size,
            affordability_adjusted=affordability_adjusted,
            status=status,
            reason=reason,
        )


def _maximum_affordable_buy_quantity(
    *,
    cost_models: ExecutionCostModels,
    cash: Decimal,
    reference_price: Decimal,
    lot_size: Decimal,
    timestamp: datetime,
) -> Decimal:
    """Binary-search affordable legal lots through the configured cost model."""
    if cash <= ZERO:
        return ZERO
    upper = int(
        (cash / (reference_price * lot_size)).to_integral_value(rounding=ROUND_FLOOR)
    )
    low = 0
    high = upper
    while low < high:
        midpoint = (low + high + 1) // 2
        quantity = Decimal(midpoint) * lot_size
        fill = cost_models.simulate_fill(
            side=Side.BUY,
            reference_price=reference_price,
            quantity=quantity,
            timestamp=timestamp,
        )
        required_cash = fill.gross_trade_value + fill.commission
        if required_cash <= cash:
            low = midpoint
        else:
            high = midpoint - 1
    return Decimal(low) * lot_size


def _round_down_to_lot(quantity: Decimal, lot_size: Decimal) -> Decimal:
    if quantity <= ZERO:
        return ZERO
    lots = (quantity / lot_size).to_integral_value(rounding=ROUND_FLOOR)
    return lots * lot_size
