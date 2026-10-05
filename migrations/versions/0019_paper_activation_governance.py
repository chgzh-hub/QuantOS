"""Add Paper activation governance preparation tables.

Revision ID: 0019_paper_activation_governance
Revises: 0018_paper_runtime
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0019_paper_activation_governance"
down_revision: str | None = "0018_paper_runtime"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "paper_governance_approvals",
        sa.Column("approval_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("approval_hash", sa.String(64), nullable=False),
        sa.Column("approval_payload", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(approval_hash) = 64", name="ck_paper_governance_approval_hash"
        ),
        sa.PrimaryKeyConstraint("approval_id"),
        sa.UniqueConstraint("approval_hash", name="uq_paper_governance_approval_hash"),
    )
    op.create_index(
        "ix_paper_governance_approvals_status", "paper_governance_approvals", ["status"]
    )
    op.create_table(
        "paper_governance_approval_events",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("approval_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("event_hash", sa.String(64), nullable=False),
        sa.Column("event_payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "char_length(event_hash) = 64", name="ck_paper_governance_event_hash"
        ),
        sa.ForeignKeyConstraint(
            ["approval_id"],
            ["paper_governance_approvals.approval_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("event_id"),
        sa.UniqueConstraint("event_hash", name="uq_paper_governance_event_hash"),
        sa.UniqueConstraint(
            "approval_id", "sequence", name="uq_paper_governance_event_sequence"
        ),
    )
    op.create_index(
        "ix_paper_governance_events_approval_id",
        "paper_governance_approval_events",
        ["approval_id"],
    )
    op.create_table(
        "paper_activation_authorities",
        sa.Column("activation_id", sa.Uuid(), nullable=False),
        sa.Column("approval_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("activation_hash", sa.String(64), nullable=False),
        sa.Column("activation_payload", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(activation_hash) = 64",
            name="ck_paper_activation_authority_hash",
        ),
        sa.CheckConstraint(
            "state <> 'ACTIVE'", name="ck_m6_paper_activation_not_active"
        ),
        sa.ForeignKeyConstraint(
            ["approval_id"],
            ["paper_governance_approvals.approval_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("activation_id"),
        sa.UniqueConstraint(
            "activation_hash", name="uq_paper_activation_authority_hash"
        ),
    )
    op.create_index(
        "ix_paper_activation_authorities_approval_id",
        "paper_activation_authorities",
        ["approval_id"],
    )
    op.create_table(
        "risk_authorization_revocation_audits",
        sa.Column("audit_id", sa.Uuid(), nullable=False),
        sa.Column("authorization_id", sa.Uuid(), nullable=False),
        sa.Column("switch_event_id", sa.Uuid(), nullable=False),
        sa.Column("policy_hash", sa.String(64), nullable=False),
        sa.Column("record_hash", sa.String(64), nullable=False),
        sa.Column("audit_payload", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(record_hash) = 64", name="ck_risk_auth_revocation_audit_hash"
        ),
        sa.ForeignKeyConstraint(
            ["authorization_id"],
            ["risk_authorizations.authorization_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("audit_id"),
        sa.UniqueConstraint("record_hash", name="uq_risk_auth_revocation_audit_hash"),
        sa.UniqueConstraint(
            "authorization_id", "switch_event_id", name="uq_risk_auth_revocation_switch"
        ),
    )
    op.create_index(
        "ix_risk_auth_revocation_audits_authorization_id",
        "risk_authorization_revocation_audits",
        ["authorization_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_risk_auth_revocation_audits_authorization_id",
        table_name="risk_authorization_revocation_audits",
    )
    op.drop_table("risk_authorization_revocation_audits")
    op.drop_index(
        "ix_paper_activation_authorities_approval_id",
        table_name="paper_activation_authorities",
    )
    op.drop_table("paper_activation_authorities")
    op.drop_index(
        "ix_paper_governance_events_approval_id",
        table_name="paper_governance_approval_events",
    )
    op.drop_table("paper_governance_approval_events")
    op.drop_index(
        "ix_paper_governance_approvals_status", table_name="paper_governance_approvals"
    )
    op.drop_table("paper_governance_approvals")
