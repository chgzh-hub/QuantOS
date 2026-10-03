"""Durable simulated paper-venue persistence tables."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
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


class PaperVenueSessionORM(Base):
    __tablename__ = "paper_venue_sessions"
    __table_args__ = (
        UniqueConstraint("session_hash", name="uq_paper_venue_session_hash"),
    )

    session_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    venue_identity_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    paper_account_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    execution_policy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    execution_model_set_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    market_data_authority_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    randomness_policy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    session_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    session_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PaperVenueOrderORM(Base):
    __tablename__ = "paper_venue_orders"
    __table_args__ = (
        UniqueConstraint(
            "session_id", "client_order_id", name="uq_paper_venue_session_client"
        ),
        UniqueConstraint("order_hash", name="uq_paper_venue_order_hash"),
    )

    venue_order_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("paper_venue_sessions.session_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    client_order_id: Mapped[str] = mapped_column(String(128), nullable=False)
    local_order_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    filled_quantity: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    accepted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    order_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    order_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PaperVenueFillORM(Base):
    __tablename__ = "paper_venue_fills"
    __table_args__ = (
        UniqueConstraint(
            "venue_order_id", "sequence", name="uq_paper_venue_fill_sequence"
        ),
        UniqueConstraint("broker_fill_id", name="uq_paper_venue_broker_fill"),
        UniqueConstraint("fill_hash", name="uq_paper_venue_fill_hash"),
    )

    paper_fill_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    broker_fill_id: Mapped[str] = mapped_column(String(128), nullable=False)
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("paper_venue_sessions.session_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    venue_order_id: Mapped[str] = mapped_column(
        ForeignKey("paper_venue_orders.venue_order_id", ondelete="RESTRICT"),
        nullable=False,
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    fill_quantity: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    fill_price: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    commission: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    execution_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    market_context_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    model_provenance_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    fill_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    fill_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PaperVenueEventORM(Base):
    __tablename__ = "paper_venue_events"
    __table_args__ = (
        UniqueConstraint(
            "session_id", "sequence", name="uq_paper_venue_event_sequence"
        ),
        UniqueConstraint("event_hash", name="uq_paper_venue_event_hash"),
    )

    event_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("paper_venue_sessions.session_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    venue_order_id: Mapped[str | None] = mapped_column(
        ForeignKey("paper_venue_orders.venue_order_id", ondelete="RESTRICT")
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    before_status: Mapped[str | None] = mapped_column(String(32))
    after_status: Mapped[str] = mapped_column(String(32), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    effective_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
