"""Add the durable risk authorization ledger.

Revision ID: 0008_risk_authorization_ledger
Revises: 0007_execution_cost_provenance
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_risk_authorization_ledger"
down_revision: str | None = "0007_execution_cost_provenance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create four append-only ledger tables without changing existing data."""
    op.create_table(
        "risk_evaluations",
        sa.Column("evaluation_id", sa.Uuid(), nullable=False),
        sa.Column("evaluation_hash", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(64), nullable=False),
        sa.Column("order_intent_id", sa.Uuid(), nullable=False),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        sa.Column("normalized_intent_hash", sa.String(64), nullable=False),
        sa.Column("original_context_hash", sa.String(64), nullable=False),
        sa.Column("accounting_state_hash", sa.String(64), nullable=False),
        sa.Column("portfolio_valuation_hash", sa.String(64), nullable=False),
        sa.Column("market_context_hash", sa.String(64), nullable=False),
        sa.Column("policy_id", sa.Uuid(), nullable=False),
        sa.Column("policy_version", sa.String(32), nullable=False),
        sa.Column("policy_hash", sa.String(64), nullable=False),
        sa.Column("effective_policy_hash", sa.String(64), nullable=False),
        sa.Column("limit_set_hash", sa.String(64), nullable=False),
        sa.Column("operational_state_hash", sa.String(64), nullable=False),
        sa.Column("evaluation_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "ordered_rule_results",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("final_decision_type", sa.String(16), nullable=False),
        sa.Column(
            "evaluation_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "char_length(evaluation_hash) = 64", name="ck_risk_evaluations_hash"
        ),
        sa.CheckConstraint(
            "char_length(effective_policy_hash) = 64",
            name="ck_risk_evaluations_effective_policy_hash",
        ),
        sa.PrimaryKeyConstraint("evaluation_id"),
        sa.UniqueConstraint(
            "evaluation_hash", name="uq_risk_evaluations_evaluation_hash"
        ),
    )
    op.create_index(
        "ix_risk_evaluations_order_intent_id",
        "risk_evaluations",
        ["order_intent_id"],
    )
    op.create_index(
        "ix_risk_evaluations_correlation_id",
        "risk_evaluations",
        ["correlation_id"],
    )
    op.create_index(
        "ix_risk_evaluations_decision",
        "risk_evaluations",
        ["final_decision_type"],
    )

    op.create_table(
        "risk_audit_records",
        sa.Column("audit_id", sa.Uuid(), nullable=False),
        sa.Column("evaluation_id", sa.Uuid(), nullable=False),
        sa.Column("evaluation_hash", sa.String(64), nullable=False),
        sa.Column("audit_hash", sa.String(64), nullable=False),
        sa.Column(
            "ordered_rule_identities",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "rule_outcomes", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "reason_codes", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "limit_provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "modification_proposals",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "sanitized_exception_identities",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("final_decision_type", sa.String(16), nullable=False),
        sa.Column(
            "audit_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("char_length(audit_hash) = 64", name="ck_risk_audits_hash"),
        sa.ForeignKeyConstraint(
            ["evaluation_id"], ["risk_evaluations.evaluation_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("audit_id"),
        sa.UniqueConstraint("evaluation_id", name="uq_risk_audits_evaluation_id"),
        sa.UniqueConstraint("audit_hash", name="uq_risk_audits_audit_hash"),
    )
    op.create_index(
        "ix_risk_audits_decision",
        "risk_audit_records",
        ["final_decision_type"],
    )

    op.create_table(
        "risk_authorizations",
        sa.Column("authorization_id", sa.Uuid(), nullable=False),
        sa.Column("evaluation_id", sa.Uuid(), nullable=False),
        sa.Column("audit_id", sa.Uuid(), nullable=False),
        sa.Column("authorization_hash", sa.String(64), nullable=False),
        sa.Column("evaluation_hash", sa.String(64), nullable=False),
        sa.Column("audit_hash", sa.String(64), nullable=False),
        sa.Column("order_intent_id", sa.Uuid(), nullable=False),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        sa.Column("original_intent_hash", sa.String(64), nullable=False),
        sa.Column("effective_intent_hash", sa.String(64), nullable=False),
        sa.Column(
            "effective_intent_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("policy_id", sa.Uuid(), nullable=False),
        sa.Column("policy_version", sa.String(32), nullable=False),
        sa.Column("policy_hash", sa.String(64), nullable=False),
        sa.Column("effective_policy_hash", sa.String(64), nullable=False),
        sa.Column("limit_set_hash", sa.String(64), nullable=False),
        sa.Column("accounting_state_hash", sa.String(64), nullable=False),
        sa.Column("portfolio_valuation_hash", sa.String(64), nullable=False),
        sa.Column("market_context_hash", sa.String(64), nullable=False),
        sa.Column("operational_state_hash", sa.String(64), nullable=False),
        sa.Column("decision_type", sa.String(16), nullable=False),
        sa.Column("authorization_status", sa.String(32), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("initial_consumption_state", sa.String(32), nullable=False),
        sa.Column("downstream_eligibility", sa.Boolean(), nullable=False),
        sa.Column("authorization_policy_id", sa.Uuid(), nullable=False),
        sa.Column("authorization_policy_hash", sa.String(64), nullable=False),
        sa.Column(
            "authorization_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "char_length(authorization_hash) = 64",
            name="ck_risk_authorizations_hash",
        ),
        sa.ForeignKeyConstraint(
            ["evaluation_id"], ["risk_evaluations.evaluation_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["audit_id"], ["risk_audit_records.audit_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("authorization_id"),
        sa.UniqueConstraint(
            "evaluation_id", name="uq_risk_authorizations_evaluation_id"
        ),
        sa.UniqueConstraint("audit_id", name="uq_risk_authorizations_audit_id"),
        sa.UniqueConstraint(
            "authorization_hash", name="uq_risk_authorizations_authorization_hash"
        ),
    )
    op.create_index(
        "ix_risk_authorizations_order_intent_id",
        "risk_authorizations",
        ["order_intent_id"],
    )
    op.create_index(
        "ix_risk_authorizations_correlation_id",
        "risk_authorizations",
        ["correlation_id"],
    )
    op.create_index(
        "ix_risk_authorizations_status",
        "risk_authorizations",
        ["authorization_status"],
    )

    op.create_table(
        "risk_authorization_events",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("authorization_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("reason_code", sa.String(64), nullable=True),
        sa.Column("authority", sa.String(128), nullable=False),
        sa.Column("event_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event_hash", sa.String(64), nullable=False),
        sa.Column(
            "event_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.CheckConstraint(
            "char_length(event_hash) = 64",
            name="ck_risk_authorization_events_hash",
        ),
        sa.ForeignKeyConstraint(
            ["authorization_id"],
            ["risk_authorizations.authorization_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("event_id"),
        sa.UniqueConstraint("event_hash", name="uq_risk_authorization_events_hash"),
        sa.UniqueConstraint(
            "authorization_id",
            "event_type",
            name="uq_risk_authorization_events_terminal_type",
        ),
    )
    op.create_index(
        "ix_risk_authorization_events_authorization_id",
        "risk_authorization_events",
        ["authorization_id"],
    )


def downgrade() -> None:
    """Remove only the four M3-06 ledger tables."""
    op.drop_index(
        "ix_risk_authorization_events_authorization_id",
        table_name="risk_authorization_events",
    )
    op.drop_table("risk_authorization_events")
    for name in (
        "ix_risk_authorizations_status",
        "ix_risk_authorizations_correlation_id",
        "ix_risk_authorizations_order_intent_id",
    ):
        op.drop_index(name, table_name="risk_authorizations")
    op.drop_table("risk_authorizations")
    op.drop_index("ix_risk_audits_decision", table_name="risk_audit_records")
    op.drop_table("risk_audit_records")
    for name in (
        "ix_risk_evaluations_decision",
        "ix_risk_evaluations_correlation_id",
        "ix_risk_evaluations_order_intent_id",
    ):
        op.drop_index(name, table_name="risk_evaluations")
    op.drop_table("risk_evaluations")
