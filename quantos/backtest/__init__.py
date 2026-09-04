"""Deterministic Snapshot-bound backtest foundation."""

from quantos.backtest.clock import BacktestClock
from quantos.backtest.context import BacktestContext
from quantos.backtest.data_feed import BacktestDataFeed, PreparedBacktestData
from quantos.backtest.engine import BacktestEngine, BacktestExecution
from quantos.backtest.exceptions import (
    BacktestConfigurationError,
    BacktestDataNotAvailableError,
    BacktestError,
    BacktestExecutionError,
    BacktestLookaheadError,
    BacktestScopeError,
    BacktestSnapshotError,
    BacktestStrategyError,
    BacktestTimeError,
)
from quantos.backtest.hashing import (
    compute_backtest_config_hash,
    compute_backtest_input_hash,
    compute_backtest_result_hash,
)
from quantos.backtest.models import (
    BacktestConfig,
    BacktestDatasetProvenance,
    BacktestRunInput,
    BacktestRunResult,
    BacktestTraceEntry,
)
from quantos.backtest.service import BacktestService
from quantos.backtest.strategy import BacktestStrategy

__all__ = [
    "BacktestClock",
    "BacktestConfig",
    "BacktestConfigurationError",
    "BacktestContext",
    "BacktestDataFeed",
    "BacktestDataNotAvailableError",
    "BacktestDatasetProvenance",
    "BacktestEngine",
    "BacktestError",
    "BacktestExecution",
    "BacktestExecutionError",
    "BacktestLookaheadError",
    "BacktestRunInput",
    "BacktestRunResult",
    "BacktestScopeError",
    "BacktestService",
    "BacktestSnapshotError",
    "BacktestStrategy",
    "BacktestStrategyError",
    "BacktestTimeError",
    "BacktestTraceEntry",
    "PreparedBacktestData",
    "compute_backtest_config_hash",
    "compute_backtest_input_hash",
    "compute_backtest_result_hash",
]
