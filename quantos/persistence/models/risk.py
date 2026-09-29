"""SQLAlchemy mappings for the durable M3-06 risk authorization ledger."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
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


class RiskEvaluationORM(Base):
    __tablename__ = "risk_evaluations"
    __table_args__ = (
        CheckConstraint(
            "char_length(evaluation_hash) = 64",
            name="ck_risk_evaluations_hash",
        ),
        CheckConstraint(
            "char_length(effective_policy_hash) = 64",
            name="ck_risk_evaluations_effective_policy_hash",
        ),
        UniqueConstraint("evaluation_hash", name="uq_risk_evaluations_evaluation_hash"),
        Index("ix_risk_evaluations_order_intent_id", "order_intent_id"),
        Index("ix_risk_evaluations_correlation_id", "correlation_id"),
        Index("ix_risk_evaluations_decision", "final_decision_type"),
    )

    evaluation_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    evaluation_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    order_intent_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    correlation_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    normalized_intent_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    original_context_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    accounting_state_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    portfolio_valuation_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    market_context_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    policy_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    policy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    policy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    effective_policy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    limit_set_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    operational_state_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    evaluation_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    ordered_rule_results: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False
    )
    final_decision_type: Mapped[str] = mapped_column(String(16), nullable=False)
    evaluation_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class RiskAuditRecordORM(Base):
    __tablename__ = "risk_audit_records"
    __table_args__ = (
        CheckConstraint("char_length(audit_hash) = 64", name="ck_risk_audits_hash"),
        UniqueConstraint("evaluation_id", name="uq_risk_audits_evaluation_id"),
        UniqueConstraint("audit_hash", name="uq_risk_audits_audit_hash"),
        Index("ix_risk_audits_decision", "final_decision_type"),
    )

    audit_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    evaluation_id: Mapped[UUID] = mapped_column(
        ForeignKey("risk_evaluations.evaluation_id", ondelete="RESTRICT"),
        nullable=False,
    )
    evaluation_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    audit_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    ordered_rule_identities: Mapped[list[object]] = mapped_column(JSONB, nullable=False)
    rule_outcomes: Mapped[list[object]] = mapped_column(JSONB, nullable=False)
    reason_codes: Mapped[list[object]] = mapped_column(JSONB, nullable=False)
    limit_provenance: Mapped[list[object]] = mapped_column(JSONB, nullable=False)
    modification_proposals: Mapped[list[object]] = mapped_column(JSONB, nullable=False)
    sanitized_exception_identities: Mapped[list[object]] = mapped_column(
        JSONB, nullable=False
    )
    final_decision_type: Mapped[str] = mapped_column(String(16), nullable=False)
    audit_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class RiskAuthorizationORM(Base):
    __tablename__ = "risk_authorizations"
    __table_args__ = (
        CheckConstraint(
            "char_length(authorization_hash) = 64",
            name="ck_risk_authorizations_hash",
        ),
        UniqueConstraint("evaluation_id", name="uq_risk_authorizations_evaluation_id"),
        UniqueConstraint("audit_id", name="uq_risk_authorizations_audit_id"),
        UniqueConstraint(
            "authorization_hash", name="uq_risk_authorizations_authorization_hash"
        ),
        Index("ix_risk_authorizations_order_intent_id", "order_intent_id"),
        Index("ix_risk_authorizations_correlation_id", "correlation_id"),
        Index("ix_risk_authorizations_status", "authorization_status"),
    )

    authorization_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    evaluation_id: Mapped[UUID] = mapped_column(
        ForeignKey("risk_evaluations.evaluation_id", ondelete="RESTRICT"),
        nullable=False,
    )
    audit_id: Mapped[UUID] = mapped_column(
        ForeignKey("risk_audit_records.audit_id", ondelete="RESTRICT"),
        nullable=False,
    )
    authorization_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    evaluation_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    audit_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    order_intent_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    correlation_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    original_intent_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    effective_intent_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    effective_intent_payload: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False
    )
    policy_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    policy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    policy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    effective_policy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    limit_set_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    accounting_state_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    portfolio_valuation_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    market_context_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    operational_state_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    decision_type: Mapped[str] = mapped_column(String(16), nullable=False)
    authorization_status: Mapped[str] = mapped_column(String(32), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    initial_consumption_state: Mapped[str] = mapped_column(String(32), nullable=False)
    downstream_eligibility: Mapped[bool] = mapped_column(Boolean, nullable=False)
    authorization_policy_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    authorization_policy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    authorization_payload: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class RiskAuthorizationEventORM(Base):
    __tablename__ = "risk_authorization_events"
    __table_args__ = (
        CheckConstraint(
            "char_length(event_hash) = 64",
            name="ck_risk_authorization_events_hash",
        ),
        UniqueConstraint("event_hash", name="uq_risk_authorization_events_hash"),
        UniqueConstraint(
            "authorization_id",
            "event_type",
            name="uq_risk_authorization_events_terminal_type",
        ),
        Index("ix_risk_authorization_events_authorization_id", "authorization_id"),
    )

    event_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    authorization_id: Mapped[UUID] = mapped_column(
        ForeignKey("risk_authorizations.authorization_id", ondelete="RESTRICT"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(64))
    authority: Mapped[str] = mapped_column(String(128), nullable=False)
    event_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
