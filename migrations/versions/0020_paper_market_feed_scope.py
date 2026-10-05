"""Paper operational feed/scope semantic persistence (no activation)."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0020_paper_market_feed_scope"
down_revision = "0019_paper_activation_governance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "paper_instrument_allowlists",
        sa.Column("allowlist_hash", sa.String(64), primary_key=True),
        sa.Column("allowlist_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("allowlist_id", "version", name="uq_feed_scope_version"),
    )
    op.create_table(
        "paper_market_feed_sessions",
        sa.Column("feed_session_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "allowlist_hash",
            sa.String(64),
            sa.ForeignKey(
                "paper_instrument_allowlists.allowlist_hash", ondelete="RESTRICT"
            ),
            nullable=False,
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("session_hash", sa.String(64), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_table(
        "paper_market_feed_audits",
        sa.Column("audit_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "feed_session_id",
            sa.Uuid(),
            sa.ForeignKey(
                "paper_market_feed_sessions.feed_session_id", ondelete="RESTRICT"
            ),
            nullable=False,
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("record_hash", sa.String(64), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "feed_session_id", "revision", name="uq_feed_audit_revision"
        ),
    )


def downgrade() -> None:
    op.drop_table("paper_market_feed_audits")
    op.drop_table("paper_market_feed_sessions")
    op.drop_table("paper_instrument_allowlists")
