"""Durable cancellation and broker/local reconciliation facts."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from quantos.db.base import Base


class OrderCancelRecordORM(Base):
    __tablename__ = "order_cancel_records"
    __table_args__ = (
        CheckConstraint("send_attempts IN (0, 1)", name="ck_cancel_send_attempts"),
        UniqueConstraint("order_id", name="uq_order_cancel_order"),
        UniqueConstraint("request_hash", name="uq_order_cancel_request"),
        UniqueConstraint("record_hash", name="uq_order_cancel_record_hash"),
    )
    cancel_record_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    order_id: Mapped[UUID] = mapped_column(
        ForeignKey("orders.order_id", ondelete="RESTRICT"), nullable=False
    )
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    client_order_id: Mapped[str | None] = mapped_column(String(128))
    broker_order_id: Mapped[str | None] = mapped_column(String(255))
    submission_record_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("order_submission_records.submission_record_id", ondelete="RESTRICT")
    )
    adapter_identity_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    send_attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    latest_result_hash: Mapped[str | None] = mapped_column(String(64))
    cancel_effective_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    record_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    request_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    record_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)


class OrderCancelEventORM(Base):
    __tablename__ = "order_cancel_events"
    __table_args__ = (
        UniqueConstraint(
            "cancel_record_id", "sequence", name="uq_cancel_event_sequence"
        ),
        UniqueConstraint("event_hash", name="uq_cancel_event_hash"),
    )
    cancel_event_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    cancel_record_id: Mapped[UUID] = mapped_column(
        ForeignKey("order_cancel_records.cancel_record_id", ondelete="RESTRICT"),
        nullable=False,
    )
    order_id: Mapped[UUID] = mapped_column(
        ForeignKey("orders.order_id", ondelete="RESTRICT"), nullable=False
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    state_before: Mapped[str | None] = mapped_column(String(32))
    state_after: Mapped[str] = mapped_column(String(32), nullable=False)
    result_or_report_hash: Mapped[str | None] = mapped_column(String(64))
    effective_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    reason_code: Mapped[str] = mapped_column(String(128), nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BrokerOrderReconciliationRecordORM(Base):
    __tablename__ = "broker_order_reconciliation_records"
    __table_args__ = (
        UniqueConstraint(
            "cancel_record_id", "sequence", name="uq_reconciliation_sequence"
        ),
        UniqueConstraint("record_hash", name="uq_reconciliation_record_hash"),
    )
    reconciliation_record_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    cancel_record_id: Mapped[UUID] = mapped_column(
        ForeignKey("order_cancel_records.cancel_record_id", ondelete="RESTRICT"),
        nullable=False,
    )
    order_id: Mapped[UUID] = mapped_column(
        ForeignKey("orders.order_id", ondelete="RESTRICT"), nullable=False
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    local_status: Mapped[str] = mapped_column(String(32), nullable=False)
    broker_state: Mapped[str] = mapped_column(String(32), nullable=False)
    outcome: Mapped[str] = mapped_column(String(64), nullable=False)
    required_action: Mapped[str] = mapped_column(String(64), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    status_report_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    record_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    record_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)


class OrderCancelAuditRecordORM(Base):
    __tablename__ = "order_cancel_audit_records"
    __table_args__ = (
        UniqueConstraint(
            "cancel_record_id", "sequence", name="uq_cancel_audit_sequence"
        ),
        UniqueConstraint("audit_hash", name="uq_cancel_audit_hash"),
    )
    audit_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    cancel_record_id: Mapped[UUID] = mapped_column(
        ForeignKey("order_cancel_records.cancel_record_id", ondelete="RESTRICT"),
        nullable=False,
    )
    order_id: Mapped[UUID] = mapped_column(
        ForeignKey("orders.order_id", ondelete="RESTRICT"), nullable=False
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    audit_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    audit_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
