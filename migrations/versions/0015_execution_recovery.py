"""Add append-only execution recovery audit.

Revision ID: 0015_execution_recovery
Revises: 0014_cancel_reconciliation
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015_execution_recovery"
down_revision: str | None = "0014_cancel_reconciliation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "execution_recovery_audit_records",
        sa.Column("recovery_audit_id", sa.Uuid(), nullable=False),
        sa.Column("recovery_plan_id", sa.Uuid(), nullable=False),
        sa.Column("chain_identity", sa.String(255), nullable=False),
        sa.Column("issue", sa.String(128), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("result", sa.String(128), nullable=False),
        sa.Column("affected_identities", postgresql.JSONB(), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("audit_hash", sa.String(64), nullable=False),
        sa.Column("audit_payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("recovery_audit_id"),
        sa.UniqueConstraint(
            "recovery_plan_id",
            "issue",
            "action",
            name="uq_execution_recovery_plan_issue_action",
        ),
        sa.UniqueConstraint("audit_hash", name="uq_execution_recovery_audit_hash"),
    )


def downgrade() -> None:
    op.drop_table("execution_recovery_audit_records")
