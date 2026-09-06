"""Next-Bar-close simulated order lifecycle tests."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from quantos.backtest import (
    BacktestPortfolioSnapshot,
    BacktestRiskError,
    CommissionModelType,
    CommissionSpec,
    ExecutionCostConfig,
    ExecutionSimulator,
    NextBarCloseFillModel,
    PortfolioAccounting,
    SlippageModelType,
    SlippageSpec,
)
from quantos.backtest.models import BacktestOrderRecord
from quantos.core.enums import (
    OrderIntentType,
    OrderStatus,
    OrderType,
    RiskDecisionType,
    Side,
    Timeframe,
)
from quantos.core.models import Bar, OrderIntent, RiskDecision
from tests.unit.data.reference_helpers import make_reference_instrument

T1 = datetime(2026, 1, 5, 2, tzinfo=timezone.utc)
T2 = T1 + timedelta(days=1)


def bar(
    *,
    timestamp: datetime = T2,
    symbol: str = "TEST_A",
    exchange: str = "TESTEX",
    close: Decimal = Decimal("120"),
) -> Bar:
    return Bar(
        symbol=symbol,
        exchange=exchange,
        timestamp=timestamp,
        open=close,
        high=close,
        low=close,
        close=close,
        volume=Decimal("1000"),
        timeframe=Timeframe.ONE_DAY,
    )


def intent(*, side: Side = Side.BUY, quantity: Decimal = Decimal("1")) -> OrderIntent:
    return OrderIntent(
        strategy_id="strategy-test",
        symbol="TEST_A",
        side=side,
        order_type=OrderType.MARKET,
        intent_type=OrderIntentType.QUANTITY,
        quantity=quantity,
        created_at=T1,
    )


def decision(item: OrderIntent) -> RiskDecision:
    return RiskDecision(
        order_intent_id=item.order_intent_id,
        decision=RiskDecisionType.PASS,
        timestamp=T1,
        reason="BACKTEST_RISK_PASS",
    )


def submit(
    simulator: ExecutionSimulator,
    *,
    side: Side = Side.BUY,
    quantity: Decimal = Decimal("1"),
) -> BacktestOrderRecord:
    item = intent(side=side, quantity=quantity)
    return simulator.submit(
        item,
        decision(item),
        make_reference_instrument(symbol="TEST_A", exchange="TESTEX"),
        Timeframe.ONE_DAY,
    )


def snapshot(cash: Decimal = Decimal("1000")) -> BacktestPortfolioSnapshot:
    return PortfolioAccounting(cash, "CNY").snapshot()


def test_next_bar_close_fills_entire_market_order() -> None:
    simulator = ExecutionSimulator()
    order = submit(simulator, quantity=Decimal("2"))

    outcome = simulator.execute(order, bar(), snapshot())

    assert outcome.order.order.status is OrderStatus.FILLED
    assert outcome.order.order.filled_quantity == Decimal("2")
    assert outcome.trade is not None
    assert outcome.trade.trade.price == Decimal("120")


def test_same_bar_is_never_eligible() -> None:
    simulator = ExecutionSimulator()
    order = submit(simulator)

    assert not NextBarCloseFillModel.is_eligible(order, bar(timestamp=T1))
    assert simulator.eligible_orders(bar(timestamp=T1)) == ()


def test_wrong_symbol_bar_does_not_fill_order() -> None:
    simulator = ExecutionSimulator()
    submit(simulator)

    assert simulator.eligible_orders(bar(symbol="TEST_B")) == ()


def test_wrong_exchange_bar_does_not_fill_order() -> None:
    simulator = ExecutionSimulator()
    submit(simulator)

    assert simulator.eligible_orders(bar(exchange="OTHER")) == ()


def test_later_gap_bar_for_same_identity_is_eligible() -> None:
    simulator = ExecutionSimulator()
    order = submit(simulator)

    later = bar(timestamp=T2 + timedelta(days=10))
    assert simulator.eligible_orders(later) == (order,)


def test_trade_has_fill_time_zero_commission_and_provenance() -> None:
    simulator = ExecutionSimulator()
    order = submit(simulator)

    outcome = simulator.execute(order, bar(), snapshot())

    assert outcome.trade is not None
    assert outcome.trade.trade.timestamp == T2
    assert outcome.trade.trade.timestamp > order.intent_created_at
    assert outcome.trade.trade.commission == Decimal("0")
    assert outcome.trade.trade.strategy_id == "strategy-test"


def test_pending_order_is_cancelled_at_end_without_trade() -> None:
    simulator = ExecutionSimulator()
    submit(simulator)

    cancelled = simulator.cancel_all(T2)

    assert cancelled[0].order.status is OrderStatus.CANCELLED
    assert simulator.trades == ()
    assert simulator.pending == ()
    assert simulator.total_execution_cost == Decimal("0")


def test_execution_time_insufficient_cash_rejects_without_trade() -> None:
    simulator = ExecutionSimulator()
    order = submit(simulator, quantity=Decimal("20"))

    outcome = simulator.execute(order, bar(close=Decimal("100")), snapshot())

    assert outcome.order.order.status is OrderStatus.REJECTED
    assert outcome.reject_reason == "INSUFFICIENT_CASH"
    assert outcome.trade is None
    assert outcome.simulated_fill is None
    assert simulator.total_execution_cost == Decimal("0")


def test_cost_aware_cash_check_rejects_reference_affordable_buy() -> None:
    simulator = ExecutionSimulator(
        ExecutionCostConfig(
            commission=CommissionSpec(
                model_type=CommissionModelType.PROPORTIONAL,
                rate=Decimal("0.01"),
            ),
            slippage=SlippageSpec(
                model_type=SlippageModelType.BPS,
                bps=Decimal("100"),
            ),
        )
    )
    order = submit(simulator)
    outcome = simulator.execute(
        order, bar(close=Decimal("100")), snapshot(Decimal("100"))
    )
    assert outcome.order.order.status is OrderStatus.REJECTED
    assert outcome.trade is None
    assert outcome.simulated_fill is None
    assert simulator.total_commission == Decimal("0")
    assert simulator.total_slippage_cost == Decimal("0")


def test_buy_fill_records_directional_slippage_and_commission_exactly() -> None:
    simulator = ExecutionSimulator(
        ExecutionCostConfig(
            commission=CommissionSpec(
                model_type=CommissionModelType.PROPORTIONAL,
                rate=Decimal("0.001"),
            ),
            slippage=SlippageSpec(
                model_type=SlippageModelType.BPS,
                bps=Decimal("10"),
            ),
        )
    )
    order = submit(simulator, quantity=Decimal("10"))
    outcome = simulator.execute(
        order, bar(close=Decimal("100")), snapshot(Decimal("2000"))
    )
    assert outcome.trade is not None
    assert outcome.simulated_fill is not None
    assert outcome.trade.trade.price == Decimal("100.100")
    assert outcome.trade.trade.commission == Decimal("1.001000")
    assert outcome.simulated_fill.reference_price == Decimal("100")
    assert outcome.simulated_fill.gross_trade_value == Decimal("1001.000")
    assert outcome.simulated_fill.slippage_amount == Decimal("1.000")
    assert simulator.total_execution_cost == Decimal("2.001000")


def test_execution_time_insufficient_position_rejects_without_trade() -> None:
    simulator = ExecutionSimulator()
    order = submit(simulator, side=Side.SELL, quantity=Decimal("2"))

    outcome = simulator.execute(order, bar(), snapshot())

    assert outcome.order.order.status is OrderStatus.REJECTED
    assert outcome.reject_reason == "INSUFFICIENT_POSITION"
    assert outcome.trade is None


def test_multiple_orders_use_creation_sequence_not_uuid_order() -> None:
    simulator = ExecutionSimulator()
    first = submit(simulator, quantity=Decimal("2"))
    second = submit(simulator, quantity=Decimal("3"))

    assert (first.sequence, second.sequence) == (1, 2)
    assert simulator.eligible_orders(bar()) == (first, second)


def test_sequential_execution_makes_first_fill_and_second_reject() -> None:
    simulator = ExecutionSimulator()
    first = submit(simulator, quantity=Decimal("6"))
    second = submit(simulator, quantity=Decimal("6"))
    accounting = PortfolioAccounting(Decimal("1000"), "CNY")

    first_outcome = simulator.execute(
        first, bar(close=Decimal("100")), accounting.snapshot()
    )
    assert first_outcome.trade is not None
    accounting.apply_trade(first_outcome.trade.trade, exchange="TESTEX")
    second_outcome = simulator.execute(
        second, bar(close=Decimal("100")), accounting.snapshot()
    )

    assert first_outcome.order.order.status is OrderStatus.FILLED
    assert second_outcome.order.order.status is OrderStatus.REJECTED


def test_fill_model_refuses_ineligible_direct_call() -> None:
    simulator = ExecutionSimulator()
    order = submit(simulator)

    with pytest.raises(BacktestRiskError, match="not eligible"):
        simulator.execute(order, bar(timestamp=T1), snapshot())


def test_execution_simulator_never_mutates_portfolio() -> None:
    simulator = ExecutionSimulator()
    order = submit(simulator)
    accounting = PortfolioAccounting(Decimal("1000"), "CNY")
    before = accounting.snapshot()

    outcome = simulator.execute(order, bar(close=Decimal("100")), before)

    assert outcome.trade is not None
    assert accounting.snapshot() == before


def test_fill_is_full_even_when_bar_volume_is_small() -> None:
    simulator = ExecutionSimulator()
    order = submit(simulator, quantity=Decimal("100"))
    tiny_volume = bar(close=Decimal("1")).model_copy(update={"volume": Decimal("1")})

    outcome = simulator.execute(order, tiny_volume, snapshot())

    assert outcome.order.order.filled_quantity == Decimal("100")
    assert outcome.trade is not None
    assert outcome.trade.trade.quantity == Decimal("100")


def test_execution_uses_adjusted_bar_as_given_without_factor_logic() -> None:
    simulator = ExecutionSimulator(
        ExecutionCostConfig(
            slippage=SlippageSpec(
                model_type=SlippageModelType.BPS,
                bps=Decimal("100"),
            )
        )
    )
    order = submit(simulator)
    adjusted_close = Decimal("12.3456789")

    outcome = simulator.execute(order, bar(close=adjusted_close), snapshot())

    assert outcome.trade is not None
    assert outcome.trade.trade.price == adjusted_close * Decimal("1.01")
    assert outcome.simulated_fill is not None
    assert outcome.simulated_fill.reference_price == adjusted_close
    assert not hasattr(simulator, "adjustment_factor")
