"""Durable M4-03 broker submission records, events, and links."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from quantos.db.base import Base


class OrderSubmissionRecordORM(Base):
    __tablename__ = "order_submission_records"
    __table_args__ = (
        CheckConstraint(
            "send_attempts IN (0, 1)", name="ck_order_submission_send_attempts"
        ),
        UniqueConstraint("order_id", name="uq_order_submission_order"),
        UniqueConstraint("client_order_id", name="uq_order_submission_client_order"),
        UniqueConstraint("request_hash", name="uq_order_submission_request_hash"),
        Index("ix_order_submission_state", "state"),
    )
    submission_record_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    order_id: Mapped[UUID] = mapped_column(
        ForeignKey("orders.order_id", ondelete="RESTRICT"), nullable=False
    )
    client_order_id: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    adapter_identity_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    submission_policy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    broker_order_id: Mapped[str | None] = mapped_column(String(255))
    send_attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    latest_result_hash: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    record_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    request_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    record_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)


class OrderSubmissionEventORM(Base):
    __tablename__ = "order_submission_events"
    __table_args__ = (
        CheckConstraint("sequence > 0", name="ck_order_submission_event_sequence"),
        UniqueConstraint(
            "submission_record_id",
            "sequence",
            name="uq_order_submission_event_sequence",
        ),
        UniqueConstraint("event_hash", name="uq_order_submission_event_hash"),
        Index("ix_order_submission_event_order", "order_id"),
    )
    event_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    submission_record_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "order_submission_records.submission_record_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    order_id: Mapped[UUID] = mapped_column(
        ForeignKey("orders.order_id", ondelete="RESTRICT"), nullable=False
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    state_before: Mapped[str | None] = mapped_column(String(32))
    state_after: Mapped[str] = mapped_column(String(32), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    result_or_lookup_hash: Mapped[str | None] = mapped_column(String(64))
    effective_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    audit_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    audit_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class BrokerOrderLinkORM(Base):
    __tablename__ = "broker_order_links"
    __table_args__ = (
        UniqueConstraint("order_id", name="uq_broker_order_link_order"),
        UniqueConstraint("client_order_id", name="uq_broker_order_link_client_order"),
        UniqueConstraint(
            "submission_record_id", name="uq_broker_order_link_submission"
        ),
        UniqueConstraint(
            "broker_adapter_id",
            "broker_order_id",
            name="uq_broker_order_link_broker_identity",
        ),
    )
    link_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    order_id: Mapped[UUID] = mapped_column(
        ForeignKey("orders.order_id", ondelete="RESTRICT"), nullable=False
    )
    client_order_id: Mapped[str] = mapped_column(String(128), nullable=False)
    broker_adapter_id: Mapped[str] = mapped_column(String(128), nullable=False)
    broker_order_id: Mapped[str] = mapped_column(String(255), nullable=False)
    submission_record_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "order_submission_records.submission_record_id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    link_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    link_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
