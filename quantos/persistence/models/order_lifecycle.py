"""Durable M4-02 execution-to-order linkage and lifecycle events."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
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

PRECISE_NUMERIC = Numeric(38, 18)


class ExecutionOrderLinkORM(Base):
    """Application-level traceability from consumed authorization to Order."""

    __tablename__ = "execution_order_links"
    __table_args__ = (
        CheckConstraint(
            "char_length(effective_intent_hash) = 64",
            name="ck_execution_order_links_effective_intent_hash",
        ),
        CheckConstraint(
            "char_length(instruction_hash) = 64",
            name="ck_execution_order_links_instruction_hash",
        ),
        CheckConstraint(
            "char_length(factory_policy_hash) = 64",
            name="ck_execution_order_links_factory_policy_hash",
        ),
        CheckConstraint(
            "char_length(initial_order_hash) = 64",
            name="ck_execution_order_links_initial_order_hash",
        ),
        CheckConstraint(
            "char_length(link_hash) = 64",
            name="ck_execution_order_links_link_hash",
        ),
        UniqueConstraint("order_id", name="uq_execution_order_links_order"),
        UniqueConstraint(
            "execution_attempt_id", name="uq_execution_order_links_attempt"
        ),
        UniqueConstraint(
            "execution_request_id", name="uq_execution_order_links_request"
        ),
        UniqueConstraint("authorization_id", name="uq_execution_order_links_auth"),
        UniqueConstraint("link_hash", name="uq_execution_order_links_hash"),
        Index("ix_execution_order_links_authorization", "authorization_id"),
    )

    link_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    order_id: Mapped[UUID] = mapped_column(
        ForeignKey("orders.order_id", ondelete="RESTRICT"), nullable=False
    )
    execution_attempt_id: Mapped[UUID] = mapped_column(
        ForeignKey("execution_attempts.execution_attempt_id", ondelete="RESTRICT"),
        nullable=False,
    )
    execution_request_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    authorization_id: Mapped[UUID] = mapped_column(
        ForeignKey("risk_authorizations.authorization_id", ondelete="RESTRICT"),
        nullable=False,
    )
    effective_intent_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    instruction_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    factory_policy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    initial_order_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    link_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    link_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    instruction_payload: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False
    )
    factory_policy_payload: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False
    )
    initial_order_payload: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class OrderLifecycleEventORM(Base):
    """Append-only order lifecycle history."""

    __tablename__ = "order_lifecycle_events"
    __table_args__ = (
        CheckConstraint("sequence > 0", name="ck_order_lifecycle_sequence"),
        CheckConstraint(
            "filled_quantity_before >= 0", name="ck_order_lifecycle_before_fill"
        ),
        CheckConstraint(
            "filled_quantity_after >= 0", name="ck_order_lifecycle_after_fill"
        ),
        CheckConstraint(
            "char_length(traceability_link_hash) = 64",
            name="ck_order_lifecycle_traceability_link_hash",
        ),
        CheckConstraint(
            "char_length(factory_policy_hash) = 64",
            name="ck_order_lifecycle_factory_policy_hash",
        ),
        CheckConstraint(
            "command_hash IS NULL OR char_length(command_hash) = 64",
            name="ck_order_lifecycle_command_hash",
        ),
        CheckConstraint(
            "char_length(event_hash) = 64",
            name="ck_order_lifecycle_event_hash",
        ),
        UniqueConstraint(
            "order_id", "sequence", name="uq_order_lifecycle_order_sequence"
        ),
        UniqueConstraint(
            "order_id", "event_identity", name="uq_order_lifecycle_order_identity"
        ),
        UniqueConstraint("event_hash", name="uq_order_lifecycle_event_hash"),
        Index("ix_order_lifecycle_attempt", "execution_attempt_id"),
        Index("ix_order_lifecycle_order", "order_id"),
    )

    event_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    event_identity: Mapped[str] = mapped_column(String(255), nullable=False)
    order_id: Mapped[UUID] = mapped_column(
        ForeignKey("orders.order_id", ondelete="RESTRICT"), nullable=False
    )
    execution_attempt_id: Mapped[UUID] = mapped_column(
        ForeignKey("execution_attempts.execution_attempt_id", ondelete="RESTRICT"),
        nullable=False,
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String(32))
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    filled_quantity_before: Mapped[Decimal] = mapped_column(
        PRECISE_NUMERIC, nullable=False
    )
    filled_quantity_after: Mapped[Decimal] = mapped_column(
        PRECISE_NUMERIC, nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(128), nullable=False)
    effective_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    traceability_link_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    factory_policy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    command_hash: Mapped[str | None] = mapped_column(String(64))
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    command_payload: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
