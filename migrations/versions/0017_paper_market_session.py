"""Add Paper market-session lifecycle persistence.

Revision ID: 0017_paper_market_session
Revises: 0016_paper_venue_state
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0017_paper_market_session"
down_revision: str | None = "0016_paper_venue_state"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "paper_venue_orders",
        sa.Column("expired_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "paper_market_sessions",
        sa.Column("market_session_id", sa.Uuid(), nullable=False),
        sa.Column("venue_session_id", sa.Uuid(), nullable=False),
        sa.Column("instrument_id", sa.String(128), nullable=False),
        sa.Column("symbol", sa.String(64), nullable=False),
        sa.Column("exchange", sa.String(64), nullable=False),
        sa.Column("session_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("status_sequence", sa.Integer(), nullable=False),
        sa.Column("lifecycle_policy_hash", sa.String(64), nullable=False),
        sa.Column("market_authority_hash", sa.String(64), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scheduled_close_at", sa.DateTime(timezone=True)),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("last_transition_at", sa.DateTime(timezone=True), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["venue_session_id"],
            ["paper_venue_sessions.session_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("market_session_id"),
        sa.UniqueConstraint("session_hash", name="uq_paper_market_session_hash"),
        sa.UniqueConstraint(
            "venue_session_id",
            "instrument_id",
            "session_date",
            "lifecycle_policy_hash",
            name="uq_paper_market_session_semantic",
        ),
    )
    op.create_index(
        "ix_paper_market_sessions_venue_session_id",
        "paper_market_sessions",
        ["venue_session_id"],
    )
    op.create_table(
        "paper_market_session_events",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("market_session_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(48), nullable=False),
        sa.Column("previous_status", sa.String(32), nullable=False),
        sa.Column("new_status", sa.String(32), nullable=False),
        sa.Column("reason_code", sa.String(96), nullable=False),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("event_hash", sa.String(64), nullable=False),
        sa.Column("event_payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["market_session_id"],
            ["paper_market_sessions.market_session_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("event_id"),
        sa.UniqueConstraint(
            "market_session_id",
            "sequence",
            name="uq_paper_market_session_event_sequence",
        ),
        sa.UniqueConstraint(
            "event_hash", name="uq_paper_market_session_event_hash"
        ),
    )
    op.create_index(
        "ix_paper_market_session_events_market_session_id",
        "paper_market_session_events",
        ["market_session_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_paper_market_session_events_market_session_id",
        table_name="paper_market_session_events",
    )
    op.drop_table("paper_market_session_events")
    op.drop_index(
        "ix_paper_market_sessions_venue_session_id",
        table_name="paper_market_sessions",
    )
    op.drop_table("paper_market_sessions")
    op.drop_column("paper_venue_orders", "expired_at")
