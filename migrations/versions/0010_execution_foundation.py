"""Add atomic execution-attempt and execution-audit facts.

Revision ID: 0010_execution_foundation
Revises: 0009_portfolio_risk_recovery
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010_execution_foundation"
down_revision: str | None = "0009_portfolio_risk_recovery"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create only the first execution fact and its authorization audit."""
    op.create_table(
        "execution_attempts",
        sa.Column("execution_attempt_id", sa.Uuid(), nullable=False),
        sa.Column("execution_request_id", sa.Uuid(), nullable=False),
        sa.Column("execution_request_hash", sa.String(64), nullable=False),
        sa.Column("authorization_id", sa.Uuid(), nullable=False),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        sa.Column("effective_intent_hash", sa.String(64), nullable=False),
        sa.Column("envelope_hash", sa.String(64), nullable=False),
        sa.Column("environment", sa.String(16), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("attempt_hash", sa.String(64), nullable=False),
        sa.Column(
            "request_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "attempt_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "char_length(execution_request_hash) = 64",
            name="ck_execution_attempts_request_hash",
        ),
        sa.CheckConstraint(
            "char_length(effective_intent_hash) = 64",
            name="ck_execution_attempts_intent_hash",
        ),
        sa.CheckConstraint(
            "char_length(envelope_hash) = 64",
            name="ck_execution_attempts_envelope_hash",
        ),
        sa.CheckConstraint(
            "char_length(attempt_hash) = 64",
            name="ck_execution_attempts_attempt_hash",
        ),
        sa.ForeignKeyConstraint(
            ["authorization_id"],
            ["risk_authorizations.authorization_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("execution_attempt_id"),
        sa.UniqueConstraint(
            "execution_request_id", name="uq_execution_attempts_request"
        ),
        sa.UniqueConstraint(
            "authorization_id", name="uq_execution_attempts_authorization"
        ),
        sa.UniqueConstraint("attempt_hash", name="uq_execution_attempts_hash"),
    )
    op.create_index(
        "ix_execution_attempts_correlation_id",
        "execution_attempts",
        ["correlation_id"],
    )

    op.create_table(
        "execution_audit_records",
        sa.Column("execution_audit_id", sa.Uuid(), nullable=False),
        sa.Column("execution_attempt_id", sa.Uuid(), nullable=False),
        sa.Column("execution_request_id", sa.Uuid(), nullable=False),
        sa.Column("authorization_id", sa.Uuid(), nullable=False),
        sa.Column("environment", sa.String(16), nullable=False),
        sa.Column("eligibility_result", sa.String(32), nullable=False),
        sa.Column("consumption_result", sa.String(32), nullable=False),
        sa.Column("reason_code", sa.String(64), nullable=False),
        sa.Column("audit_hash", sa.String(64), nullable=False),
        sa.Column(
            "audit_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "char_length(audit_hash) = 64", name="ck_execution_audits_hash"
        ),
        sa.ForeignKeyConstraint(
            ["authorization_id"],
            ["risk_authorizations.authorization_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["execution_attempt_id"],
            ["execution_attempts.execution_attempt_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("execution_audit_id"),
        sa.UniqueConstraint(
            "execution_attempt_id", name="uq_execution_audits_attempt"
        ),
        sa.UniqueConstraint(
            "execution_request_id", name="uq_execution_audits_request"
        ),
        sa.UniqueConstraint(
            "authorization_id", name="uq_execution_audits_authorization"
        ),
        sa.UniqueConstraint("audit_hash", name="uq_execution_audits_hash"),
    )
    op.create_index(
        "ix_execution_audits_authorization_id",
        "execution_audit_records",
        ["authorization_id"],
    )


def downgrade() -> None:
    """Remove only M4-01 execution-foundation tables."""
    op.drop_index(
        "ix_execution_audits_authorization_id",
        table_name="execution_audit_records",
    )
    op.drop_table("execution_audit_records")
    op.drop_index(
        "ix_execution_attempts_correlation_id", table_name="execution_attempts"
    )
    op.drop_table("execution_attempts")
