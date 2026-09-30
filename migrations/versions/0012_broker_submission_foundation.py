"""Add durable broker-neutral submission foundation.

Revision ID: 0012_broker_submission
Revises: 0011_order_lifecycle
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0012_broker_submission"
down_revision: str | None = "0011_order_lifecycle"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "order_submission_records",
        sa.Column("submission_record_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("client_order_id", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("adapter_identity_hash", sa.String(64), nullable=False),
        sa.Column("submission_policy_hash", sa.String(64), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("broker_order_id", sa.String(255)),
        sa.Column("send_attempts", sa.Integer(), nullable=False),
        sa.Column("latest_result_hash", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("record_hash", sa.String(64), nullable=False),
        sa.Column("request_payload", postgresql.JSONB(), nullable=False),
        sa.Column("record_payload", postgresql.JSONB(), nullable=False),
        sa.CheckConstraint(
            "send_attempts IN (0, 1)", name="ck_order_submission_send_attempts"
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.order_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("submission_record_id"),
        sa.UniqueConstraint("order_id", name="uq_order_submission_order"),
        sa.UniqueConstraint("client_order_id", name="uq_order_submission_client_order"),
        sa.UniqueConstraint("request_hash", name="uq_order_submission_request_hash"),
    )
    op.create_index("ix_order_submission_state", "order_submission_records", ["state"])
    op.create_table(
        "order_submission_events",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("submission_record_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("state_before", sa.String(32)),
        sa.Column("state_after", sa.String(32), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("result_or_lookup_hash", sa.String(64)),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event_hash", sa.String(64), nullable=False),
        sa.Column("audit_hash", sa.String(64), nullable=False),
        sa.Column("event_payload", postgresql.JSONB(), nullable=False),
        sa.Column("audit_payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("sequence > 0", name="ck_order_submission_event_sequence"),
        sa.ForeignKeyConstraint(
            ["submission_record_id"],
            ["order_submission_records.submission_record_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.order_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("event_id"),
        sa.UniqueConstraint(
            "submission_record_id",
            "sequence",
            name="uq_order_submission_event_sequence",
        ),
        sa.UniqueConstraint("event_hash", name="uq_order_submission_event_hash"),
    )
    op.create_index(
        "ix_order_submission_event_order", "order_submission_events", ["order_id"]
    )
    op.create_table(
        "broker_order_links",
        sa.Column("link_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("client_order_id", sa.String(128), nullable=False),
        sa.Column("broker_adapter_id", sa.String(128), nullable=False),
        sa.Column("broker_order_id", sa.String(255), nullable=False),
        sa.Column("submission_record_id", sa.Uuid(), nullable=False),
        sa.Column("link_hash", sa.String(64), nullable=False),
        sa.Column("link_payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.order_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["submission_record_id"],
            ["order_submission_records.submission_record_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("link_id"),
        sa.UniqueConstraint("order_id", name="uq_broker_order_link_order"),
        sa.UniqueConstraint(
            "client_order_id", name="uq_broker_order_link_client_order"
        ),
        sa.UniqueConstraint(
            "submission_record_id", name="uq_broker_order_link_submission"
        ),
        sa.UniqueConstraint(
            "broker_adapter_id",
            "broker_order_id",
            name="uq_broker_order_link_broker_identity",
        ),
        sa.UniqueConstraint("link_hash"),
    )


def downgrade() -> None:
    op.drop_table("broker_order_links")
    op.drop_index(
        "ix_order_submission_event_order", table_name="order_submission_events"
    )
    op.drop_table("order_submission_events")
    op.drop_index("ix_order_submission_state", table_name="order_submission_records")
    op.drop_table("order_submission_records")
