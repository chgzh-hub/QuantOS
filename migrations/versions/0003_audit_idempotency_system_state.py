"""Create audit, idempotency, and system-state persistence.

Revision ID: 0003_audit_idempotency_state
Revises: 0002_core_persistence
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_audit_idempotency_state"
down_revision: str | None = "0002_core_persistence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create exactly the three approved M0-09 tables."""
    op.create_table(
        "audit_records",
        sa.Column("audit_id", sa.Uuid(), nullable=False),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        sa.Column("entity_type", sa.String(32), nullable=False),
        sa.Column("entity_id", sa.String(128), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(128), nullable=False),
        sa.Column("message", sa.String(2048), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint(
            "source <> ''", name="ck_audit_records_source_nonempty"
        ),
        sa.CheckConstraint(
            "entity_id <> ''", name="ck_audit_records_entity_id_nonempty"
        ),
        sa.PrimaryKeyConstraint("audit_id"),
    )
    op.create_index(
        "ix_audit_records_correlation_id", "audit_records", ["correlation_id"]
    )
    op.create_index(
        "ix_audit_records_entity_type_entity_id",
        "audit_records",
        ["entity_type", "entity_id"],
    )
    op.create_index("ix_audit_records_timestamp", "audit_records", ["timestamp"])
    op.create_index("ix_audit_records_source", "audit_records", ["source"])

    op.create_table(
        "system_state_records",
        sa.Column("state_id", sa.Uuid(), nullable=False),
        sa.Column("component", sa.String(128), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(1024), nullable=True),
        sa.CheckConstraint(
            "component <> ''", name="ck_system_state_records_component_nonempty"
        ),
        sa.PrimaryKeyConstraint("state_id"),
    )
    op.create_index(
        "ix_system_state_records_component", "system_state_records", ["component"]
    )
    op.create_index(
        "ix_system_state_records_state", "system_state_records", ["state"]
    )
    op.create_index(
        "ix_system_state_records_timestamp", "system_state_records", ["timestamp"]
    )
    op.create_index(
        "ix_system_state_records_correlation_id",
        "system_state_records",
        ["correlation_id"],
    )

    op.create_table(
        "idempotency_keys",
        sa.Column("scope", sa.String(128), nullable=False),
        sa.Column("key", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "scope <> ''", name="ck_idempotency_keys_scope_nonempty"
        ),
        sa.CheckConstraint("key <> ''", name="ck_idempotency_keys_key_nonempty"),
        sa.CheckConstraint(
            "expires_at > created_at", name="ck_idempotency_keys_expiry_order"
        ),
        sa.PrimaryKeyConstraint("scope", "key"),
    )
    op.create_index(
        "ix_idempotency_keys_expires_at", "idempotency_keys", ["expires_at"]
    )
    op.create_index(
        "ix_idempotency_keys_correlation_id",
        "idempotency_keys",
        ["correlation_id"],
    )


def downgrade() -> None:
    """Remove only the three M0-09 tables."""
    op.drop_index(
        "ix_idempotency_keys_correlation_id", table_name="idempotency_keys"
    )
    op.drop_index("ix_idempotency_keys_expires_at", table_name="idempotency_keys")
    op.drop_table("idempotency_keys")

    op.drop_index(
        "ix_system_state_records_correlation_id",
        table_name="system_state_records",
    )
    op.drop_index(
        "ix_system_state_records_timestamp", table_name="system_state_records"
    )
    op.drop_index(
        "ix_system_state_records_state", table_name="system_state_records"
    )
    op.drop_index(
        "ix_system_state_records_component", table_name="system_state_records"
    )
    op.drop_table("system_state_records")

    op.drop_index("ix_audit_records_source", table_name="audit_records")
    op.drop_index("ix_audit_records_timestamp", table_name="audit_records")
    op.drop_index(
        "ix_audit_records_entity_type_entity_id", table_name="audit_records"
    )
    op.drop_index("ix_audit_records_correlation_id", table_name="audit_records")
    op.drop_table("audit_records")
