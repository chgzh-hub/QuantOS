"""SQLAlchemy models for immutable backtest result metadata."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from quantos.db.base import Base

METRIC_NUMERIC = Numeric(38, 18)


class BacktestRunORM(Base):
    """One terminal deterministic execution instance and its provenance."""

    __tablename__ = "backtest_runs"
    __table_args__ = (
        CheckConstraint(
            "char_length(strategy_spec_hash) = 64",
            name="ck_bt_runs_strategy_spec_hash",
        ),
        CheckConstraint(
            "char_length(strategy_code_hash) = 64",
            name="ck_bt_runs_strategy_code_hash",
        ),
        CheckConstraint("char_length(git_commit) = 40", name="ck_bt_runs_git_commit"),
        CheckConstraint(
            "input_hash_version >= 1",
            name="ck_bt_runs_input_hash_version",
        ),
        CheckConstraint(
            "(input_hash_version = 1 AND runtime_id IS NULL AND "
            "runtime_version IS NULL AND runtime_parameter_hash IS NULL) OR "
            "(input_hash_version >= 2 AND runtime_id IS NOT NULL AND "
            "runtime_version IS NOT NULL AND runtime_parameter_hash IS NOT NULL)",
            name="ck_bt_runs_runtime_provenance",
        ),
        CheckConstraint(
            "runtime_parameter_hash IS NULL OR "
            "char_length(runtime_parameter_hash) = 64",
            name="ck_bt_runs_runtime_parameter_hash",
        ),
        CheckConstraint(
            "execution_cost_version = 1",
            name="ck_bt_runs_execution_cost_version",
        ),
        CheckConstraint(
            "char_length(execution_cost_hash) = 64",
            name="ck_bt_runs_execution_cost_hash",
        ),
        CheckConstraint(
            "commission_model IN ('none', 'proportional') AND "
            "commission_rate >= 0 AND commission_rate < 1 AND "
            "(commission_model <> 'none' OR commission_rate = 0)",
            name="ck_bt_runs_commission_config",
        ),
        CheckConstraint(
            "slippage_model IN ('none', 'bps') AND slippage_bps >= 0 AND "
            "slippage_bps < 10000 AND "
            "(slippage_model <> 'none' OR slippage_bps = 0)",
            name="ck_bt_runs_slippage_config",
        ),
        CheckConstraint(
            "total_commission >= 0 AND total_slippage_cost >= 0 AND "
            "total_execution_cost = total_commission + total_slippage_cost",
            name="ck_bt_runs_execution_cost_summary",
        ),
        CheckConstraint(
            "char_length(dataset_snapshot_hash) = 64",
            name="ck_bt_runs_snapshot_hash",
        ),
        CheckConstraint("char_length(config_hash) = 64", name="ck_bt_runs_config_hash"),
        CheckConstraint("char_length(input_hash) = 64", name="ck_bt_runs_input_hash"),
        CheckConstraint(
            "result_hash IS NULL OR char_length(result_hash) = 64",
            name="ck_bt_runs_result_hash",
        ),
        CheckConstraint("processed_bars >= 0", name="ck_bt_runs_processed_bars"),
        CheckConstraint("trades_count >= 0", name="ck_bt_runs_trades_count"),
        Index("ix_backtest_runs_input_hash", "input_hash"),
        Index("ix_backtest_runs_execution_cost_hash", "execution_cost_hash"),
        Index("ix_backtest_runs_strategy_version", "strategy_version_id"),
        Index("ix_backtest_runs_snapshot", "dataset_snapshot_id"),
        Index("ix_backtest_runs_status", "status"),
        Index("ix_backtest_runs_created_at", "created_at"),
    )

    run_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    strategy_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    strategy_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("strategy_versions.strategy_version_id", ondelete="RESTRICT"),
        nullable=False,
    )
    strategy_spec_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    strategy_code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    git_commit: Mapped[str] = mapped_column(String(40), nullable=False)
    input_hash_version: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    runtime_id: Mapped[str | None] = mapped_column(String(128))
    runtime_version: Mapped[str | None] = mapped_column(String(32))
    runtime_parameter_hash: Mapped[str | None] = mapped_column(String(64))
    execution_cost_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1
    )
    execution_cost_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    commission_model: Mapped[str] = mapped_column(String(32), nullable=False)
    commission_rate: Mapped[Decimal] = mapped_column(METRIC_NUMERIC, nullable=False)
    slippage_model: Mapped[str] = mapped_column(String(32), nullable=False)
    slippage_bps: Mapped[Decimal] = mapped_column(METRIC_NUMERIC, nullable=False)
    dataset_snapshot_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    dataset_snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    result_hash: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    finished_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    processed_bars: Mapped[int] = mapped_column(Integer, nullable=False)
    trades_count: Mapped[int] = mapped_column(Integer, nullable=False)
    total_commission: Mapped[Decimal] = mapped_column(METRIC_NUMERIC, nullable=False)
    total_slippage_cost: Mapped[Decimal] = mapped_column(METRIC_NUMERIC, nullable=False)
    total_execution_cost: Mapped[Decimal] = mapped_column(
        METRIC_NUMERIC, nullable=False
    )
    error_code: Mapped[str | None] = mapped_column(String(128))
    safe_error_message: Mapped[str | None] = mapped_column(String(1024))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class BacktestMetricsORM(Base):
    """One versioned metrics interpretation per successful backtest run."""

    __tablename__ = "backtest_metrics"
    __table_args__ = (
        CheckConstraint("analytics_version > 0", name="ck_bt_metrics_version"),
        CheckConstraint("trades_count >= 0", name="ck_bt_metrics_trades"),
        CheckConstraint("closed_trade_events >= 0", name="ck_bt_metrics_closed"),
        CheckConstraint("winning_trades >= 0", name="ck_bt_metrics_wins"),
        CheckConstraint("losing_trades >= 0", name="ck_bt_metrics_losses"),
        CheckConstraint("breakeven_trades >= 0", name="ck_bt_metrics_breakeven"),
        CheckConstraint(
            "win_rate IS NULL OR (win_rate >= 0 AND win_rate <= 1)",
            name="ck_bt_metrics_win_rate",
        ),
        CheckConstraint(
            "turnover IS NULL OR turnover >= 0", name="ck_bt_metrics_turnover"
        ),
        CheckConstraint("char_length(metrics_hash) = 64", name="ck_bt_metrics_hash"),
    )

    run_id: Mapped[UUID] = mapped_column(
        ForeignKey("backtest_runs.run_id", ondelete="RESTRICT"), primary_key=True
    )
    analytics_version: Mapped[int] = mapped_column(Integer, nullable=False)
    total_return: Mapped[Decimal] = mapped_column(METRIC_NUMERIC, nullable=False)
    annualized_return: Mapped[Decimal | None] = mapped_column(METRIC_NUMERIC)
    max_drawdown: Mapped[Decimal] = mapped_column(METRIC_NUMERIC, nullable=False)
    annualized_volatility: Mapped[Decimal | None] = mapped_column(METRIC_NUMERIC)
    sharpe_ratio: Mapped[Decimal | None] = mapped_column(METRIC_NUMERIC)
    trades_count: Mapped[int] = mapped_column(Integer, nullable=False)
    closed_trade_events: Mapped[int] = mapped_column(Integer, nullable=False)
    winning_trades: Mapped[int] = mapped_column(Integer, nullable=False)
    losing_trades: Mapped[int] = mapped_column(Integer, nullable=False)
    breakeven_trades: Mapped[int] = mapped_column(Integer, nullable=False)
    win_rate: Mapped[Decimal | None] = mapped_column(METRIC_NUMERIC)
    turnover: Mapped[Decimal | None] = mapped_column(METRIC_NUMERIC)
    start_equity: Mapped[Decimal] = mapped_column(METRIC_NUMERIC, nullable=False)
    end_equity: Mapped[Decimal] = mapped_column(METRIC_NUMERIC, nullable=False)
    annualized_return_reason: Mapped[str | None] = mapped_column(String(128))
    volatility_reason: Mapped[str | None] = mapped_column(String(128))
    sharpe_reason: Mapped[str | None] = mapped_column(String(128))
    metrics_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class BacktestArtifactORM(Base):
    """Registry row for an immutable file below the backtest artifact root."""

    __tablename__ = "backtest_artifacts"
    __table_args__ = (
        CheckConstraint("relative_path <> ''", name="ck_bt_artifacts_path"),
        CheckConstraint("char_length(content_hash) = 64", name="ck_bt_artifacts_hash"),
        CheckConstraint("schema_version > 0", name="ck_bt_artifacts_version"),
        CheckConstraint("record_count > 0", name="ck_bt_artifacts_records"),
        Index("ix_backtest_artifacts_run_id", "run_id"),
    )

    artifact_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    run_id: Mapped[UUID] = mapped_column(
        ForeignKey("backtest_runs.run_id", ondelete="RESTRICT"), nullable=False
    )
    artifact_type: Mapped[str] = mapped_column(String(32), nullable=False)
    relative_path: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False)
    record_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
