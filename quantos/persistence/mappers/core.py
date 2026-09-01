"""Explicit conversion between immutable domain objects and ORM rows."""

from typing import cast
from uuid import UUID, uuid4

from quantos.core.enums import (
    AssetType,
    AuditAction,
    AuditEntityType,
    OrderIntentType,
    OrderStatus,
    OrderType,
    PositionSide,
    RiskDecisionType,
    Side,
    SignalType,
    StrategyApprovalAction,
    StrategyStatus,
    SystemStateType,
)
from quantos.core.models import (
    AuditRecord,
    IdempotencyKey,
    Instrument,
    Order,
    OrderIntent,
    PortfolioSnapshot,
    Position,
    RiskDecision,
    Signal,
    Strategy,
    StrategyApprovalRecord,
    StrategySpecification,
    StrategyVersion,
    SystemStateRecord,
    Trade,
)
from quantos.core.time import utc_now
from quantos.persistence.models import (
    AuditRecordORM,
    IdempotencyKeyORM,
    InstrumentORM,
    OrderIntentORM,
    OrderORM,
    PortfolioSnapshotORM,
    PositionORM,
    RiskDecisionORM,
    SignalORM,
    StrategyApprovalRecordORM,
    StrategyORM,
    StrategySpecificationORM,
    StrategyVersionORM,
    SystemStateRecordORM,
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


def audit_record_to_orm(entity: AuditRecord) -> AuditRecordORM:
    return AuditRecordORM(
        audit_id=entity.audit_id,
        correlation_id=entity.correlation_id,
        entity_type=entity.entity_type.value,
        entity_id=entity.entity_id,
        action=entity.action.value,
        timestamp=entity.timestamp,
        source=entity.source,
        message=entity.message,
        metadata_=dict(entity.metadata),
    )


def audit_record_to_domain(row: AuditRecordORM) -> AuditRecord:
    return AuditRecord(
        audit_id=row.audit_id,
        correlation_id=row.correlation_id,
        entity_type=AuditEntityType(row.entity_type),
        entity_id=row.entity_id,
        action=AuditAction(row.action),
        timestamp=row.timestamp,
        source=row.source,
        message=row.message,
        metadata=dict(row.metadata_),
    )


def system_state_record_to_orm(entity: SystemStateRecord) -> SystemStateRecordORM:
    return SystemStateRecordORM(
        state_id=entity.state_id,
        component=entity.component,
        state=entity.state.value,
        timestamp=entity.timestamp,
        correlation_id=entity.correlation_id,
        reason=entity.reason,
    )


def system_state_record_to_domain(
    row: SystemStateRecordORM,
) -> SystemStateRecord:
    return SystemStateRecord(
        state_id=row.state_id,
        component=row.component,
        state=SystemStateType(row.state),
        timestamp=row.timestamp,
        correlation_id=row.correlation_id,
        reason=row.reason,
    )


def idempotency_key_to_orm(entity: IdempotencyKey) -> IdempotencyKeyORM:
    return IdempotencyKeyORM(
        key=entity.key,
        scope=entity.scope,
        created_at=entity.created_at,
        expires_at=entity.expires_at,
        correlation_id=entity.correlation_id,
    )


def idempotency_key_to_domain(row: IdempotencyKeyORM) -> IdempotencyKey:
    return IdempotencyKey(
        key=row.key,
        scope=row.scope,
        created_at=row.created_at,
        expires_at=row.expires_at,
        correlation_id=row.correlation_id,
    )


def strategy_to_orm(entity: Strategy) -> StrategyORM:
    return StrategyORM(
        strategy_id=entity.strategy_id,
        strategy_code=entity.strategy_code,
        name=entity.name,
        description=entity.description,
        created_at=entity.created_at,
    )


def strategy_to_domain(row: StrategyORM) -> Strategy:
    return Strategy(
        strategy_id=row.strategy_id,
        strategy_code=row.strategy_code,
        name=row.name,
        description=row.description,
        created_at=row.created_at,
    )


def strategy_version_to_orm(entity: StrategyVersion) -> StrategyVersionORM:
    return StrategyVersionORM(
        strategy_version_id=entity.strategy_version_id,
        strategy_id=entity.strategy_id,
        version=entity.version,
        status=entity.status.value,
        spec_hash=entity.spec_hash,
        code_hash=entity.code_hash,
        git_commit=entity.git_commit,
        created_at=entity.created_at,
        approved_at=entity.approved_at,
        approved_by=entity.approved_by,
        notes=entity.notes,
    )


def strategy_version_to_domain(row: StrategyVersionORM) -> StrategyVersion:
    return StrategyVersion(
        strategy_version_id=row.strategy_version_id,
        strategy_id=row.strategy_id,
        version=row.version,
        status=StrategyStatus(row.status),
        spec_hash=row.spec_hash,
        code_hash=row.code_hash,
        git_commit=row.git_commit,
        created_at=row.created_at,
        approved_at=row.approved_at,
        approved_by=row.approved_by,
        notes=row.notes,
    )


def strategy_specification_to_orm(
    entity: StrategySpecification,
    strategy_version_id: UUID,
    specification_hash: str,
) -> StrategySpecificationORM:
    serialized = cast(dict[str, object], entity.model_dump(mode="json"))
    return StrategySpecificationORM(
        specification_id=entity.specification_id,
        strategy_version_id=strategy_version_id,
        specification=serialized,
        specification_hash=specification_hash,
        created_at=entity.created_at,
    )


def strategy_specification_to_domain(
    row: StrategySpecificationORM,
) -> StrategySpecification:
    return StrategySpecification.model_validate(row.specification)


def strategy_approval_record_to_orm(
    entity: StrategyApprovalRecord,
) -> StrategyApprovalRecordORM:
    return StrategyApprovalRecordORM(
        approval_id=entity.approval_id,
        strategy_version_id=entity.strategy_version_id,
        action=entity.action.value,
        actor=entity.actor,
        timestamp=entity.timestamp,
        reason=entity.reason,
        correlation_id=entity.correlation_id,
    )


def strategy_approval_record_to_domain(
    row: StrategyApprovalRecordORM,
) -> StrategyApprovalRecord:
    return StrategyApprovalRecord(
        approval_id=row.approval_id,
        strategy_version_id=row.strategy_version_id,
        action=StrategyApprovalAction(row.action),
        actor=row.actor,
        timestamp=row.timestamp,
        reason=row.reason,
        correlation_id=row.correlation_id,
    )
