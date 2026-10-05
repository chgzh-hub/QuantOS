"""Durable feed semantics only; connection health remains process-local."""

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


class PaperInstrumentAllowlistORM(Base):
    __tablename__ = "paper_instrument_allowlists"
    allowlist_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    allowlist_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    __table_args__ = (
        UniqueConstraint("allowlist_id", "version", name="uq_feed_scope_version"),
    )


class PaperMarketFeedSessionORM(Base):
    __tablename__ = "paper_market_feed_sessions"
    feed_session_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    allowlist_hash: Mapped[str] = mapped_column(
        ForeignKey("paper_instrument_allowlists.allowlist_hash", ondelete="RESTRICT")
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    session_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class PaperMarketFeedAuditORM(Base):
    __tablename__ = "paper_market_feed_audits"
    audit_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    feed_session_id: Mapped[UUID] = mapped_column(
        ForeignKey("paper_market_feed_sessions.feed_session_id", ondelete="RESTRICT")
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    record_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    __table_args__ = (
        UniqueConstraint("feed_session_id", "revision", name="uq_feed_audit_revision"),
    )
