"""Add durable simulated paper venue state.

Revision ID: 0016_paper_venue_state
Revises: 0015_execution_recovery
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0016_paper_venue_state"
down_revision: str | None = "0015_execution_recovery"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "paper_venue_sessions",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("venue_identity_hash", sa.String(64), nullable=False),
        sa.Column("paper_account_hash", sa.String(64), nullable=False),
        sa.Column("execution_policy_hash", sa.String(64), nullable=False),
        sa.Column("execution_model_set_hash", sa.String(64), nullable=False),
        sa.Column("market_data_authority_hash", sa.String(64), nullable=False),
        sa.Column("randomness_policy_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("session_hash", sa.String(64), nullable=False),
        sa.Column("session_payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("session_id"),
        sa.UniqueConstraint("session_hash", name="uq_paper_venue_session_hash"),
    )
    op.create_table(
        "paper_venue_orders",
        sa.Column("venue_order_id", sa.String(128), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("client_order_id", sa.String(128), nullable=False),
        sa.Column("local_order_id", sa.Uuid(), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("quantity", sa.Numeric(38, 18), nullable=False),
        sa.Column("filled_quantity", sa.Numeric(38, 18), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("order_hash", sa.String(64), nullable=False),
        sa.Column("order_payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["session_id"], ["paper_venue_sessions.session_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("venue_order_id"),
        sa.UniqueConstraint(
            "session_id", "client_order_id", name="uq_paper_venue_session_client"
        ),
        sa.UniqueConstraint("order_hash", name="uq_paper_venue_order_hash"),
    )
    op.create_index(
        "ix_paper_venue_orders_session_id", "paper_venue_orders", ["session_id"]
    )
    op.create_table(
        "paper_venue_fills",
        sa.Column("paper_fill_id", sa.Uuid(), nullable=False),
        sa.Column("broker_fill_id", sa.String(128), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("venue_order_id", sa.String(128), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("fill_quantity", sa.Numeric(38, 18), nullable=False),
        sa.Column("fill_price", sa.Numeric(38, 18), nullable=False),
        sa.Column("commission", sa.Numeric(38, 18), nullable=False),
        sa.Column("execution_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("market_context_hash", sa.String(64), nullable=False),
        sa.Column("model_provenance_hash", sa.String(64), nullable=False),
        sa.Column("fill_hash", sa.String(64), nullable=False),
        sa.Column("fill_payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["session_id"], ["paper_venue_sessions.session_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["venue_order_id"],
            ["paper_venue_orders.venue_order_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("paper_fill_id"),
        sa.UniqueConstraint(
            "venue_order_id", "sequence", name="uq_paper_venue_fill_sequence"
        ),
        sa.UniqueConstraint("broker_fill_id", name="uq_paper_venue_broker_fill"),
        sa.UniqueConstraint("fill_hash", name="uq_paper_venue_fill_hash"),
    )
    op.create_index(
        "ix_paper_venue_fills_session_id", "paper_venue_fills", ["session_id"]
    )
    op.create_table(
        "paper_venue_events",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("venue_order_id", sa.String(128)),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("before_status", sa.String(32)),
        sa.Column("after_status", sa.String(32), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("effective_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event_hash", sa.String(64), nullable=False),
        sa.Column("event_payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["session_id"], ["paper_venue_sessions.session_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["venue_order_id"],
            ["paper_venue_orders.venue_order_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("event_id"),
        sa.UniqueConstraint(
            "session_id", "sequence", name="uq_paper_venue_event_sequence"
        ),
        sa.UniqueConstraint("event_hash", name="uq_paper_venue_event_hash"),
    )
    op.create_index(
        "ix_paper_venue_events_session_id", "paper_venue_events", ["session_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_paper_venue_events_session_id", table_name="paper_venue_events")
    op.drop_table("paper_venue_events")
    op.drop_index("ix_paper_venue_fills_session_id", table_name="paper_venue_fills")
    op.drop_table("paper_venue_fills")
    op.drop_index("ix_paper_venue_orders_session_id", table_name="paper_venue_orders")
    op.drop_table("paper_venue_orders")
    op.drop_table("paper_venue_sessions")
