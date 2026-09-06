"""Next-eligible-Bar-close execution simulation with no broker integration."""

from dataclasses import dataclass
from decimal import Decimal

from quantos.backtest.costs import (
    ExecutionCostConfig,
    ExecutionCostModelFactory,
    ExecutionCostModels,
    ExecutionCostProvenance,
    SimulatedFill,
)
from quantos.backtest.exceptions import (
    BacktestRiskError,
    UnsupportedBacktestIntentError,
    UnsupportedBacktestOrderTypeError,
)
from quantos.backtest.models import (
    BacktestOrderRecord,
    BacktestPortfolioSnapshot,
    BacktestTradeRecord,
)
from quantos.core.enums import (
    OrderIntentType,
    OrderStatus,
    OrderType,
    RiskDecisionType,
    Side,
    Timeframe,
)
from quantos.core.models import Bar, Instrument, Order, OrderIntent, RiskDecision, Trade

ZERO = Decimal("0")


@dataclass(frozen=True, slots=True)
class ExecutionOutcome:
    """One terminal simulated order attempt and optional full-fill Trade."""

    order: BacktestOrderRecord
    trade: BacktestTradeRecord | None
    simulated_fill: SimulatedFill | None = None
    reject_reason: str | None = None


class NextBarCloseFillModel:
    """Fill a MARKET order fully at a strictly later eligible Bar close."""

    @staticmethod
    def is_eligible(order: BacktestOrderRecord, bar: Bar) -> bool:
        return (
            order.order.status is OrderStatus.CREATED
            and order.order.symbol == bar.symbol
            and order.exchange == bar.exchange
            and order.timeframe is bar.timeframe
            and bar.timestamp > order.intent_created_at
        )

    @staticmethod
    def fill(
        order: BacktestOrderRecord,
        bar: Bar,
        portfolio: BacktestPortfolioSnapshot,
        cost_models: ExecutionCostModels | None = None,
    ) -> ExecutionOutcome:
        if not NextBarCloseFillModel.is_eligible(order, bar):
            raise BacktestRiskError("Order is not eligible on the current Bar.")
        domain_order = order.order
        position = portfolio.get_position(domain_order.symbol, order.exchange)
        models = cost_models or ExecutionCostModelFactory.create(
            ExecutionCostConfig.zero()
        )
        simulated_fill = models.simulate_fill(
            side=domain_order.side,
            reference_price=bar.close,
            quantity=domain_order.quantity,
            timestamp=bar.timestamp,
        )
        required_cash = simulated_fill.gross_trade_value + simulated_fill.commission
        reason: str | None = None
        if domain_order.side is Side.BUY and required_cash > portfolio.cash:
            reason = "INSUFFICIENT_CASH"
        elif domain_order.side is Side.SELL and (
            position is None or domain_order.quantity > position.quantity
        ):
            reason = "INSUFFICIENT_POSITION"
        if reason is not None:
            rejected = Order.model_validate(
                {
                    **domain_order.model_dump(),
                    "status": OrderStatus.REJECTED,
                    "updated_at": bar.timestamp,
                }
            )
            return ExecutionOutcome(
                order=order.with_order(rejected),
                trade=None,
                simulated_fill=None,
                reject_reason=reason,
            )
        filled = Order.model_validate(
            {
                **domain_order.model_dump(),
                "status": OrderStatus.FILLED,
                "filled_quantity": domain_order.quantity,
                "updated_at": bar.timestamp,
            }
        )
        trade = Trade(
            order_id=filled.order_id,
            symbol=filled.symbol,
            side=filled.side,
            quantity=filled.quantity,
            price=simulated_fill.fill_price,
            timestamp=bar.timestamp,
            commission=simulated_fill.commission,
            strategy_id=filled.strategy_id,
        )
        return ExecutionOutcome(
            order=order.with_order(filled),
            trade=BacktestTradeRecord(
                sequence=order.sequence,
                exchange=order.exchange,
                timeframe=order.timeframe,
                trade=trade,
                simulated_fill=simulated_fill,
            ),
            simulated_fill=simulated_fill,
        )


class ExecutionSimulator:
    """Own deterministic pending simulated Orders but never mutate a Portfolio."""

    def __init__(self, costs: ExecutionCostConfig | None = None) -> None:
        self._orders: list[BacktestOrderRecord] = []
        self._trades: list[BacktestTradeRecord] = []
        self._next_sequence = 1
        self._cost_models = ExecutionCostModelFactory.create(
            costs or ExecutionCostConfig.zero()
        )
        self._fills: list[SimulatedFill] = []

    @property
    def cost_provenance(self) -> ExecutionCostProvenance:
        return self._cost_models.provenance

    @property
    def fills(self) -> tuple[SimulatedFill, ...]:
        return tuple(self._fills)

    @property
    def total_commission(self) -> Decimal:
        return sum((item.commission for item in self._fills), start=ZERO)

    @property
    def total_slippage_cost(self) -> Decimal:
        return sum((item.slippage_amount for item in self._fills), start=ZERO)

    @property
    def total_execution_cost(self) -> Decimal:
        return self.total_commission + self.total_slippage_cost

    @property
    def orders(self) -> tuple[BacktestOrderRecord, ...]:
        return tuple(self._orders)

    @property
    def trades(self) -> tuple[BacktestTradeRecord, ...]:
        return tuple(self._trades)

    @property
    def pending(self) -> tuple[BacktestOrderRecord, ...]:
        return tuple(
            item for item in self._orders if item.order.status is OrderStatus.CREATED
        )

    def submit(
        self,
        intent: OrderIntent,
        decision: RiskDecision,
        instrument: Instrument,
        timeframe: Timeframe,
    ) -> BacktestOrderRecord:
        if (
            decision.decision is not RiskDecisionType.PASS
            or decision.order_intent_id != intent.order_intent_id
        ):
            raise BacktestRiskError(
                "A simulated Order requires its matching PASS RiskDecision."
            )
        if intent.intent_type is not OrderIntentType.QUANTITY:
            raise UnsupportedBacktestIntentError(
                "Execution accepts QUANTITY OrderIntents only."
            )
        if intent.order_type is not OrderType.MARKET:
            raise UnsupportedBacktestOrderTypeError(
                "Execution accepts MARKET Orders only."
            )
        if (intent.symbol, instrument.exchange) != (
            instrument.symbol,
            instrument.exchange,
        ):
            raise BacktestRiskError("Intent and Instrument identity differ.")
        assert intent.quantity is not None
        order = Order(
            order_intent_id=intent.order_intent_id,
            strategy_id=intent.strategy_id,
            symbol=intent.symbol,
            side=intent.side,
            order_type=intent.order_type,
            quantity=intent.quantity,
            filled_quantity=ZERO,
            status=OrderStatus.CREATED,
            created_at=intent.created_at,
            updated_at=intent.created_at,
        )
        record = BacktestOrderRecord(
            sequence=self._next_sequence,
            exchange=instrument.exchange,
            timeframe=timeframe,
            intent_created_at=intent.created_at,
            order=order,
        )
        self._next_sequence += 1
        self._orders.append(record)
        return record

    def eligible_orders(self, bar: Bar) -> tuple[BacktestOrderRecord, ...]:
        return tuple(
            item
            for item in self._orders
            if NextBarCloseFillModel.is_eligible(item, bar)
        )

    def execute(
        self,
        order: BacktestOrderRecord,
        bar: Bar,
        portfolio: BacktestPortfolioSnapshot,
    ) -> ExecutionOutcome:
        outcome = NextBarCloseFillModel.fill(
            order,
            bar,
            portfolio,
            self._cost_models,
        )
        self._replace(outcome.order)
        if outcome.trade is not None:
            self._trades.append(outcome.trade)
            assert outcome.simulated_fill is not None
            self._fills.append(outcome.simulated_fill)
        return outcome

    def cancel_all(self, timestamp: object) -> tuple[BacktestOrderRecord, ...]:
        from datetime import datetime

        assert isinstance(timestamp, datetime)
        cancelled: list[BacktestOrderRecord] = []
        for item in self.pending:
            order = Order.model_validate(
                {
                    **item.order.model_dump(),
                    "status": OrderStatus.CANCELLED,
                    "updated_at": timestamp,
                }
            )
            updated = item.with_order(order)
            self._replace(updated)
            cancelled.append(updated)
        return tuple(cancelled)

    def _replace(self, updated: BacktestOrderRecord) -> None:
        index = next(
            index
            for index, existing in enumerate(self._orders)
            if existing.sequence == updated.sequence
        )
        self._orders[index] = updated
