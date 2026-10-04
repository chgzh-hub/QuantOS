"""Persistence rows for the durable Paper runtime event ledger."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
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


class PaperRuntimeSessionORM(Base):
    __tablename__ = "paper_runtime_sessions"
    __table_args__ = (
        UniqueConstraint("runtime_hash", name="uq_paper_runtime_session_hash"),
    )

    runtime_session_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    venue_session_id: Mapped[UUID] = mapped_column(
        ForeignKey("paper_venue_sessions.session_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    status_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    runtime_policy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    last_semantic_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    runtime_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    session_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PaperRuntimeEventORM(Base):
    __tablename__ = "paper_runtime_events"
    __table_args__ = (
        UniqueConstraint(
            "runtime_session_id",
            "sequence",
            name="uq_paper_runtime_event_sequence",
        ),
        UniqueConstraint("event_hash", name="uq_paper_runtime_event_hash"),
    )

    runtime_event_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    runtime_session_id: Mapped[UUID] = mapped_column(
        ForeignKey("paper_runtime_sessions.runtime_session_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    semantic_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    correlation_identity: Mapped[str] = mapped_column(String(256), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    processing_status: Mapped[str] = mapped_column(String(32), nullable=False)
    processing_attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    result_hash: Mapped[str | None] = mapped_column(String(64))
    event_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    record_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
