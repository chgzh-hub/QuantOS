"""Add durable execution-order linkage and lifecycle events.

Revision ID: 0011_order_lifecycle
Revises: 0010_execution_foundation
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011_order_lifecycle"
down_revision: str | None = "0010_execution_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add linkage and append-only lifecycle history; reuse existing orders."""
    op.create_table(
        "execution_order_links",
        sa.Column("link_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("execution_attempt_id", sa.Uuid(), nullable=False),
        sa.Column("execution_request_id", sa.Uuid(), nullable=False),
        sa.Column("authorization_id", sa.Uuid(), nullable=False),
        sa.Column("effective_intent_hash", sa.String(64), nullable=False),
        sa.Column("instruction_hash", sa.String(64), nullable=False),
        sa.Column("factory_policy_hash", sa.String(64), nullable=False),
        sa.Column("initial_order_hash", sa.String(64), nullable=False),
        sa.Column("link_hash", sa.String(64), nullable=False),
        sa.Column("link_payload", postgresql.JSONB(), nullable=False),
        sa.Column("instruction_payload", postgresql.JSONB(), nullable=False),
        sa.Column("factory_policy_payload", postgresql.JSONB(), nullable=False),
        sa.Column("initial_order_payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "char_length(effective_intent_hash) = 64",
            name="ck_execution_order_links_effective_intent_hash",
        ),
        sa.CheckConstraint(
            "char_length(instruction_hash) = 64",
            name="ck_execution_order_links_instruction_hash",
        ),
        sa.CheckConstraint(
            "char_length(factory_policy_hash) = 64",
            name="ck_execution_order_links_factory_policy_hash",
        ),
        sa.CheckConstraint(
            "char_length(initial_order_hash) = 64",
            name="ck_execution_order_links_initial_order_hash",
        ),
        sa.CheckConstraint(
            "char_length(link_hash) = 64",
            name="ck_execution_order_links_link_hash",
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.order_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["execution_attempt_id"],
            ["execution_attempts.execution_attempt_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["authorization_id"],
            ["risk_authorizations.authorization_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("link_id"),
        sa.UniqueConstraint("order_id", name="uq_execution_order_links_order"),
        sa.UniqueConstraint(
            "execution_attempt_id", name="uq_execution_order_links_attempt"
        ),
        sa.UniqueConstraint(
            "execution_request_id", name="uq_execution_order_links_request"
        ),
        sa.UniqueConstraint("authorization_id", name="uq_execution_order_links_auth"),
        sa.UniqueConstraint("link_hash", name="uq_execution_order_links_hash"),
    )
    op.create_index(
        "ix_execution_order_links_authorization",
        "execution_order_links",
        ["authorization_id"],
    )
    op.create_table(
        "order_lifecycle_events",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("event_identity", sa.String(255), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("execution_attempt_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("previous_status", sa.String(32)),
        sa.Column("new_status", sa.String(32), nullable=False),
        sa.Column("filled_quantity_before", sa.Numeric(38, 18), nullable=False),
        sa.Column("filled_quantity_after", sa.Numeric(38, 18), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("reason_code", sa.String(128), nullable=False),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("traceability_link_hash", sa.String(64), nullable=False),
        sa.Column("factory_policy_hash", sa.String(64), nullable=False),
        sa.Column("command_hash", sa.String(64)),
        sa.Column("event_hash", sa.String(64), nullable=False),
        sa.Column("event_payload", postgresql.JSONB(), nullable=False),
        sa.Column("command_payload", postgresql.JSONB()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("sequence > 0", name="ck_order_lifecycle_sequence"),
        sa.CheckConstraint(
            "filled_quantity_before >= 0", name="ck_order_lifecycle_before_fill"
        ),
        sa.CheckConstraint(
            "filled_quantity_after >= 0", name="ck_order_lifecycle_after_fill"
        ),
        sa.CheckConstraint(
            "char_length(traceability_link_hash) = 64",
            name="ck_order_lifecycle_traceability_link_hash",
        ),
        sa.CheckConstraint(
            "char_length(factory_policy_hash) = 64",
            name="ck_order_lifecycle_factory_policy_hash",
        ),
        sa.CheckConstraint(
            "command_hash IS NULL OR char_length(command_hash) = 64",
            name="ck_order_lifecycle_command_hash",
        ),
        sa.CheckConstraint(
            "char_length(event_hash) = 64",
            name="ck_order_lifecycle_event_hash",
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.order_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["execution_attempt_id"],
            ["execution_attempts.execution_attempt_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("event_id"),
        sa.UniqueConstraint(
            "order_id", "sequence", name="uq_order_lifecycle_order_sequence"
        ),
        sa.UniqueConstraint(
            "order_id", "event_identity", name="uq_order_lifecycle_order_identity"
        ),
        sa.UniqueConstraint("event_hash", name="uq_order_lifecycle_event_hash"),
    )
    op.create_index(
        "ix_order_lifecycle_attempt",
        "order_lifecycle_events",
        ["execution_attempt_id"],
    )
    op.create_index("ix_order_lifecycle_order", "order_lifecycle_events", ["order_id"])


def downgrade() -> None:
    """Remove only M4-02 lifecycle additions."""
    op.drop_index("ix_order_lifecycle_order", table_name="order_lifecycle_events")
    op.drop_index("ix_order_lifecycle_attempt", table_name="order_lifecycle_events")
    op.drop_table("order_lifecycle_events")
    op.drop_index(
        "ix_execution_order_links_authorization", table_name="execution_order_links"
    )
    op.drop_table("execution_order_links")
