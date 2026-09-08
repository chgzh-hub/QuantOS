"""Exact Decimal-only tests for execution-time target-percent sizing."""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from quantos.backtest import (
    BacktestPortfolioSnapshot,
    CommissionModelType,
    CommissionSpec,
    ExecutionCostConfig,
    ExecutionCostModelFactory,
    PortfolioAccounting,
    PositionSizingDecision,
    SlippageModelType,
    SlippageSpec,
    TargetPercentPositionSizer,
)
from quantos.core.enums import (
    OrderIntentType,
    OrderType,
    PositionSizingStatus,
    Side,
    Timeframe,
)
from quantos.core.models import Bar, OrderIntent, Trade
from tests.unit.data.reference_helpers import make_reference_instrument

NOW = datetime(2026, 1, 6, 21, tzinfo=timezone.utc)
ZERO = Decimal("0")


def market_bar(price: Decimal) -> Bar:
    return Bar(
        symbol="TEST_A",
        exchange="TESTEX",
        timestamp=NOW,
        open=price,
        high=price,
        low=price,
        close=price,
        volume=Decimal("1000"),
        timeframe=Timeframe.ONE_DAY,
    )


def target_intent(target: Decimal, side: Side) -> OrderIntent:
    return OrderIntent(
        strategy_id="strategy-test",
        symbol="TEST_A",
        side=side,
        order_type=OrderType.MARKET,
        intent_type=OrderIntentType.TARGET_PERCENT,
        target_percent=target,
        created_at=NOW,
    )


def portfolio(
    cash: Decimal,
    *,
    current_quantity: Decimal = ZERO,
    price: Decimal = Decimal("100"),
) -> BacktestPortfolioSnapshot:
    accounting = PortfolioAccounting(cash, "USD")
    if current_quantity > ZERO:
        accounting.apply_trade(
            Trade(
                order_id=uuid4(),
                symbol="TEST_A",
                side=Side.BUY,
                quantity=current_quantity,
                price=price,
                timestamp=NOW,
                commission=ZERO,
                strategy_id="strategy-test",
            ),
            exchange="TESTEX",
        )
    accounting.mark(market_bar(price))
    return accounting.snapshot()


def size(
    *,
    target: Decimal,
    side: Side,
    snapshot: BacktestPortfolioSnapshot,
    price: Decimal = Decimal("100"),
    lot_size: Decimal = Decimal("1"),
    costs: ExecutionCostConfig | None = None,
) -> PositionSizingDecision:
    instrument = make_reference_instrument().model_copy(
        update={"lot_size": lot_size, "currency": "USD"}
    )
    sizer = TargetPercentPositionSizer(
        ExecutionCostModelFactory.create(costs or ExecutionCostConfig.zero())
    )
    return sizer.size(
        sequence=1,
        intent=target_intent(target, side),
        instrument=instrument,
        bar=market_bar(price),
        portfolio=snapshot,
    )


def test_target_one_zero_cost_buys_ten_and_uses_all_cash() -> None:
    decision = size(
        target=Decimal("1"), side=Side.BUY, snapshot=portfolio(Decimal("1000"))
    )

    assert decision.status is PositionSizingStatus.EXECUTE
    assert decision.sized_target_quantity == Decimal("10")
    assert decision.delta_quantity == Decimal("10")
    assert decision.target_notional == Decimal("1000")


def test_one_percent_commission_reduces_ten_shares_to_nine() -> None:
    costs = ExecutionCostConfig(
        commission=CommissionSpec(
            model_type=CommissionModelType.PROPORTIONAL,
            rate=Decimal("0.01"),
        )
    )
    decision = size(
        target=Decimal("1"),
        side=Side.BUY,
        snapshot=portfolio(Decimal("1000")),
        costs=costs,
    )

    assert decision.sized_target_quantity == Decimal("9")
    assert decision.affordability_adjusted
    assert Decimal("9") * Decimal("100") * Decimal("1.01") == Decimal("909")


def test_slippage_and_commission_use_101_fill_and_buy_nine() -> None:
    costs = ExecutionCostConfig(
        commission=CommissionSpec(
            model_type=CommissionModelType.PROPORTIONAL,
            rate=Decimal("0.01"),
        ),
        slippage=SlippageSpec(
            model_type=SlippageModelType.BPS,
            bps=Decimal("100"),
        ),
    )
    decision = size(
        target=Decimal("1"),
        side=Side.BUY,
        snapshot=portfolio(Decimal("1000")),
        costs=costs,
    )

    assert decision.simulated_price == Decimal("101")
    assert decision.sized_target_quantity == Decimal("9")
    assert Decimal("9") * Decimal("101") * Decimal("1.01") == Decimal("918.09")


def test_target_half_buys_five_shares() -> None:
    decision = size(
        target=Decimal("0.5"),
        side=Side.BUY,
        snapshot=portfolio(Decimal("1000")),
    )
    assert decision.sized_target_quantity == Decimal("5")


def test_existing_three_share_position_increases_by_two() -> None:
    decision = size(
        target=Decimal("0.5"),
        side=Side.BUY,
        snapshot=portfolio(Decimal("1000"), current_quantity=Decimal("3")),
    )
    assert decision.current_quantity == Decimal("3")
    assert decision.sized_target_quantity == Decimal("5")
    assert decision.delta_quantity == Decimal("2")


def test_existing_eight_share_position_reduces_by_three() -> None:
    decision = size(
        target=Decimal("0.5"),
        side=Side.SELL,
        snapshot=portfolio(Decimal("1000"), current_quantity=Decimal("8")),
    )
    assert decision.sized_target_quantity == Decimal("5")
    assert decision.delta_quantity == Decimal("-3")


def test_target_zero_liquidates_full_position() -> None:
    decision = size(
        target=ZERO,
        side=Side.SELL,
        snapshot=portfolio(Decimal("1000"), current_quantity=Decimal("8")),
    )
    assert decision.status is PositionSizingStatus.LIQUIDATE
    assert decision.sized_target_quantity == ZERO
    assert decision.delta_quantity == Decimal("-8")


def test_exact_target_is_no_change() -> None:
    decision = size(
        target=Decimal("0.5"),
        side=Side.BUY,
        snapshot=portfolio(Decimal("1000"), current_quantity=Decimal("5")),
    )
    assert decision.status is PositionSizingStatus.NO_CHANGE
    assert decision.delta_quantity == ZERO


def test_general_lot_size_rounds_down_to_ten() -> None:
    decision = size(
        target=Decimal("1"),
        side=Side.BUY,
        snapshot=portfolio(Decimal("1050")),
        lot_size=Decimal("10"),
    )
    assert decision.sized_target_quantity == Decimal("10")


def test_insufficient_capital_for_one_lot_never_creates_negative_cash() -> None:
    decision = size(
        target=Decimal("1"), side=Side.BUY, snapshot=portfolio(Decimal("90"))
    )
    assert decision.status is PositionSizingStatus.INSUFFICIENT_CAPITAL
    assert decision.delta_quantity == ZERO
    assert decision.sized_target_quantity == ZERO


def test_full_liquidation_allows_corporate_action_fractional_residual() -> None:
    decision = size(
        target=ZERO,
        side=Side.SELL,
        snapshot=portfolio(
            Decimal("1000"), current_quantity=Decimal("2.5"), price=Decimal("100")
        ),
    )
    assert decision.status is PositionSizingStatus.LIQUIDATE
    assert decision.delta_quantity == Decimal("-2.5")
