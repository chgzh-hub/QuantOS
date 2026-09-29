"""SQLAlchemy mappings for the minimal M3-07 portfolio recovery ledger."""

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


class PortfolioAccountingStateORM(Base):
    """An immutable, complete accounting-state fact."""

    __tablename__ = "portfolio_accounting_states"
    __table_args__ = (
        CheckConstraint(
            "sequence >= 0", name="ck_portfolio_accounting_states_sequence"
        ),
        CheckConstraint(
            "char_length(state_hash) = 64",
            name="ck_portfolio_accounting_states_hash",
        ),
        UniqueConstraint(
            "portfolio_id",
            "sequence",
            name="uq_portfolio_accounting_states_portfolio_sequence",
        ),
        UniqueConstraint(
            "state_hash", name="uq_portfolio_accounting_states_state_hash"
        ),
        Index("ix_portfolio_accounting_states_portfolio_id", "portfolio_id"),
    )

    state_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    portfolio_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    state_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    accounting_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    policy_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    policy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    policy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    state_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PortfolioAccountingTransitionORM(Base):
    """The exact immutable inputs and output for one accounting transition."""

    __tablename__ = "portfolio_accounting_transitions"
    __table_args__ = (
        CheckConstraint(
            "sequence > 0", name="ck_portfolio_accounting_transitions_sequence"
        ),
        CheckConstraint(
            "char_length(transition_hash) = 64",
            name="ck_portfolio_accounting_transitions_hash",
        ),
        UniqueConstraint(
            "portfolio_id",
            "sequence",
            name="uq_portfolio_accounting_transitions_portfolio_sequence",
        ),
        UniqueConstraint(
            "transition_hash",
            name="uq_portfolio_accounting_transitions_transition_hash",
        ),
        UniqueConstraint(
            "trade_id", name="uq_portfolio_accounting_transitions_trade_id"
        ),
        Index("ix_portfolio_accounting_transitions_portfolio_id", "portfolio_id"),
    )

    transition_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    portfolio_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    prior_state_id: Mapped[UUID] = mapped_column(
        ForeignKey("portfolio_accounting_states.state_id", ondelete="RESTRICT"),
        nullable=False,
    )
    resulting_state_id: Mapped[UUID] = mapped_column(
        ForeignKey("portfolio_accounting_states.state_id", ondelete="RESTRICT"),
        nullable=False,
    )
    prior_state_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    resulting_state_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    trade_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    trade_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    accounting_context_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    policy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    transition_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    trade_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    context_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    policy_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    transition_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
