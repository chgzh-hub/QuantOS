"""Add durable Paper runtime sessions and event ledger.

Revision ID: 0018_paper_runtime
Revises: 0017_paper_market_session
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0018_paper_runtime"
down_revision: str | None = "0017_paper_market_session"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "paper_runtime_sessions",
        sa.Column("runtime_session_id", sa.Uuid(), nullable=False),
        sa.Column("venue_session_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("status_sequence", sa.Integer(), nullable=False),
        sa.Column("runtime_policy_hash", sa.String(64), nullable=False),
        sa.Column("last_semantic_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("runtime_hash", sa.String(64), nullable=False),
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
        sa.PrimaryKeyConstraint("runtime_session_id"),
        sa.UniqueConstraint("runtime_hash", name="uq_paper_runtime_session_hash"),
    )
    op.create_index(
        "ix_paper_runtime_sessions_venue_session_id",
        "paper_runtime_sessions",
        ["venue_session_id"],
    )
    op.create_table(
        "paper_runtime_events",
        sa.Column("runtime_event_id", sa.Uuid(), nullable=False),
        sa.Column("runtime_session_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("semantic_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("correlation_identity", sa.String(256), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("event_hash", sa.String(64), nullable=False),
        sa.Column("processing_status", sa.String(32), nullable=False),
        sa.Column("processing_attempt", sa.Integer(), nullable=False),
        sa.Column("result_hash", sa.String(64)),
        sa.Column("event_payload", postgresql.JSONB(), nullable=False),
        sa.Column("record_payload", postgresql.JSONB(), nullable=False),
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
            ["runtime_session_id"],
            ["paper_runtime_sessions.runtime_session_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("runtime_event_id"),
        sa.UniqueConstraint(
            "runtime_session_id",
            "sequence",
            name="uq_paper_runtime_event_sequence",
        ),
        sa.UniqueConstraint("event_hash", name="uq_paper_runtime_event_hash"),
    )
    op.create_index(
        "ix_paper_runtime_events_runtime_session_id",
        "paper_runtime_events",
        ["runtime_session_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_paper_runtime_events_runtime_session_id",
        table_name="paper_runtime_events",
    )
    op.drop_table("paper_runtime_events")
    op.drop_index(
        "ix_paper_runtime_sessions_venue_session_id",
        table_name="paper_runtime_sessions",
    )
    op.drop_table("paper_runtime_sessions")
