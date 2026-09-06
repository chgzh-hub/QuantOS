"""Add execution-cost provenance and summaries to backtest runs.

Revision ID: 0007_execution_cost_provenance
Revises: 0006_backtest_runtime_provenance
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_execution_cost_provenance"
down_revision: str | None = "0006_backtest_runtime_provenance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ZERO_COST_HASH = "3997817a179929ad94ab50a5d421bc1b0187f043a19a3f127664fb56c6706c5a"
NUMERIC = sa.Numeric(38, 18)


def upgrade() -> None:
    """Backfill historical frictionless runs and add no new business table."""
    columns = (
        sa.Column(
            "execution_cost_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column(
            "execution_cost_hash",
            sa.String(64),
            nullable=False,
            server_default=sa.text(f"'{ZERO_COST_HASH}'"),
        ),
        sa.Column(
            "commission_model",
            sa.String(32),
            nullable=False,
            server_default=sa.text("'none'"),
        ),
        sa.Column(
            "commission_rate",
            NUMERIC,
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "slippage_model",
            sa.String(32),
            nullable=False,
            server_default=sa.text("'none'"),
        ),
        sa.Column(
            "slippage_bps",
            NUMERIC,
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "total_commission",
            NUMERIC,
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "total_slippage_cost",
            NUMERIC,
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "total_execution_cost",
            NUMERIC,
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    for column in columns:
        op.add_column("backtest_runs", column)
    op.create_check_constraint(
        "ck_bt_runs_execution_cost_version",
        "backtest_runs",
        "execution_cost_version = 1",
    )
    op.create_check_constraint(
        "ck_bt_runs_execution_cost_hash",
        "backtest_runs",
        "char_length(execution_cost_hash) = 64",
    )
    op.create_check_constraint(
        "ck_bt_runs_commission_config",
        "backtest_runs",
        "commission_model IN ('none', 'proportional') AND "
        "commission_rate >= 0 AND commission_rate < 1 AND "
        "(commission_model <> 'none' OR commission_rate = 0)",
    )
    op.create_check_constraint(
        "ck_bt_runs_slippage_config",
        "backtest_runs",
        "slippage_model IN ('none', 'bps') AND slippage_bps >= 0 AND "
        "slippage_bps < 10000 AND "
        "(slippage_model <> 'none' OR slippage_bps = 0)",
    )
    op.create_check_constraint(
        "ck_bt_runs_execution_cost_summary",
        "backtest_runs",
        "total_commission >= 0 AND total_slippage_cost >= 0 AND "
        "total_execution_cost = total_commission + total_slippage_cost",
    )
    op.create_index(
        "ix_backtest_runs_execution_cost_hash",
        "backtest_runs",
        ["execution_cost_hash"],
    )
    for column in columns:
        op.alter_column(
            "backtest_runs",
            column.name,
            server_default=None,
        )


def downgrade() -> None:
    """Return exactly to the M1-02 backtest run schema."""
    op.drop_index(
        "ix_backtest_runs_execution_cost_hash",
        table_name="backtest_runs",
    )
    for name in (
        "ck_bt_runs_execution_cost_summary",
        "ck_bt_runs_slippage_config",
        "ck_bt_runs_commission_config",
        "ck_bt_runs_execution_cost_hash",
        "ck_bt_runs_execution_cost_version",
    ):
        op.drop_constraint(name, "backtest_runs", type_="check")
    for name in (
        "total_execution_cost",
        "total_slippage_cost",
        "total_commission",
        "slippage_bps",
        "slippage_model",
        "commission_rate",
        "commission_model",
        "execution_cost_hash",
        "execution_cost_version",
    ):
        op.drop_column("backtest_runs", name)
