"""SQLAlchemy mappings kept separate from immutable domain models."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from quantos.db.base import Base

PRECISE_NUMERIC = Numeric(38, 18)


class InstrumentORM(Base):
    """Persistence representation of an Instrument."""

    __tablename__ = "instruments"
    __table_args__ = (
        UniqueConstraint("symbol", "exchange", name="uq_instruments_symbol_exchange"),
        CheckConstraint("lot_size > 0", name="ck_instruments_lot_size_positive"),
        CheckConstraint("tick_size > 0", name="ck_instruments_tick_size_positive"),
    )

    instrument_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    exchange: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    lot_size: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)
    tick_size: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)
    listing_date: Mapped[date | None] = mapped_column(Date)
    delisting_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SignalORM(Base):
    """Persistence representation of a Signal."""

    __tablename__ = "signals"
    __table_args__ = (
        Index("ix_signals_strategy_id", "strategy_id"),
        Index("ix_signals_symbol", "symbol"),
        Index("ix_signals_timestamp", "timestamp"),
    )

    signal_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    strategy_id: Mapped[str] = mapped_column(String(128), nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(64), nullable=False)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    signal_type: Mapped[str] = mapped_column(String(32), nullable=False)
    value: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)
    reason: Mapped[str] = mapped_column(String(1024), nullable=False)


class OrderIntentORM(Base):
    """Persistence representation of an OrderIntent."""

    __tablename__ = "order_intents"
    __table_args__ = (
        CheckConstraint("quantity IS NULL OR quantity > 0", name="ck_intent_quantity"),
        CheckConstraint(
            "target_quantity IS NULL OR target_quantity >= 0",
            name="ck_intent_target_quantity",
        ),
        CheckConstraint(
            "target_percent IS NULL OR (target_percent >= 0 AND target_percent <= 1)",
            name="ck_intent_target_percent",
        ),
        CheckConstraint(
            "limit_price IS NULL OR limit_price > 0", name="ck_intent_limit_price"
        ),
        CheckConstraint(
            "(intent_type = 'quantity' AND quantity IS NOT NULL "
            "AND target_quantity IS NULL AND target_percent IS NULL) OR "
            "(intent_type = 'target_position' AND quantity IS NULL "
            "AND target_quantity IS NOT NULL AND target_percent IS NULL) OR "
            "(intent_type = 'target_percent' AND quantity IS NULL "
            "AND target_quantity IS NULL AND target_percent IS NOT NULL)",
            name="ck_intent_matching_value",
        ),
        CheckConstraint(
            "order_type <> 'limit' OR limit_price IS NOT NULL",
            name="ck_intent_limit_requires_price",
        ),
        Index("ix_order_intents_strategy_id", "strategy_id"),
        Index("ix_order_intents_symbol", "symbol"),
    )

    order_intent_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    strategy_id: Mapped[str] = mapped_column(String(128), nullable=False)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    side: Mapped[str] = mapped_column(String(16), nullable=False)
    order_type: Mapped[str] = mapped_column(String(16), nullable=False)
    intent_type: Mapped[str] = mapped_column(String(32), nullable=False)
    quantity: Mapped[Decimal | None] = mapped_column(PRECISE_NUMERIC)
    target_quantity: Mapped[Decimal | None] = mapped_column(PRECISE_NUMERIC)
    target_percent: Mapped[Decimal | None] = mapped_column(PRECISE_NUMERIC)
    limit_price: Mapped[Decimal | None] = mapped_column(PRECISE_NUMERIC)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class RiskDecisionORM(Base):
    """Persistence representation of an auditable RiskDecision."""

    __tablename__ = "risk_decisions"
    __table_args__ = (
        CheckConstraint(
            "modified_quantity IS NULL OR modified_quantity > 0",
            name="ck_risk_modified_quantity",
        ),
        CheckConstraint(
            "modified_target_quantity IS NULL OR modified_target_quantity >= 0",
            name="ck_risk_modified_target_quantity",
        ),
        CheckConstraint(
            "modified_target_percent IS NULL OR "
            "(modified_target_percent >= 0 AND modified_target_percent <= 1)",
            name="ck_risk_modified_target_percent",
        ),
        CheckConstraint(
            "modified_limit_price IS NULL OR modified_limit_price > 0",
            name="ck_risk_modified_limit_price",
        ),
        Index("ix_risk_decisions_order_intent_id", "order_intent_id"),
    )

    risk_decision_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    order_intent_id: Mapped[UUID] = mapped_column(
        ForeignKey("order_intents.order_intent_id", ondelete="RESTRICT"), nullable=False
    )
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(1024), nullable=False)
    modified_quantity: Mapped[Decimal | None] = mapped_column(PRECISE_NUMERIC)
    modified_target_quantity: Mapped[Decimal | None] = mapped_column(PRECISE_NUMERIC)
    modified_target_percent: Mapped[Decimal | None] = mapped_column(PRECISE_NUMERIC)
    modified_limit_price: Mapped[Decimal | None] = mapped_column(PRECISE_NUMERIC)


class OrderORM(Base):
    """Persistence representation of an Order fact."""

    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_orders_quantity_positive"),
        CheckConstraint("filled_quantity >= 0", name="ck_orders_filled_nonnegative"),
        CheckConstraint(
            "filled_quantity <= quantity", name="ck_orders_filled_not_over_quantity"
        ),
        CheckConstraint(
            "limit_price IS NULL OR limit_price > 0", name="ck_orders_limit_price"
        ),
        CheckConstraint(
            "order_type <> 'limit' OR limit_price IS NOT NULL",
            name="ck_orders_limit_requires_price",
        ),
        Index("ix_orders_strategy_id", "strategy_id"),
        Index("ix_orders_symbol", "symbol"),
        Index("ix_orders_status", "status"),
        Index("ix_orders_created_at", "created_at"),
    )

    order_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    order_intent_id: Mapped[UUID] = mapped_column(
        ForeignKey("order_intents.order_intent_id", ondelete="RESTRICT"), nullable=False
    )
    strategy_id: Mapped[str] = mapped_column(String(128), nullable=False)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    side: Mapped[str] = mapped_column(String(16), nullable=False)
    order_type: Mapped[str] = mapped_column(String(16), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)
    filled_quantity: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    limit_price: Mapped[Decimal | None] = mapped_column(PRECISE_NUMERIC)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class TradeORM(Base):
    """Persistence representation of an executed Trade fact."""

    __tablename__ = "trades"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_trades_quantity_positive"),
        CheckConstraint("price > 0", name="ck_trades_price_positive"),
        CheckConstraint("commission >= 0", name="ck_trades_commission_nonnegative"),
        Index("ix_trades_order_id", "order_id"),
        Index("ix_trades_symbol", "symbol"),
        Index("ix_trades_timestamp", "timestamp"),
    )

    trade_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    order_id: Mapped[UUID] = mapped_column(
        ForeignKey("orders.order_id", ondelete="RESTRICT"), nullable=False
    )
    strategy_id: Mapped[str | None] = mapped_column(String(128))
    symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    side: Mapped[str] = mapped_column(String(16), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)
    price: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    commission: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)


class PositionORM(Base):
    """Latest position state for one portfolio, symbol, and side."""

    __tablename__ = "positions"
    __table_args__ = (
        UniqueConstraint(
            "portfolio_id",
            "symbol",
            "position_side",
            name="uq_positions_portfolio_symbol_side",
        ),
        CheckConstraint("average_price >= 0", name="ck_positions_average_price"),
        CheckConstraint("market_price >= 0", name="ck_positions_market_price"),
        CheckConstraint(
            "(position_side <> 'long' OR quantity >= 0) AND "
            "(position_side <> 'short' OR quantity <= 0)",
            name="ck_positions_quantity_side",
        ),
        Index("ix_positions_portfolio_id", "portfolio_id"),
    )

    position_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    portfolio_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    position_side: Mapped[str] = mapped_column(String(16), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)
    average_price: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)
    market_price: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)
    unrealized_pnl: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)
    realized_pnl: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class PortfolioSnapshotORM(Base):
    """Persistence representation of portfolio summary values only."""

    __tablename__ = "portfolio_snapshots"
    __table_args__ = (
        Index(
            "ix_portfolio_snapshots_portfolio_timestamp",
            "portfolio_id",
            "timestamp",
        ),
    )

    portfolio_snapshot_id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid4
    )
    portfolio_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cash: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)
    market_value: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)
    total_equity: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)
    unrealized_pnl: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)
    realized_pnl: Mapped[Decimal] = mapped_column(PRECISE_NUMERIC, nullable=False)


class AuditRecordORM(Base):
    """Append-only persistence representation of an explicit audit fact."""

    __tablename__ = "audit_records"
    __table_args__ = (
        CheckConstraint("source <> ''", name="ck_audit_records_source_nonempty"),
        CheckConstraint(
            "entity_id <> ''", name="ck_audit_records_entity_id_nonempty"
        ),
        Index("ix_audit_records_correlation_id", "correlation_id"),
        Index(
            "ix_audit_records_entity_type_entity_id", "entity_type", "entity_id"
        ),
        Index("ix_audit_records_timestamp", "timestamp"),
        Index("ix_audit_records_source", "source"),
    )

    audit_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    correlation_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(128), nullable=False)
    message: Mapped[str] = mapped_column(String(2048), nullable=False)
    metadata_: Mapped[dict[str, str | int | bool | None]] = mapped_column(
        "metadata", JSONB, nullable=False
    )


class SystemStateRecordORM(Base):
    """Persistence representation of one historical component state."""

    __tablename__ = "system_state_records"
    __table_args__ = (
        CheckConstraint(
            "component <> ''", name="ck_system_state_records_component_nonempty"
        ),
        Index("ix_system_state_records_component", "component"),
        Index("ix_system_state_records_state", "state"),
        Index("ix_system_state_records_timestamp", "timestamp"),
        Index("ix_system_state_records_correlation_id", "correlation_id"),
    )

    state_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    component: Mapped[str] = mapped_column(String(128), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    correlation_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(1024))


class IdempotencyKeyORM(Base):
    """Persistent scoped claim used for atomic cross-process idempotency."""

    __tablename__ = "idempotency_keys"
    __table_args__ = (
        CheckConstraint("scope <> ''", name="ck_idempotency_keys_scope_nonempty"),
        CheckConstraint("key <> ''", name="ck_idempotency_keys_key_nonempty"),
        CheckConstraint(
            "expires_at > created_at", name="ck_idempotency_keys_expiry_order"
        ),
        Index("ix_idempotency_keys_expires_at", "expires_at"),
        Index("ix_idempotency_keys_correlation_id", "correlation_id"),
    )

    scope: Mapped[str] = mapped_column(String(128), primary_key=True)
    key: Mapped[str] = mapped_column(String(255), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    correlation_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)


class StrategyORM(Base):
    """Persistence representation of stable strategy metadata."""

    __tablename__ = "strategies"
    __table_args__ = (
        UniqueConstraint("strategy_code", name="uq_strategies_strategy_code"),
        CheckConstraint(
            "strategy_code <> ''", name="ck_strategies_strategy_code_nonempty"
        ),
        Index("ix_strategies_strategy_code", "strategy_code"),
        Index("ix_strategies_created_at", "created_at"),
    )

    strategy_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    strategy_code: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(String(2048))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class StrategyVersionORM(Base):
    """Persistence representation of immutable version provenance and status."""

    __tablename__ = "strategy_versions"
    __table_args__ = (
        UniqueConstraint(
            "strategy_id", "version", name="uq_strategy_versions_strategy_version"
        ),
        CheckConstraint(
            "spec_hash IS NULL OR char_length(spec_hash) = 64",
            name="ck_strategy_versions_spec_hash_length",
        ),
        CheckConstraint(
            "code_hash IS NULL OR char_length(code_hash) = 64",
            name="ck_strategy_versions_code_hash_length",
        ),
        CheckConstraint(
            "git_commit IS NULL OR char_length(git_commit) = 40",
            name="ck_strategy_versions_git_commit_length",
        ),
        CheckConstraint(
            "(approved_at IS NULL AND approved_by IS NULL) OR "
            "(approved_at IS NOT NULL AND approved_by IS NOT NULL)",
            name="ck_strategy_versions_approval_pair",
        ),
        CheckConstraint(
            "status <> 'approved' OR approved_at IS NOT NULL",
            name="ck_strategy_versions_approved_has_actor_time",
        ),
        Index("ix_strategy_versions_strategy_id", "strategy_id"),
        Index("ix_strategy_versions_status", "status"),
        Index("ix_strategy_versions_created_at", "created_at"),
    )

    strategy_version_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    strategy_id: Mapped[UUID] = mapped_column(
        ForeignKey("strategies.strategy_id", ondelete="RESTRICT"), nullable=False
    )
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    spec_hash: Mapped[str | None] = mapped_column(String(64))
    code_hash: Mapped[str | None] = mapped_column(String(64))
    git_commit: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[str | None] = mapped_column(String(255))
    notes: Mapped[str | None] = mapped_column(String(2048))


class StrategySpecificationORM(Base):
    """Typed specification serialized only at the persistence boundary."""

    __tablename__ = "strategy_specifications"
    __table_args__ = (
        UniqueConstraint(
            "strategy_version_id",
            name="uq_strategy_specifications_strategy_version_id",
        ),
        CheckConstraint(
            "char_length(specification_hash) = 64",
            name="ck_strategy_specifications_hash_length",
        ),
        Index(
            "ix_strategy_specifications_strategy_version_id",
            "strategy_version_id",
        ),
        Index("ix_strategy_specifications_created_at", "created_at"),
    )

    specification_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    strategy_version_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "strategy_versions.strategy_version_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    specification: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    specification_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class StrategyApprovalRecordORM(Base):
    """Append-only persistence representation of a governance action."""

    __tablename__ = "strategy_approval_records"
    __table_args__ = (
        CheckConstraint(
            "actor <> ''", name="ck_strategy_approval_records_actor_nonempty"
        ),
        CheckConstraint(
            "NOT (action IN ('approve', 'resume') AND "
            "lower(actor) IN ('codex', 'ai', 'system', 'automation'))",
            name="ck_strategy_approval_records_human_approval",
        ),
        Index(
            "ix_strategy_approval_records_strategy_version_id",
            "strategy_version_id",
        ),
        Index("ix_strategy_approval_records_timestamp", "timestamp"),
        Index("ix_strategy_approval_records_correlation_id", "correlation_id"),
    )

    approval_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    strategy_version_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "strategy_versions.strategy_version_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    actor: Mapped[str] = mapped_column(String(255), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(2048), nullable=False)
    correlation_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
