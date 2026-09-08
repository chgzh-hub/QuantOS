"""Pre-execution Risk gates for target-percent allocation intents."""

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from quantos.backtest import BacktestRiskGate, PortfolioAccounting
from quantos.core.enums import (
    OrderIntentType,
    OrderType,
    PositionSizingMode,
    RiskDecisionType,
    Side,
)
from quantos.core.models import OrderIntent
from tests.unit.backtest.helpers import make_strategy_version
from tests.unit.data.reference_helpers import make_reference_instrument

NOW = datetime(2026, 1, 5, 2, tzinfo=timezone.utc)


def intent(target: Decimal, *, side: Side = Side.BUY) -> OrderIntent:
    version = make_strategy_version()
    return OrderIntent(
        strategy_id=str(version.strategy_id),
        symbol="TEST_A",
        side=side,
        order_type=OrderType.MARKET,
        intent_type=OrderIntentType.TARGET_PERCENT,
        target_percent=target,
        created_at=NOW,
    )


def gate(mode: PositionSizingMode | None) -> BacktestRiskGate:
    return BacktestRiskGate(
        strategy_version=make_strategy_version(),
        instruments=(make_reference_instrument(),),
        position_sizing_mode=mode,
    )


def test_target_percent_passes_pre_execution_risk_only_in_explicit_mode() -> None:
    portfolio = PortfolioAccounting(Decimal("1000"), "CNY").snapshot()
    accepted = gate(PositionSizingMode.TARGET_PERCENT).evaluate(
        intent(Decimal("1")), timestamp=NOW, portfolio=portfolio
    )
    legacy = gate(None).evaluate(
        intent(Decimal("1")), timestamp=NOW, portfolio=portfolio
    )

    assert accepted.decision.decision is RiskDecisionType.PASS
    assert accepted.instrument is not None
    assert legacy.decision.decision is RiskDecisionType.REJECT
    assert legacy.decision.reason == "UNSUPPORTED_INTENT_TYPE"


@pytest.mark.parametrize("target", (Decimal("-0.01"), Decimal("1.01")))
def test_target_range_fails_closed_in_domain(target: Decimal) -> None:
    with pytest.raises(ValidationError):
        intent(target)


def test_exact_cash_is_deferred_to_execution_time_sizer() -> None:
    portfolio = PortfolioAccounting(Decimal("0.01"), "CNY").snapshot()
    evaluation = gate(PositionSizingMode.TARGET_PERCENT).evaluate(
        intent(Decimal("1")), timestamp=NOW, portfolio=portfolio
    )
    assert evaluation.decision.decision is RiskDecisionType.PASS
