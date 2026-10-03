"""Persistence rows for deterministic Paper market-session lifecycle."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    Date,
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


class PaperMarketSessionORM(Base):
    __tablename__ = "paper_market_sessions"
    __table_args__ = (
        UniqueConstraint("session_hash", name="uq_paper_market_session_hash"),
        UniqueConstraint(
            "venue_session_id",
            "instrument_id",
            "session_date",
            "lifecycle_policy_hash",
            name="uq_paper_market_session_semantic",
        ),
    )

    market_session_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    venue_session_id: Mapped[UUID] = mapped_column(
        ForeignKey("paper_venue_sessions.session_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    instrument_id: Mapped[str] = mapped_column(String(128), nullable=False)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    exchange: Mapped[str] = mapped_column(String(64), nullable=False)
    session_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    status_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    lifecycle_policy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    market_authority_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scheduled_close_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_transition_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    session_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    session_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PaperMarketSessionEventORM(Base):
    __tablename__ = "paper_market_session_events"
    __table_args__ = (
        UniqueConstraint(
            "market_session_id",
            "sequence",
            name="uq_paper_market_session_event_sequence",
        ),
        UniqueConstraint("event_hash", name="uq_paper_market_session_event_hash"),
    )

    event_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    market_session_id: Mapped[UUID] = mapped_column(
        ForeignKey("paper_market_sessions.market_session_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    previous_status: Mapped[str] = mapped_column(String(32), nullable=False)
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(96), nullable=False)
    effective_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
