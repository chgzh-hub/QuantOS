"""Create immutable backtest run, metrics, and artifact metadata.

Revision ID: 0005_backtest_results
Revises: 0004_strategy_governance
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_backtest_results"
down_revision: str | None = "0004_strategy_governance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create exactly the three M0-19 backtest result tables."""
    op.create_table(
        "backtest_runs",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("strategy_id", sa.Uuid(), nullable=False),
        sa.Column("strategy_version", sa.String(32), nullable=False),
        sa.Column("strategy_version_id", sa.Uuid(), nullable=False),
        sa.Column("strategy_spec_hash", sa.String(64), nullable=False),
        sa.Column("strategy_code_hash", sa.String(64), nullable=False),
        sa.Column("git_commit", sa.String(40), nullable=False),
        sa.Column("dataset_snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("dataset_snapshot_hash", sa.String(64), nullable=False),
        sa.Column("config_hash", sa.String(64), nullable=False),
        sa.Column("input_hash", sa.String(64), nullable=False),
        sa.Column("result_hash", sa.String(64), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_bars", sa.Integer(), nullable=False),
        sa.Column("trades_count", sa.Integer(), nullable=False),
        sa.Column("error_code", sa.String(128), nullable=True),
        sa.Column("safe_error_message", sa.String(1024), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(strategy_spec_hash) = 64",
            name="ck_bt_runs_strategy_spec_hash",
        ),
        sa.CheckConstraint(
            "char_length(strategy_code_hash) = 64",
            name="ck_bt_runs_strategy_code_hash",
        ),
        sa.CheckConstraint(
            "char_length(git_commit) = 40", name="ck_bt_runs_git_commit"
        ),
        sa.CheckConstraint(
            "char_length(dataset_snapshot_hash) = 64",
            name="ck_bt_runs_snapshot_hash",
        ),
        sa.CheckConstraint(
            "char_length(config_hash) = 64", name="ck_bt_runs_config_hash"
        ),
        sa.CheckConstraint(
            "char_length(input_hash) = 64", name="ck_bt_runs_input_hash"
        ),
        sa.CheckConstraint(
            "result_hash IS NULL OR char_length(result_hash) = 64",
            name="ck_bt_runs_result_hash",
        ),
        sa.CheckConstraint("processed_bars >= 0", name="ck_bt_runs_processed_bars"),
        sa.CheckConstraint("trades_count >= 0", name="ck_bt_runs_trades_count"),
        sa.ForeignKeyConstraint(
            ["strategy_version_id"],
            ["strategy_versions.strategy_version_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("run_id"),
    )
    op.create_index("ix_backtest_runs_input_hash", "backtest_runs", ["input_hash"])
    op.create_index(
        "ix_backtest_runs_strategy_version",
        "backtest_runs",
        ["strategy_version_id"],
    )
    op.create_index(
        "ix_backtest_runs_snapshot", "backtest_runs", ["dataset_snapshot_id"]
    )
    op.create_index("ix_backtest_runs_status", "backtest_runs", ["status"])
    op.create_index("ix_backtest_runs_created_at", "backtest_runs", ["created_at"])

    op.create_table(
        "backtest_metrics",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("analytics_version", sa.Integer(), nullable=False),
        sa.Column("total_return", sa.Numeric(38, 18), nullable=False),
        sa.Column("annualized_return", sa.Numeric(38, 18), nullable=True),
        sa.Column("max_drawdown", sa.Numeric(38, 18), nullable=False),
        sa.Column("annualized_volatility", sa.Numeric(38, 18), nullable=True),
        sa.Column("sharpe_ratio", sa.Numeric(38, 18), nullable=True),
        sa.Column("trades_count", sa.Integer(), nullable=False),
        sa.Column("closed_trade_events", sa.Integer(), nullable=False),
        sa.Column("winning_trades", sa.Integer(), nullable=False),
        sa.Column("losing_trades", sa.Integer(), nullable=False),
        sa.Column("breakeven_trades", sa.Integer(), nullable=False),
        sa.Column("win_rate", sa.Numeric(38, 18), nullable=True),
        sa.Column("turnover", sa.Numeric(38, 18), nullable=True),
        sa.Column("start_equity", sa.Numeric(38, 18), nullable=False),
        sa.Column("end_equity", sa.Numeric(38, 18), nullable=False),
        sa.Column("annualized_return_reason", sa.String(128), nullable=True),
        sa.Column("volatility_reason", sa.String(128), nullable=True),
        sa.Column("sharpe_reason", sa.String(128), nullable=True),
        sa.Column("metrics_hash", sa.String(64), nullable=False),
        sa.CheckConstraint("analytics_version > 0", name="ck_bt_metrics_version"),
        sa.CheckConstraint("trades_count >= 0", name="ck_bt_metrics_trades"),
        sa.CheckConstraint("closed_trade_events >= 0", name="ck_bt_metrics_closed"),
        sa.CheckConstraint("winning_trades >= 0", name="ck_bt_metrics_wins"),
        sa.CheckConstraint("losing_trades >= 0", name="ck_bt_metrics_losses"),
        sa.CheckConstraint("breakeven_trades >= 0", name="ck_bt_metrics_breakeven"),
        sa.CheckConstraint(
            "win_rate IS NULL OR (win_rate >= 0 AND win_rate <= 1)",
            name="ck_bt_metrics_win_rate",
        ),
        sa.CheckConstraint(
            "turnover IS NULL OR turnover >= 0", name="ck_bt_metrics_turnover"
        ),
        sa.CheckConstraint("char_length(metrics_hash) = 64", name="ck_bt_metrics_hash"),
        sa.ForeignKeyConstraint(
            ["run_id"], ["backtest_runs.run_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("run_id"),
    )

    op.create_table(
        "backtest_artifacts",
        sa.Column("artifact_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("artifact_type", sa.String(32), nullable=False),
        sa.Column("relative_path", sa.String(512), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("record_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("relative_path <> ''", name="ck_bt_artifacts_path"),
        sa.CheckConstraint(
            "char_length(content_hash) = 64", name="ck_bt_artifacts_hash"
        ),
        sa.CheckConstraint("schema_version > 0", name="ck_bt_artifacts_version"),
        sa.CheckConstraint("record_count > 0", name="ck_bt_artifacts_records"),
        sa.ForeignKeyConstraint(
            ["run_id"], ["backtest_runs.run_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("artifact_id"),
        sa.UniqueConstraint("relative_path"),
    )
    op.create_index("ix_backtest_artifacts_run_id", "backtest_artifacts", ["run_id"])


def downgrade() -> None:
    """Remove only the three M0-19 backtest result tables."""
    op.drop_index("ix_backtest_artifacts_run_id", table_name="backtest_artifacts")
    op.drop_table("backtest_artifacts")
    op.drop_table("backtest_metrics")
    op.drop_index("ix_backtest_runs_created_at", table_name="backtest_runs")
    op.drop_index("ix_backtest_runs_status", table_name="backtest_runs")
    op.drop_index("ix_backtest_runs_snapshot", table_name="backtest_runs")
    op.drop_index("ix_backtest_runs_strategy_version", table_name="backtest_runs")
    op.drop_index("ix_backtest_runs_input_hash", table_name="backtest_runs")
    op.drop_table("backtest_runs")
