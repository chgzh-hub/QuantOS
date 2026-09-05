"""Add versioned strategy runtime provenance to backtest runs.

Revision ID: 0006_backtest_runtime_provenance
Revises: 0005_backtest_results
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_backtest_runtime_provenance"
down_revision: str | None = "0005_backtest_results"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add auditable runtime identity without creating another business table."""
    op.add_column(
        "backtest_runs",
        sa.Column(
            "input_hash_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
    )
    op.add_column(
        "backtest_runs",
        sa.Column("runtime_id", sa.String(128), nullable=True),
    )
    op.add_column(
        "backtest_runs",
        sa.Column("runtime_version", sa.String(32), nullable=True),
    )
    op.add_column(
        "backtest_runs",
        sa.Column("runtime_parameter_hash", sa.String(64), nullable=True),
    )
    op.create_check_constraint(
        "ck_bt_runs_input_hash_version",
        "backtest_runs",
        "input_hash_version >= 1",
    )
    op.create_check_constraint(
        "ck_bt_runs_runtime_provenance",
        "backtest_runs",
        "(input_hash_version = 1 AND runtime_id IS NULL AND "
        "runtime_version IS NULL AND runtime_parameter_hash IS NULL) OR "
        "(input_hash_version >= 2 AND runtime_id IS NOT NULL AND "
        "runtime_version IS NOT NULL AND runtime_parameter_hash IS NOT NULL)",
    )
    op.create_check_constraint(
        "ck_bt_runs_runtime_parameter_hash",
        "backtest_runs",
        "runtime_parameter_hash IS NULL OR "
        "char_length(runtime_parameter_hash) = 64",
    )
    op.alter_column(
        "backtest_runs",
        "input_hash_version",
        server_default=None,
    )


def downgrade() -> None:
    """Return exactly to the M0-19 backtest run schema."""
    op.drop_constraint(
        "ck_bt_runs_runtime_parameter_hash",
        "backtest_runs",
        type_="check",
    )
    op.drop_constraint(
        "ck_bt_runs_runtime_provenance",
        "backtest_runs",
        type_="check",
    )
    op.drop_constraint(
        "ck_bt_runs_input_hash_version",
        "backtest_runs",
        type_="check",
    )
    op.drop_column("backtest_runs", "runtime_parameter_hash")
    op.drop_column("backtest_runs", "runtime_version")
    op.drop_column("backtest_runs", "runtime_id")
    op.drop_column("backtest_runs", "input_hash_version")
