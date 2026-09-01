"""Round-trip tests for domain and ORM mapper functions."""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from quantos.core.enums import (
    AssetType,
    OrderIntentType,
    OrderStatus,
    OrderType,
    PositionSide,
    RiskDecisionType,
    Side,
    SignalType,
)
from quantos.core.models import (
    Instrument,
    Order,
    OrderIntent,
    PortfolioSnapshot,
    Position,
    RiskDecision,
    Signal,
    Trade,
)
from quantos.persistence.mappers import (
    instrument_to_domain,
    instrument_to_orm,
    order_intent_to_domain,
    order_intent_to_orm,
    order_to_domain,
    order_to_orm,
    portfolio_snapshot_to_domain,
    portfolio_snapshot_to_orm,
    position_to_domain,
    position_to_orm,
    risk_decision_to_domain,
    risk_decision_to_orm,
    signal_to_domain,
    signal_to_orm,
    trade_to_domain,
    trade_to_orm,
)

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_instrument_mapper_round_trip() -> None:
    entity = Instrument(
        symbol="AAPL",
        exchange="NASDAQ",
        name="Apple Inc.",
        asset_type=AssetType.STOCK,
        currency="USD",
        lot_size=Decimal("1"),
        tick_size=Decimal("0.000000000000000001"),
    )

    restored = instrument_to_domain(instrument_to_orm(entity))

    assert restored == entity


def test_signal_mapper_round_trip() -> None:
    entity = Signal(
        strategy_id="strategy",
        strategy_version="1.0.0",
        symbol="AAPL",
        timestamp=NOW,
        signal_type=SignalType.TARGET_PERCENT,
        value=Decimal("0.123456789012345678"),
        reason="test",
    )

    assert signal_to_domain(signal_to_orm(entity)) == entity


def test_order_intent_mapper_round_trip_with_optional_values() -> None:
    entity = OrderIntent(
        strategy_id="strategy",
        symbol="AAPL",
        side=Side.BUY,
        order_type=OrderType.LIMIT,
        intent_type=OrderIntentType.TARGET_PERCENT,
        target_percent=Decimal("0.1"),
        limit_price=Decimal("100.123456789012345678"),
        created_at=NOW,
    )

    assert order_intent_to_domain(order_intent_to_orm(entity)) == entity


def test_risk_decision_mapper_round_trip() -> None:
    entity = RiskDecision(
        order_intent_id=uuid4(),
        decision=RiskDecisionType.MODIFY,
        timestamp=NOW,
        reason="reduced",
        modified_target_percent=Decimal("0.05"),
    )

    assert risk_decision_to_domain(risk_decision_to_orm(entity)) == entity


def test_order_mapper_round_trip() -> None:
    entity = Order(
        order_intent_id=uuid4(),
        strategy_id="strategy",
        symbol="AAPL",
        side=Side.BUY,
        order_type=OrderType.LIMIT,
        quantity=Decimal("10"),
        filled_quantity=Decimal("0.1"),
        status=OrderStatus.PARTIALLY_FILLED,
        limit_price=Decimal("100.1"),
        created_at=NOW,
        updated_at=NOW,
    )

    assert order_to_domain(order_to_orm(entity)) == entity


def test_trade_mapper_round_trip() -> None:
    entity = Trade(
        order_id=uuid4(),
        strategy_id="strategy",
        symbol="AAPL",
        side=Side.BUY,
        quantity=Decimal("0.1"),
        price=Decimal("100.123456789012345678"),
        timestamp=NOW,
        commission=Decimal("0.000000000000000001"),
    )

    assert trade_to_domain(trade_to_orm(entity)) == entity


def test_position_mapper_round_trip_with_persistence_context() -> None:
    entity = Position(
        symbol="AAPL",
        quantity=Decimal("10"),
        average_price=Decimal("100.1"),
        market_price=Decimal("101.1"),
        unrealized_pnl=Decimal("10"),
        realized_pnl=Decimal("-1"),
        position_side=PositionSide.LONG,
    )

    assert position_to_domain(position_to_orm(entity, uuid4())) == entity


def test_portfolio_snapshot_mapper_round_trip_without_position_json() -> None:
    entity = PortfolioSnapshot(
        portfolio_id=uuid4(),
        timestamp=NOW,
        cash=Decimal("1000.1"),
        market_value=Decimal("2000.2"),
        total_equity=Decimal("3000.3"),
        unrealized_pnl=Decimal("10.1"),
        realized_pnl=Decimal("-2.1"),
        positions=(),
    )

    restored = portfolio_snapshot_to_domain(portfolio_snapshot_to_orm(entity))

    assert restored == entity
