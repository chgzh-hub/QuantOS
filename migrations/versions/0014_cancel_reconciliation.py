"""Add order cancellation and broker reconciliation foundation.

Revision ID: 0014_cancel_reconciliation
Revises: 0013_fill_trade_foundation
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014_cancel_reconciliation"
down_revision: str | None = "0013_fill_trade_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "order_cancel_records",
        sa.Column("cancel_record_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("client_order_id", sa.String(128)),
        sa.Column("broker_order_id", sa.String(255)),
        sa.Column("submission_record_id", sa.Uuid()),
        sa.Column("adapter_identity_hash", sa.String(64), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("send_attempts", sa.Integer(), nullable=False),
        sa.Column("latest_result_hash", sa.String(64)),
        sa.Column("cancel_effective_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("record_hash", sa.String(64), nullable=False),
        sa.Column("request_payload", postgresql.JSONB(), nullable=False),
        sa.Column("record_payload", postgresql.JSONB(), nullable=False),
        sa.CheckConstraint("send_attempts IN (0, 1)", name="ck_cancel_send_attempts"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.order_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["submission_record_id"],
            ["order_submission_records.submission_record_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("cancel_record_id"),
        sa.UniqueConstraint("order_id", name="uq_order_cancel_order"),
        sa.UniqueConstraint("request_hash", name="uq_order_cancel_request"),
        sa.UniqueConstraint("record_hash", name="uq_order_cancel_record_hash"),
    )
    op.create_table(
        "order_cancel_events",
        sa.Column("cancel_event_id", sa.Uuid(), nullable=False),
        sa.Column("cancel_record_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("state_before", sa.String(32)),
        sa.Column("state_after", sa.String(32), nullable=False),
        sa.Column("result_or_report_hash", sa.String(64)),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason_code", sa.String(128), nullable=False),
        sa.Column("event_hash", sa.String(64), nullable=False),
        sa.Column("event_payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["cancel_record_id"],
            ["order_cancel_records.cancel_record_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.order_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("cancel_event_id"),
        sa.UniqueConstraint(
            "cancel_record_id", "sequence", name="uq_cancel_event_sequence"
        ),
        sa.UniqueConstraint("event_hash", name="uq_cancel_event_hash"),
    )
    op.create_table(
        "broker_order_reconciliation_records",
        sa.Column("reconciliation_record_id", sa.Uuid(), nullable=False),
        sa.Column("cancel_record_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("local_status", sa.String(32), nullable=False),
        sa.Column("broker_state", sa.String(32), nullable=False),
        sa.Column("outcome", sa.String(64), nullable=False),
        sa.Column("required_action", sa.String(64), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status_report_hash", sa.String(64), nullable=False),
        sa.Column("record_hash", sa.String(64), nullable=False),
        sa.Column("record_payload", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(
            ["cancel_record_id"],
            ["order_cancel_records.cancel_record_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.order_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("reconciliation_record_id"),
        sa.UniqueConstraint(
            "cancel_record_id", "sequence", name="uq_reconciliation_sequence"
        ),
        sa.UniqueConstraint("record_hash", name="uq_reconciliation_record_hash"),
    )
    op.create_table(
        "order_cancel_audit_records",
        sa.Column("audit_id", sa.Uuid(), nullable=False),
        sa.Column("cancel_record_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("audit_hash", sa.String(64), nullable=False),
        sa.Column("audit_payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["cancel_record_id"],
            ["order_cancel_records.cancel_record_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.order_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("audit_id"),
        sa.UniqueConstraint(
            "cancel_record_id", "sequence", name="uq_cancel_audit_sequence"
        ),
        sa.UniqueConstraint("audit_hash", name="uq_cancel_audit_hash"),
    )


def downgrade() -> None:
    op.drop_table("order_cancel_audit_records")
    op.drop_table("broker_order_reconciliation_records")
    op.drop_table("order_cancel_events")
    op.drop_table("order_cancel_records")
