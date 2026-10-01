"""Append-only M4-06 execution recovery audit mapping."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, String, UniqueConstraint, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from quantos.db.base import Base


class ExecutionRecoveryAuditRecordORM(Base):
    __tablename__ = "execution_recovery_audit_records"
    __table_args__ = (
        UniqueConstraint(
            "recovery_plan_id",
            "issue",
            "action",
            name="uq_execution_recovery_plan_issue_action",
        ),
        UniqueConstraint("audit_hash", name="uq_execution_recovery_audit_hash"),
    )

    recovery_audit_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    recovery_plan_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    chain_identity: Mapped[str] = mapped_column(String(255), nullable=False)
    issue: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    result: Mapped[str] = mapped_column(String(128), nullable=False)
    affected_identities: Mapped[list[object]] = mapped_column(JSONB, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    audit_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    audit_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
