"""Create strategy metadata, versions, specifications, and approvals.

Revision ID: 0004_strategy_governance
Revises: 0003_audit_idempotency_state
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_strategy_governance"
down_revision: str | None = "0003_audit_idempotency_state"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create exactly the four M0-10 strategy-governance tables."""
    op.create_table(
        "strategies",
        sa.Column("strategy_id", sa.Uuid(), nullable=False),
        sa.Column("strategy_code", sa.String(128), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.String(2048), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "strategy_code <> ''", name="ck_strategies_strategy_code_nonempty"
        ),
        sa.PrimaryKeyConstraint("strategy_id"),
        sa.UniqueConstraint(
            "strategy_code", name="uq_strategies_strategy_code"
        ),
    )
    op.create_index("ix_strategies_strategy_code", "strategies", ["strategy_code"])
    op.create_index("ix_strategies_created_at", "strategies", ["created_at"])

    op.create_table(
        "strategy_versions",
        sa.Column("strategy_version_id", sa.Uuid(), nullable=False),
        sa.Column("strategy_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("spec_hash", sa.String(64), nullable=True),
        sa.Column("code_hash", sa.String(64), nullable=True),
        sa.Column("git_commit", sa.String(40), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.String(255), nullable=True),
        sa.Column("notes", sa.String(2048), nullable=True),
        sa.CheckConstraint(
            "spec_hash IS NULL OR char_length(spec_hash) = 64",
            name="ck_strategy_versions_spec_hash_length",
        ),
        sa.CheckConstraint(
            "code_hash IS NULL OR char_length(code_hash) = 64",
            name="ck_strategy_versions_code_hash_length",
        ),
        sa.CheckConstraint(
            "git_commit IS NULL OR char_length(git_commit) = 40",
            name="ck_strategy_versions_git_commit_length",
        ),
        sa.CheckConstraint(
            "(approved_at IS NULL AND approved_by IS NULL) OR "
            "(approved_at IS NOT NULL AND approved_by IS NOT NULL)",
            name="ck_strategy_versions_approval_pair",
        ),
        sa.CheckConstraint(
            "status <> 'approved' OR approved_at IS NOT NULL",
            name="ck_strategy_versions_approved_has_actor_time",
        ),
        sa.ForeignKeyConstraint(
            ["strategy_id"], ["strategies.strategy_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("strategy_version_id"),
        sa.UniqueConstraint(
            "strategy_id",
            "version",
            name="uq_strategy_versions_strategy_version",
        ),
    )
    op.create_index(
        "ix_strategy_versions_strategy_id", "strategy_versions", ["strategy_id"]
    )
    op.create_index(
        "ix_strategy_versions_status", "strategy_versions", ["status"]
    )
    op.create_index(
        "ix_strategy_versions_created_at", "strategy_versions", ["created_at"]
    )

    op.create_table(
        "strategy_specifications",
        sa.Column("specification_id", sa.Uuid(), nullable=False),
        sa.Column("strategy_version_id", sa.Uuid(), nullable=False),
        sa.Column(
            "specification",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("specification_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(specification_hash) = 64",
            name="ck_strategy_specifications_hash_length",
        ),
        sa.ForeignKeyConstraint(
            ["strategy_version_id"],
            ["strategy_versions.strategy_version_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("specification_id"),
        sa.UniqueConstraint(
            "strategy_version_id",
            name="uq_strategy_specifications_strategy_version_id",
        ),
    )
    op.create_index(
        "ix_strategy_specifications_strategy_version_id",
        "strategy_specifications",
        ["strategy_version_id"],
    )
    op.create_index(
        "ix_strategy_specifications_created_at",
        "strategy_specifications",
        ["created_at"],
    )

    op.create_table(
        "strategy_approval_records",
        sa.Column("approval_id", sa.Uuid(), nullable=False),
        sa.Column("strategy_version_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("actor", sa.String(255), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(2048), nullable=False),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "actor <> ''", name="ck_strategy_approval_records_actor_nonempty"
        ),
        sa.CheckConstraint(
            "NOT (action IN ('approve', 'resume') AND "
            "lower(actor) IN ('codex', 'ai', 'system', 'automation'))",
            name="ck_strategy_approval_records_human_approval",
        ),
        sa.ForeignKeyConstraint(
            ["strategy_version_id"],
            ["strategy_versions.strategy_version_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("approval_id"),
    )
    op.create_index(
        "ix_strategy_approval_records_strategy_version_id",
        "strategy_approval_records",
        ["strategy_version_id"],
    )
    op.create_index(
        "ix_strategy_approval_records_timestamp",
        "strategy_approval_records",
        ["timestamp"],
    )
    op.create_index(
        "ix_strategy_approval_records_correlation_id",
        "strategy_approval_records",
        ["correlation_id"],
    )


def downgrade() -> None:
    """Remove only the four M0-10 strategy-governance tables."""
    op.drop_index(
        "ix_strategy_approval_records_correlation_id",
        table_name="strategy_approval_records",
    )
    op.drop_index(
        "ix_strategy_approval_records_timestamp",
        table_name="strategy_approval_records",
    )
    op.drop_index(
        "ix_strategy_approval_records_strategy_version_id",
        table_name="strategy_approval_records",
    )
    op.drop_table("strategy_approval_records")

    op.drop_index(
        "ix_strategy_specifications_created_at",
        table_name="strategy_specifications",
    )
    op.drop_index(
        "ix_strategy_specifications_strategy_version_id",
        table_name="strategy_specifications",
    )
    op.drop_table("strategy_specifications")

    op.drop_index("ix_strategy_versions_created_at", table_name="strategy_versions")
    op.drop_index("ix_strategy_versions_status", table_name="strategy_versions")
    op.drop_index(
        "ix_strategy_versions_strategy_id", table_name="strategy_versions"
    )
    op.drop_table("strategy_versions")

    op.drop_index("ix_strategies_created_at", table_name="strategies")
    op.drop_index("ix_strategies_strategy_code", table_name="strategies")
    op.drop_table("strategies")
