"""Explicit conversion between immutable domain objects and ORM rows."""

from uuid import UUID, uuid4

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
from quantos.core.time import utc_now
from quantos.persistence.models import (
    InstrumentORM,
    OrderIntentORM,
    OrderORM,
    PortfolioSnapshotORM,
    PositionORM,
    RiskDecisionORM,
    SignalORM,
    TradeORM,
)


def instrument_to_orm(entity: Instrument) -> InstrumentORM:
    return InstrumentORM(
        instrument_id=entity.instrument_id,
        symbol=entity.symbol,
        exchange=entity.exchange,
        name=entity.name,
        asset_type=entity.asset_type.value,
        currency=entity.currency,
        lot_size=entity.lot_size,
        tick_size=entity.tick_size,
        listing_date=entity.listing_date,
        delisting_date=entity.delisting_date,
        created_at=utc_now(),
    )


def instrument_to_domain(row: InstrumentORM) -> Instrument:
    return Instrument(
        instrument_id=row.instrument_id,
        symbol=row.symbol,
        exchange=row.exchange,
        name=row.name,
        asset_type=AssetType(row.asset_type),
        currency=row.currency,
        lot_size=row.lot_size,
        tick_size=row.tick_size,
        listing_date=row.listing_date,
        delisting_date=row.delisting_date,
    )


def signal_to_orm(entity: Signal) -> SignalORM:
    return SignalORM(
        signal_id=entity.signal_id,
        strategy_id=entity.strategy_id,
        strategy_version=entity.strategy_version,
        symbol=entity.symbol,
        timestamp=entity.timestamp,
        signal_type=entity.signal_type.value,
        value=entity.value,
        reason=entity.reason,
    )


def signal_to_domain(row: SignalORM) -> Signal:
    return Signal(
        signal_id=row.signal_id,
        strategy_id=row.strategy_id,
        strategy_version=row.strategy_version,
        symbol=row.symbol,
        timestamp=row.timestamp,
        signal_type=SignalType(row.signal_type),
        value=row.value,
        reason=row.reason,
    )


def order_intent_to_orm(entity: OrderIntent) -> OrderIntentORM:
    return OrderIntentORM(
        order_intent_id=entity.order_intent_id,
        strategy_id=entity.strategy_id,
        symbol=entity.symbol,
        side=entity.side.value,
        order_type=entity.order_type.value,
        intent_type=entity.intent_type.value,
        quantity=entity.quantity,
        target_quantity=entity.target_quantity,
        target_percent=entity.target_percent,
        limit_price=entity.limit_price,
        created_at=entity.created_at,
    )


def order_intent_to_domain(row: OrderIntentORM) -> OrderIntent:
    return OrderIntent(
        order_intent_id=row.order_intent_id,
        strategy_id=row.strategy_id,
        symbol=row.symbol,
        side=Side(row.side),
        order_type=OrderType(row.order_type),
        intent_type=OrderIntentType(row.intent_type),
        quantity=row.quantity,
        target_quantity=row.target_quantity,
        target_percent=row.target_percent,
        limit_price=row.limit_price,
        created_at=row.created_at,
    )


def risk_decision_to_orm(entity: RiskDecision) -> RiskDecisionORM:
    return RiskDecisionORM(
        risk_decision_id=entity.risk_decision_id,
        order_intent_id=entity.order_intent_id,
        decision=entity.decision.value,
        timestamp=entity.timestamp,
        reason=entity.reason,
        modified_quantity=entity.modified_quantity,
        modified_target_quantity=entity.modified_target_quantity,
        modified_target_percent=entity.modified_target_percent,
        modified_limit_price=entity.modified_limit_price,
    )


def risk_decision_to_domain(row: RiskDecisionORM) -> RiskDecision:
    return RiskDecision(
        risk_decision_id=row.risk_decision_id,
        order_intent_id=row.order_intent_id,
        decision=RiskDecisionType(row.decision),
        timestamp=row.timestamp,
        reason=row.reason,
        modified_quantity=row.modified_quantity,
        modified_target_quantity=row.modified_target_quantity,
        modified_target_percent=row.modified_target_percent,
        modified_limit_price=row.modified_limit_price,
    )


def order_to_orm(entity: Order) -> OrderORM:
    return OrderORM(
        order_id=entity.order_id,
        order_intent_id=entity.order_intent_id,
        strategy_id=entity.strategy_id,
        symbol=entity.symbol,
        side=entity.side.value,
        order_type=entity.order_type.value,
        quantity=entity.quantity,
        filled_quantity=entity.filled_quantity,
        status=entity.status.value,
        limit_price=entity.limit_price,
        created_at=entity.created_at,
        updated_at=entity.updated_at,
    )


def order_to_domain(row: OrderORM) -> Order:
    return Order(
        order_id=row.order_id,
        order_intent_id=row.order_intent_id,
        strategy_id=row.strategy_id,
        symbol=row.symbol,
        side=Side(row.side),
        order_type=OrderType(row.order_type),
        quantity=row.quantity,
        filled_quantity=row.filled_quantity,
        status=OrderStatus(row.status),
        limit_price=row.limit_price,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def trade_to_orm(entity: Trade) -> TradeORM:
    return TradeORM(
        trade_id=entity.trade_id,
        order_id=entity.order_id,
        strategy_id=entity.strategy_id,
        symbol=entity.symbol,
        side=entity.side.value,
        quantity=entity.quantity,
        price=entity.price,
        timestamp=entity.timestamp,
        commission=entity.commission,
    )


def trade_to_domain(row: TradeORM) -> Trade:
    return Trade(
        trade_id=row.trade_id,
        order_id=row.order_id,
        strategy_id=row.strategy_id,
        symbol=row.symbol,
        side=Side(row.side),
        quantity=row.quantity,
        price=row.price,
        timestamp=row.timestamp,
        commission=row.commission,
    )


def position_to_orm(entity: Position, portfolio_id: UUID) -> PositionORM:
    return PositionORM(
        position_id=uuid4(),
        portfolio_id=portfolio_id,
        symbol=entity.symbol,
        position_side=entity.position_side.value,
        quantity=entity.quantity,
        average_price=entity.average_price,
        market_price=entity.market_price,
        unrealized_pnl=entity.unrealized_pnl,
        realized_pnl=entity.realized_pnl,
        updated_at=utc_now(),
    )


def position_to_domain(row: PositionORM) -> Position:
    return Position(
        symbol=row.symbol,
        quantity=row.quantity,
        average_price=row.average_price,
        market_price=row.market_price,
        unrealized_pnl=row.unrealized_pnl,
        realized_pnl=row.realized_pnl,
        position_side=PositionSide(row.position_side),
    )


def portfolio_snapshot_to_orm(entity: PortfolioSnapshot) -> PortfolioSnapshotORM:
    return PortfolioSnapshotORM(
        portfolio_snapshot_id=uuid4(),
        portfolio_id=entity.portfolio_id,
        timestamp=entity.timestamp,
        cash=entity.cash,
        market_value=entity.market_value,
        total_equity=entity.total_equity,
        unrealized_pnl=entity.unrealized_pnl,
        realized_pnl=entity.realized_pnl,
    )


def portfolio_snapshot_to_domain(row: PortfolioSnapshotORM) -> PortfolioSnapshot:
    return PortfolioSnapshot(
        portfolio_id=row.portfolio_id,
        timestamp=row.timestamp,
        cash=row.cash,
        market_value=row.market_value,
        total_equity=row.total_equity,
        unrealized_pnl=row.unrealized_pnl,
        realized_pnl=row.realized_pnl,
        positions=(),
    )
