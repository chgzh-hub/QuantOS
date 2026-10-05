"""ORM tables for M6 Paper activation governance preparation."""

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


class PaperGovernanceApprovalORM(Base):
    __tablename__ = "paper_governance_approvals"
    __table_args__ = (
        CheckConstraint(
            "char_length(approval_hash) = 64", name="ck_paper_governance_approval_hash"
        ),
        UniqueConstraint("approval_hash", name="uq_paper_governance_approval_hash"),
        Index("ix_paper_governance_approvals_status", "status"),
    )
    approval_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    approval_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    approval_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class PaperGovernanceApprovalEventORM(Base):
    __tablename__ = "paper_governance_approval_events"
    __table_args__ = (
        CheckConstraint(
            "char_length(event_hash) = 64", name="ck_paper_governance_event_hash"
        ),
        UniqueConstraint("event_hash", name="uq_paper_governance_event_hash"),
        UniqueConstraint(
            "approval_id", "sequence", name="uq_paper_governance_event_sequence"
        ),
        Index("ix_paper_governance_events_approval_id", "approval_id"),
    )
    event_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    approval_id: Mapped[UUID] = mapped_column(
        ForeignKey("paper_governance_approvals.approval_id", ondelete="RESTRICT"),
        nullable=False,
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PaperActivationAuthorityORM(Base):
    __tablename__ = "paper_activation_authorities"
    __table_args__ = (
        CheckConstraint(
            "char_length(activation_hash) = 64",
            name="ck_paper_activation_authority_hash",
        ),
        CheckConstraint("state <> 'ACTIVE'", name="ck_m6_paper_activation_not_active"),
        UniqueConstraint("activation_hash", name="uq_paper_activation_authority_hash"),
        Index("ix_paper_activation_authorities_approval_id", "approval_id"),
    )
    activation_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    approval_id: Mapped[UUID] = mapped_column(
        ForeignKey("paper_governance_approvals.approval_id", ondelete="RESTRICT"),
        nullable=False,
    )
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    activation_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    activation_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class RiskAuthorizationRevocationAuditORM(Base):
    __tablename__ = "risk_authorization_revocation_audits"
    __table_args__ = (
        CheckConstraint(
            "char_length(record_hash) = 64", name="ck_risk_auth_revocation_audit_hash"
        ),
        UniqueConstraint("record_hash", name="uq_risk_auth_revocation_audit_hash"),
        UniqueConstraint(
            "authorization_id", "switch_event_id", name="uq_risk_auth_revocation_switch"
        ),
        Index("ix_risk_auth_revocation_audits_authorization_id", "authorization_id"),
    )
    audit_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    authorization_id: Mapped[UUID] = mapped_column(
        ForeignKey("risk_authorizations.authorization_id", ondelete="RESTRICT"),
        nullable=False,
    )
    switch_event_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    policy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    record_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    audit_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
