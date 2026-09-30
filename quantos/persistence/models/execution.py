"""SQLAlchemy mappings for the M4-01 execution-start foundation."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from quantos.db.base import Base


class ExecutionAttemptORM(Base):
    __tablename__ = "execution_attempts"
    __table_args__ = (
        CheckConstraint(
            "char_length(execution_request_hash) = 64",
            name="ck_execution_attempts_request_hash",
        ),
        CheckConstraint(
            "char_length(effective_intent_hash) = 64",
            name="ck_execution_attempts_intent_hash",
        ),
        CheckConstraint(
            "char_length(envelope_hash) = 64",
            name="ck_execution_attempts_envelope_hash",
        ),
        CheckConstraint(
            "char_length(attempt_hash) = 64",
            name="ck_execution_attempts_attempt_hash",
        ),
        UniqueConstraint(
            "execution_request_id", name="uq_execution_attempts_request"
        ),
        UniqueConstraint(
            "authorization_id", name="uq_execution_attempts_authorization"
        ),
        UniqueConstraint("attempt_hash", name="uq_execution_attempts_hash"),
        Index("ix_execution_attempts_correlation_id", "correlation_id"),
    )

    execution_attempt_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    execution_request_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    execution_request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    authorization_id: Mapped[UUID] = mapped_column(
        ForeignKey("risk_authorizations.authorization_id", ondelete="RESTRICT"),
        nullable=False,
    )
    correlation_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    effective_intent_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    envelope_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    environment: Mapped[str] = mapped_column(String(16), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    attempt_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    request_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    attempt_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ExecutionAuditRecordORM(Base):
    __tablename__ = "execution_audit_records"
    __table_args__ = (
        CheckConstraint(
            "char_length(audit_hash) = 64", name="ck_execution_audits_hash"
        ),
        UniqueConstraint(
            "execution_attempt_id", name="uq_execution_audits_attempt"
        ),
        UniqueConstraint(
            "execution_request_id", name="uq_execution_audits_request"
        ),
        UniqueConstraint(
            "authorization_id", name="uq_execution_audits_authorization"
        ),
        UniqueConstraint("audit_hash", name="uq_execution_audits_hash"),
        Index("ix_execution_audits_authorization_id", "authorization_id"),
    )

    execution_audit_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    execution_attempt_id: Mapped[UUID] = mapped_column(
        ForeignKey("execution_attempts.execution_attempt_id", ondelete="RESTRICT"),
        nullable=False,
    )
    execution_request_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    authorization_id: Mapped[UUID] = mapped_column(
        ForeignKey("risk_authorizations.authorization_id", ondelete="RESTRICT"),
        nullable=False,
    )
    environment: Mapped[str] = mapped_column(String(16), nullable=False)
    eligibility_result: Mapped[str] = mapped_column(String(32), nullable=False)
    consumption_result: Mapped[str] = mapped_column(String(32), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False)
    audit_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    audit_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
