"""Add broker fill to core Trade foundation.

Revision ID: 0013_fill_trade_foundation
Revises: 0012_broker_submission
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013_fill_trade_foundation"
down_revision: str | None = "0012_broker_submission"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "broker_fill_events",
        sa.Column("fill_event_id", sa.Uuid(), nullable=False),
        sa.Column("fill_identity_hash", sa.String(64), nullable=False),
        sa.Column("adapter_identity_hash", sa.String(64), nullable=False),
        sa.Column("client_order_id", sa.String(128), nullable=False),
        sa.Column("broker_order_id", sa.String(255), nullable=False),
        sa.Column("broker_fill_id", sa.String(255), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("symbol", sa.String(64), nullable=False),
        sa.Column("side", sa.String(16), nullable=False),
        sa.Column("fill_quantity", sa.Numeric(38, 18), nullable=False),
        sa.Column("fill_price", sa.Numeric(38, 18), nullable=False),
        sa.Column("commission", sa.Numeric(38, 18), nullable=False),
        sa.Column("fill_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("broker_sequence", sa.Integer()),
        sa.Column("event_hash", sa.String(64), nullable=False),
        sa.Column("event_payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "fill_quantity > 0", name="ck_broker_fill_quantity_positive"
        ),
        sa.CheckConstraint("fill_price > 0", name="ck_broker_fill_price_positive"),
        sa.CheckConstraint(
            "commission >= 0", name="ck_broker_fill_commission_nonnegative"
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.order_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("fill_event_id"),
        sa.UniqueConstraint("fill_identity_hash", name="uq_broker_fill_identity"),
        sa.UniqueConstraint("event_hash", name="uq_broker_fill_event_hash"),
        sa.UniqueConstraint(
            "adapter_identity_hash",
            "broker_order_id",
            "broker_fill_id",
            name="uq_broker_fill_broker_identity",
        ),
    )
    op.create_table(
        "trade_execution_links",
        sa.Column("link_id", sa.Uuid(), nullable=False),
        sa.Column("trade_id", sa.Uuid(), nullable=False),
        sa.Column("fill_event_id", sa.Uuid(), nullable=False),
        sa.Column("fill_identity_hash", sa.String(64), nullable=False),
        sa.Column("broker_fill_id", sa.String(255), nullable=False),
        sa.Column("broker_order_id", sa.String(255), nullable=False),
        sa.Column("client_order_id", sa.String(128), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("execution_attempt_id", sa.Uuid(), nullable=False),
        sa.Column("execution_request_id", sa.Uuid(), nullable=False),
        sa.Column("authorization_id", sa.Uuid(), nullable=False),
        sa.Column("link_hash", sa.String(64), nullable=False),
        sa.Column("link_payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["trade_id"], ["trades.trade_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["fill_event_id"], ["broker_fill_events.fill_event_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.order_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("link_id"),
        sa.UniqueConstraint("trade_id", name="uq_trade_execution_link_trade"),
        sa.UniqueConstraint("fill_event_id", name="uq_trade_execution_link_fill"),
        sa.UniqueConstraint(
            "fill_identity_hash", name="uq_trade_execution_link_fill_identity"
        ),
        sa.UniqueConstraint("link_hash", name="uq_trade_execution_link_hash"),
    )
    op.create_table(
        "fill_processing_records",
        sa.Column("processing_record_id", sa.Uuid(), nullable=False),
        sa.Column("fill_event_id", sa.Uuid(), nullable=False),
        sa.Column("fill_identity_hash", sa.String(64), nullable=False),
        sa.Column("trade_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("lifecycle_event_identity", sa.String(255), nullable=False),
        sa.Column("accounting_transition_id", sa.Uuid(), nullable=False),
        sa.Column("accounting_transition_hash", sa.String(64), nullable=False),
        sa.Column("result_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("record_hash", sa.String(64), nullable=False),
        sa.Column("record_payload", postgresql.JSONB(), nullable=False),
        sa.Column("result_payload", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(
            ["fill_event_id"], ["broker_fill_events.fill_event_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["trade_id"], ["trades.trade_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["accounting_transition_id"],
            ["portfolio_accounting_transitions.transition_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("processing_record_id"),
        sa.UniqueConstraint("fill_event_id", name="uq_fill_processing_fill"),
        sa.UniqueConstraint("fill_identity_hash", name="uq_fill_processing_identity"),
        sa.UniqueConstraint("trade_id", name="uq_fill_processing_trade"),
        sa.UniqueConstraint("record_hash", name="uq_fill_processing_record_hash"),
    )
    op.create_table(
        "fill_execution_audit_records",
        sa.Column("audit_id", sa.Uuid(), nullable=False),
        sa.Column("fill_event_id", sa.Uuid(), nullable=False),
        sa.Column("trade_id", sa.Uuid(), nullable=False),
        sa.Column("fill_identity_hash", sa.String(64), nullable=False),
        sa.Column("adapter_identity_hash", sa.String(64), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("submission_record_id", sa.Uuid(), nullable=False),
        sa.Column("lifecycle_event_identity", sa.String(255), nullable=False),
        sa.Column("accounting_transition_id", sa.Uuid(), nullable=False),
        sa.Column("processing_result_hash", sa.String(64), nullable=False),
        sa.Column("audit_hash", sa.String(64), nullable=False),
        sa.Column("audit_payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["fill_event_id"], ["broker_fill_events.fill_event_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["trade_id"], ["trades.trade_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.order_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["submission_record_id"],
            ["order_submission_records.submission_record_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["accounting_transition_id"],
            ["portfolio_accounting_transitions.transition_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("audit_id"),
        sa.UniqueConstraint("fill_event_id", name="uq_fill_execution_audit_fill"),
        sa.UniqueConstraint("trade_id", name="uq_fill_execution_audit_trade"),
        sa.UniqueConstraint("audit_hash", name="uq_fill_execution_audit_hash"),
    )


def downgrade() -> None:
    op.drop_table("fill_execution_audit_records")
    op.drop_table("fill_processing_records")
    op.drop_table("trade_execution_links")
    op.drop_table("broker_fill_events")
