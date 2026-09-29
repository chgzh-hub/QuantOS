"""Add the minimal durable portfolio accounting recovery ledger.

Revision ID: 0009_portfolio_risk_recovery
Revises: 0008_risk_authorization_ledger
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009_portfolio_risk_recovery"
down_revision: str | None = "0008_risk_authorization_ledger"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create complete state facts and exact transition-input facts."""
    op.create_table(
        "portfolio_accounting_states",
        sa.Column("state_id", sa.Uuid(), nullable=False),
        sa.Column("portfolio_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("state_hash", sa.String(64), nullable=False),
        sa.Column("accounting_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("policy_id", sa.Uuid(), nullable=False),
        sa.Column("policy_version", sa.String(32), nullable=False),
        sa.Column("policy_hash", sa.String(64), nullable=False),
        sa.Column(
            "state_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "sequence >= 0", name="ck_portfolio_accounting_states_sequence"
        ),
        sa.CheckConstraint(
            "char_length(state_hash) = 64",
            name="ck_portfolio_accounting_states_hash",
        ),
        sa.PrimaryKeyConstraint("state_id"),
        sa.UniqueConstraint(
            "portfolio_id",
            "sequence",
            name="uq_portfolio_accounting_states_portfolio_sequence",
        ),
        sa.UniqueConstraint(
            "state_hash", name="uq_portfolio_accounting_states_state_hash"
        ),
    )
    op.create_index(
        "ix_portfolio_accounting_states_portfolio_id",
        "portfolio_accounting_states",
        ["portfolio_id"],
    )

    op.create_table(
        "portfolio_accounting_transitions",
        sa.Column("transition_id", sa.Uuid(), nullable=False),
        sa.Column("portfolio_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("prior_state_id", sa.Uuid(), nullable=False),
        sa.Column("resulting_state_id", sa.Uuid(), nullable=False),
        sa.Column("prior_state_hash", sa.String(64), nullable=False),
        sa.Column("resulting_state_hash", sa.String(64), nullable=False),
        sa.Column("trade_id", sa.Uuid(), nullable=False),
        sa.Column("trade_hash", sa.String(64), nullable=False),
        sa.Column("accounting_context_hash", sa.String(64), nullable=False),
        sa.Column("policy_hash", sa.String(64), nullable=False),
        sa.Column("transition_hash", sa.String(64), nullable=False),
        sa.Column(
            "trade_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "context_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "policy_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "transition_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "sequence > 0", name="ck_portfolio_accounting_transitions_sequence"
        ),
        sa.CheckConstraint(
            "char_length(transition_hash) = 64",
            name="ck_portfolio_accounting_transitions_hash",
        ),
        sa.ForeignKeyConstraint(
            ["prior_state_id"],
            ["portfolio_accounting_states.state_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["resulting_state_id"],
            ["portfolio_accounting_states.state_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("transition_id"),
        sa.UniqueConstraint(
            "portfolio_id",
            "sequence",
            name="uq_portfolio_accounting_transitions_portfolio_sequence",
        ),
        sa.UniqueConstraint(
            "transition_hash",
            name="uq_portfolio_accounting_transitions_transition_hash",
        ),
        sa.UniqueConstraint(
            "trade_id", name="uq_portfolio_accounting_transitions_trade_id"
        ),
    )
    op.create_index(
        "ix_portfolio_accounting_transitions_portfolio_id",
        "portfolio_accounting_transitions",
        ["portfolio_id"],
    )


def downgrade() -> None:
    """Remove only M3-07 portfolio recovery tables."""
    op.drop_index(
        "ix_portfolio_accounting_transitions_portfolio_id",
        table_name="portfolio_accounting_transitions",
    )
    op.drop_table("portfolio_accounting_transitions")
    op.drop_index(
        "ix_portfolio_accounting_states_portfolio_id",
        table_name="portfolio_accounting_states",
    )
    op.drop_table("portfolio_accounting_states")
