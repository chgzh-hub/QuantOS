"""Durable broker fill, Trade linkage, processing, and audit facts."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from quantos.db.base import Base

PRECISE = Numeric(38, 18)


class BrokerFillEventORM(Base):
    __tablename__ = "broker_fill_events"
    __table_args__ = (
        CheckConstraint("fill_quantity > 0", name="ck_broker_fill_quantity_positive"),
        CheckConstraint("fill_price > 0", name="ck_broker_fill_price_positive"),
        CheckConstraint(
            "commission >= 0", name="ck_broker_fill_commission_nonnegative"
        ),
        UniqueConstraint("fill_identity_hash", name="uq_broker_fill_identity"),
        UniqueConstraint("event_hash", name="uq_broker_fill_event_hash"),
        UniqueConstraint(
            "adapter_identity_hash",
            "broker_order_id",
            "broker_fill_id",
            name="uq_broker_fill_broker_identity",
        ),
    )
    fill_event_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    fill_identity_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    adapter_identity_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    client_order_id: Mapped[str] = mapped_column(String(128), nullable=False)
    broker_order_id: Mapped[str] = mapped_column(String(255), nullable=False)
    broker_fill_id: Mapped[str] = mapped_column(String(255), nullable=False)
    order_id: Mapped[UUID] = mapped_column(
        ForeignKey("orders.order_id", ondelete="RESTRICT"), nullable=False
    )
    symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    side: Mapped[str] = mapped_column(String(16), nullable=False)
    fill_quantity: Mapped[Decimal] = mapped_column(PRECISE, nullable=False)
    fill_price: Mapped[Decimal] = mapped_column(PRECISE, nullable=False)
    commission: Mapped[Decimal] = mapped_column(PRECISE, nullable=False)
    fill_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    broker_sequence: Mapped[int | None] = mapped_column(Integer)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TradeExecutionLinkORM(Base):
    __tablename__ = "trade_execution_links"
    __table_args__ = (
        UniqueConstraint("trade_id", name="uq_trade_execution_link_trade"),
        UniqueConstraint("fill_event_id", name="uq_trade_execution_link_fill"),
        UniqueConstraint(
            "fill_identity_hash", name="uq_trade_execution_link_fill_identity"
        ),
        UniqueConstraint("link_hash", name="uq_trade_execution_link_hash"),
    )
    link_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    trade_id: Mapped[UUID] = mapped_column(
        ForeignKey("trades.trade_id", ondelete="RESTRICT"), nullable=False
    )
    fill_event_id: Mapped[UUID] = mapped_column(
        ForeignKey("broker_fill_events.fill_event_id", ondelete="RESTRICT"),
        nullable=False,
    )
    fill_identity_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    broker_fill_id: Mapped[str] = mapped_column(String(255), nullable=False)
    broker_order_id: Mapped[str] = mapped_column(String(255), nullable=False)
    client_order_id: Mapped[str] = mapped_column(String(128), nullable=False)
    order_id: Mapped[UUID] = mapped_column(
        ForeignKey("orders.order_id", ondelete="RESTRICT"), nullable=False
    )
    execution_attempt_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    execution_request_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    authorization_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    link_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    link_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class FillProcessingRecordORM(Base):
    __tablename__ = "fill_processing_records"
    __table_args__ = (
        UniqueConstraint("fill_event_id", name="uq_fill_processing_fill"),
        UniqueConstraint("fill_identity_hash", name="uq_fill_processing_identity"),
        UniqueConstraint("trade_id", name="uq_fill_processing_trade"),
        UniqueConstraint("record_hash", name="uq_fill_processing_record_hash"),
    )
    processing_record_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    fill_event_id: Mapped[UUID] = mapped_column(
        ForeignKey("broker_fill_events.fill_event_id", ondelete="RESTRICT"),
        nullable=False,
    )
    fill_identity_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    trade_id: Mapped[UUID] = mapped_column(
        ForeignKey("trades.trade_id", ondelete="RESTRICT"), nullable=False
    )
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    lifecycle_event_identity: Mapped[str] = mapped_column(String(255), nullable=False)
    accounting_transition_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "portfolio_accounting_transitions.transition_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    accounting_transition_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    result_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    record_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    record_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    result_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)


class FillExecutionAuditRecordORM(Base):
    __tablename__ = "fill_execution_audit_records"
    __table_args__ = (
        UniqueConstraint("fill_event_id", name="uq_fill_execution_audit_fill"),
        UniqueConstraint("trade_id", name="uq_fill_execution_audit_trade"),
        UniqueConstraint("audit_hash", name="uq_fill_execution_audit_hash"),
    )
    audit_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    fill_event_id: Mapped[UUID] = mapped_column(
        ForeignKey("broker_fill_events.fill_event_id", ondelete="RESTRICT"),
        nullable=False,
    )
    trade_id: Mapped[UUID] = mapped_column(
        ForeignKey("trades.trade_id", ondelete="RESTRICT"), nullable=False
    )
    fill_identity_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    adapter_identity_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    order_id: Mapped[UUID] = mapped_column(
        ForeignKey("orders.order_id", ondelete="RESTRICT"), nullable=False
    )
    submission_record_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "order_submission_records.submission_record_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    lifecycle_event_identity: Mapped[str] = mapped_column(String(255), nullable=False)
    accounting_transition_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "portfolio_accounting_transitions.transition_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    processing_result_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    audit_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    audit_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
