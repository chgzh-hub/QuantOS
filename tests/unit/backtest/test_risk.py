"""BacktestRiskGate scope, type, and long-only safety tests."""

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from quantos.backtest import BacktestRiskGate, PortfolioAccounting
from quantos.core.enums import (
    BacktestRiskRejectCode,
    OrderIntentType,
    OrderType,
    RiskDecisionType,
    Side,
)
from quantos.core.models import OrderIntent, Trade
from tests.unit.backtest.helpers import make_strategy_version
from tests.unit.data.reference_helpers import make_reference_instrument

NOW = datetime(2026, 1, 5, 2, tzinfo=timezone.utc)


def intent(**changes: object) -> OrderIntent:
    version = make_strategy_version()
    values: dict[str, object] = {
        "strategy_id": str(version.strategy_id),
        "symbol": "TEST_A",
        "side": Side.BUY,
        "order_type": OrderType.MARKET,
        "intent_type": OrderIntentType.QUANTITY,
        "quantity": Decimal("1"),
        "created_at": NOW,
    }
    values.update(changes)
    return OrderIntent.model_validate(values)


def gate() -> BacktestRiskGate:
    return BacktestRiskGate(
        strategy_version=make_strategy_version(),
        instruments=(make_reference_instrument(symbol="TEST_A", exchange="TESTEX"),),
    )


def portfolio(cash: Decimal = Decimal("1000")) -> PortfolioAccounting:
    return PortfolioAccounting(cash, "CNY")


def test_valid_quantity_market_buy_passes() -> None:
    evaluation = gate().evaluate(
        intent(), timestamp=NOW, portfolio=portfolio().snapshot()
    )

    assert evaluation.decision.decision is RiskDecisionType.PASS
    assert evaluation.instrument is not None
    assert evaluation.reject_code is None


@pytest.mark.parametrize(
    "intent_type",
    [OrderIntentType.TARGET_POSITION, OrderIntentType.TARGET_PERCENT],
)
def test_target_intent_types_are_rejected(intent_type: OrderIntentType) -> None:
    value = (
        {"target_quantity": Decimal("1")}
        if intent_type is OrderIntentType.TARGET_POSITION
        else {"target_percent": Decimal("0.5")}
    )
    evaluation = gate().evaluate(
        intent(intent_type=intent_type, quantity=None, **value),
        timestamp=NOW,
        portfolio=portfolio().snapshot(),
    )

    assert evaluation.reject_code is BacktestRiskRejectCode.UNSUPPORTED_INTENT_TYPE


def test_limit_order_is_rejected() -> None:
    evaluation = gate().evaluate(
        intent(order_type=OrderType.LIMIT, limit_price=Decimal("10")),
        timestamp=NOW,
        portfolio=portfolio().snapshot(),
    )

    assert evaluation.reject_code is BacktestRiskRejectCode.UNSUPPORTED_ORDER_TYPE


def test_sell_without_position_rejects_short_creation() -> None:
    evaluation = gate().evaluate(
        intent(side=Side.SELL), timestamp=NOW, portfolio=portfolio().snapshot()
    )

    assert evaluation.reject_code is BacktestRiskRejectCode.SHORT_SELLING_NOT_ALLOWED


def test_sell_more_than_current_long_position_is_rejected() -> None:
    accounting = portfolio()
    accounting.apply_trade(
        Trade(
            order_id=intent().order_intent_id,
            symbol="TEST_A",
            side=Side.BUY,
            quantity=Decimal("2"),
            price=Decimal("10"),
            timestamp=NOW,
            commission=Decimal("0"),
        ),
        exchange="TESTEX",
    )

    evaluation = gate().evaluate(
        intent(side=Side.SELL, quantity=Decimal("3")),
        timestamp=NOW,
        portfolio=accounting.snapshot(),
    )

    assert evaluation.reject_code is BacktestRiskRejectCode.INSUFFICIENT_POSITION


def test_wrong_strategy_is_out_of_scope() -> None:
    evaluation = gate().evaluate(
        intent(strategy_id="wrong"),
        timestamp=NOW,
        portfolio=portfolio().snapshot(),
    )

    assert evaluation.reject_code is BacktestRiskRejectCode.OUT_OF_SCOPE


def test_wrong_symbol_is_out_of_scope() -> None:
    evaluation = gate().evaluate(
        intent(symbol="OTHER"), timestamp=NOW, portfolio=portfolio().snapshot()
    )

    assert evaluation.reject_code is BacktestRiskRejectCode.OUT_OF_SCOPE


def test_zero_quantity_is_rejected_fail_closed() -> None:
    invalid = OrderIntent.model_construct(
        **{**intent().model_dump(), "quantity": Decimal("0")}
    )
    evaluation = gate().evaluate(
        invalid, timestamp=NOW, portfolio=portfolio().snapshot()
    )

    assert evaluation.reject_code is BacktestRiskRejectCode.INVALID_QUANTITY


def test_zero_current_cash_is_rejected_without_future_price() -> None:
    empty = portfolio()
    empty.apply_trade(
        Trade(
            order_id=intent().order_intent_id,
            symbol="TEST_A",
            side=Side.BUY,
            quantity=Decimal("10"),
            price=Decimal("100"),
            timestamp=NOW,
            commission=Decimal("0"),
        ),
        exchange="TESTEX",
    )

    evaluation = gate().evaluate(intent(), timestamp=NOW, portfolio=empty.snapshot())

    assert evaluation.reject_code is BacktestRiskRejectCode.INSUFFICIENT_CASH


def test_risk_gate_has_no_provider_or_future_bar_dependency() -> None:
    risk_gate = gate()

    assert not hasattr(risk_gate, "data_provider")
    assert not hasattr(risk_gate, "next_bar")
    assert "price" not in risk_gate.evaluate.__annotations__
