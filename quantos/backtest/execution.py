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
from quantos.backtest.sizing import (
    BacktestTargetPercentRequest,
    PositionSizingDecision,
    TargetPercentPositionSizer,
)
from quantos.core.enums import (
    OrderIntentType,
    OrderStatus,
    OrderType,
    PositionSizingStatus,
    RiskDecisionType,
    Side,
    Timeframe,
)
from quantos.core.models import Bar, Instrument, Order, OrderIntent, RiskDecision, Trade

ZERO = Decimal("0")
PendingExecution = BacktestOrderRecord | BacktestTargetPercentRequest


@dataclass(frozen=True, slots=True)
class ExecutionOutcome:
    """One terminal simulated order attempt and optional full-fill Trade."""

    order: BacktestOrderRecord
    trade: BacktestTradeRecord | None
    simulated_fill: SimulatedFill | None = None
    reject_reason: str | None = None


@dataclass(frozen=True, slots=True)
class TargetPercentExecutionOutcome:
    """One sizing decision and its optional executable order/fill."""

    decision: PositionSizingDecision
    order: BacktestOrderRecord | None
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
    """Own deterministic pending execution state but never mutate a Portfolio."""

    def __init__(self, costs: ExecutionCostConfig | None = None) -> None:
        self._orders: list[BacktestOrderRecord] = []
        self._target_requests: list[BacktestTargetPercentRequest] = []
        self._resolved_target_sequences: set[int] = set()
        self._sizing_decisions: list[PositionSizingDecision] = []
        self._trades: list[BacktestTradeRecord] = []
        self._next_sequence = 1
        self._cost_models = ExecutionCostModelFactory.create(
            costs or ExecutionCostConfig.zero()
        )
        self._position_sizer = TargetPercentPositionSizer(self._cost_models)
        self._fills: list[SimulatedFill] = []

    @property
    def cost_provenance(self) -> ExecutionCostProvenance:
        return self._cost_models.provenance

    @property
    def fills(self) -> tuple[SimulatedFill, ...]:
        return tuple(self._fills)

    @property
    def sizing_decisions(self) -> tuple[PositionSizingDecision, ...]:
        return tuple(self._sizing_decisions)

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
    def pending(self) -> tuple[PendingExecution, ...]:
        orders: list[PendingExecution] = [
            item for item in self._orders if item.order.status is OrderStatus.CREATED
        ]
        orders.extend(
            item
            for item in self._target_requests
            if item.sequence not in self._resolved_target_sequences
        )
        return tuple(sorted(orders, key=lambda item: item.sequence))

    def has_pending(self, *, symbol: str, exchange: str) -> bool:
        return any(
            (
                item.order.symbol
                if isinstance(item, BacktestOrderRecord)
                else item.symbol
            )
            == symbol
            and item.exchange == exchange
            for item in self.pending
        )

    def submit(
        self,
        intent: OrderIntent,
        decision: RiskDecision,
        instrument: Instrument,
        timeframe: Timeframe,
    ) -> BacktestOrderRecord:
        self._validate_submission(intent, decision, instrument)
        if intent.intent_type is not OrderIntentType.QUANTITY:
            raise UnsupportedBacktestIntentError(
                "Fixed execution accepts QUANTITY OrderIntents only."
            )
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

    def submit_target_percent(
        self,
        intent: OrderIntent,
        decision: RiskDecision,
        instrument: Instrument,
        timeframe: Timeframe,
    ) -> BacktestTargetPercentRequest:
        self._validate_submission(intent, decision, instrument)
        if intent.intent_type is not OrderIntentType.TARGET_PERCENT:
            raise UnsupportedBacktestIntentError(
                "Target sizing requires a TARGET_PERCENT OrderIntent."
            )
        request = BacktestTargetPercentRequest(
            sequence=self._next_sequence,
            exchange=instrument.exchange,
            timeframe=timeframe,
            intent=intent,
            instrument=instrument,
        )
        self._next_sequence += 1
        self._target_requests.append(request)
        return request

    @staticmethod
    def _validate_submission(
        intent: OrderIntent,
        decision: RiskDecision,
        instrument: Instrument,
    ) -> None:
        if (
            decision.decision is not RiskDecisionType.PASS
            or decision.order_intent_id != intent.order_intent_id
        ):
            raise BacktestRiskError(
                "A simulated execution requires its matching PASS RiskDecision."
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

    def eligible_orders(self, bar: Bar) -> tuple[BacktestOrderRecord, ...]:
        return tuple(
            item
            for item in self._orders
            if NextBarCloseFillModel.is_eligible(item, bar)
        )

    def eligible_executions(self, bar: Bar) -> tuple[PendingExecution, ...]:
        eligible: list[PendingExecution] = list(self.eligible_orders(bar))
        eligible.extend(
            item
            for item in self._target_requests
            if item.sequence not in self._resolved_target_sequences
            and item.symbol == bar.symbol
            and item.exchange == bar.exchange
            and item.timeframe is bar.timeframe
            and bar.timestamp > item.intent.created_at
        )
        return tuple(sorted(eligible, key=lambda item: item.sequence))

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
        self._record_fill(outcome.trade, outcome.simulated_fill)
        return outcome

    def execute_target_percent(
        self,
        request: BacktestTargetPercentRequest,
        bar: Bar,
        portfolio: BacktestPortfolioSnapshot,
    ) -> TargetPercentExecutionOutcome:
        if request not in self.eligible_executions(bar):
            raise BacktestRiskError(
                "Sizing request is not eligible on the current Bar."
            )
        decision = self._position_sizer.size(
            sequence=request.sequence,
            intent=request.intent,
            instrument=request.instrument,
            bar=bar,
            portfolio=portfolio,
        )
        self._sizing_decisions.append(decision)
        self._resolved_target_sequences.add(request.sequence)
        if decision.status not in {
            PositionSizingStatus.EXECUTE,
            PositionSizingStatus.LIQUIDATE,
        }:
            return TargetPercentExecutionOutcome(decision, None, None)

        side = Side.BUY if decision.delta_quantity > ZERO else Side.SELL
        order = Order(
            order_intent_id=request.intent.order_intent_id,
            strategy_id=request.intent.strategy_id,
            symbol=request.intent.symbol,
            side=side,
            order_type=request.intent.order_type,
            quantity=abs(decision.delta_quantity),
            filled_quantity=ZERO,
            status=OrderStatus.CREATED,
            created_at=request.intent.created_at,
            updated_at=request.intent.created_at,
        )
        record = BacktestOrderRecord(
            sequence=request.sequence,
            exchange=request.exchange,
            timeframe=request.timeframe,
            intent_created_at=request.intent.created_at,
            order=order,
        )
        self._orders.append(record)
        outcome = NextBarCloseFillModel.fill(
            record,
            bar,
            portfolio,
            self._cost_models,
        )
        self._replace(outcome.order)
        self._record_fill(outcome.trade, outcome.simulated_fill)
        return TargetPercentExecutionOutcome(
            decision=decision,
            order=outcome.order,
            trade=outcome.trade,
            simulated_fill=outcome.simulated_fill,
            reject_reason=outcome.reject_reason,
        )

    def _record_fill(
        self,
        trade: BacktestTradeRecord | None,
        simulated_fill: SimulatedFill | None,
    ) -> None:
        if trade is None:
            return
        self._trades.append(trade)
        assert simulated_fill is not None
        self._fills.append(simulated_fill)

    def cancel_all(self, timestamp: object) -> tuple[BacktestOrderRecord, ...]:
        from datetime import datetime

        assert isinstance(timestamp, datetime)
        cancelled: list[BacktestOrderRecord] = []
        for item in self.eligible_pending_orders:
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

    @property
    def eligible_pending_orders(self) -> tuple[BacktestOrderRecord, ...]:
        return tuple(
            item for item in self._orders if item.order.status is OrderStatus.CREATED
        )

    def cancel_target_requests(self) -> tuple[BacktestTargetPercentRequest, ...]:
        cancelled = tuple(
            item
            for item in self._target_requests
            if item.sequence not in self._resolved_target_sequences
        )
        self._resolved_target_sequences.update(item.sequence for item in cancelled)
        return cancelled

    def _replace(self, updated: BacktestOrderRecord) -> None:
        index = next(
            index
            for index, existing in enumerate(self._orders)
            if existing.sequence == updated.sequence
        )
        self._orders[index] = updated
