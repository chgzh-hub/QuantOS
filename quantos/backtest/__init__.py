"""Deterministic Snapshot-bound backtest simulation foundation."""

from quantos.backtest.clock import BacktestClock
from quantos.backtest.context import BacktestContext
from quantos.backtest.data_feed import BacktestDataFeed, PreparedBacktestData
from quantos.backtest.engine import BacktestEngine, BacktestExecution
from quantos.backtest.exceptions import (
    BacktestAccountingError,
    BacktestConfigurationError,
    BacktestDataNotAvailableError,
    BacktestError,
    BacktestExecutionError,
    BacktestInvariantError,
    BacktestLookaheadError,
    BacktestRiskError,
    BacktestScopeError,
    BacktestSnapshotError,
    BacktestStrategyError,
    BacktestTimeError,
    UnsupportedBacktestIntentError,
    UnsupportedBacktestOrderTypeError,
)
from quantos.backtest.execution import (
    ExecutionOutcome,
    ExecutionSimulator,
    NextBarCloseFillModel,
)
from quantos.backtest.hashing import (
    compute_backtest_config_hash,
    compute_backtest_input_hash,
    compute_backtest_result_hash,
)
from quantos.backtest.models import (
    BacktestConfig,
    BacktestDatasetProvenance,
    BacktestOrderRecord,
    BacktestPortfolioSnapshot,
    BacktestPositionSnapshot,
    BacktestRunInput,
    BacktestRunResult,
    BacktestTraceEntry,
    BacktestTradeRecord,
)
from quantos.backtest.portfolio import CashLedger, PortfolioAccounting
from quantos.backtest.risk import BacktestRiskEvaluation, BacktestRiskGate
from quantos.backtest.service import BacktestService
from quantos.backtest.strategy import BacktestStrategy

__all__ = [
    "BacktestAccountingError",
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
    "BacktestInvariantError",
    "BacktestLookaheadError",
    "BacktestOrderRecord",
    "BacktestPortfolioSnapshot",
    "BacktestPositionSnapshot",
    "BacktestRiskError",
    "BacktestRiskEvaluation",
    "BacktestRiskGate",
    "BacktestRunInput",
    "BacktestRunResult",
    "BacktestScopeError",
    "BacktestService",
    "BacktestSnapshotError",
    "BacktestStrategy",
    "BacktestStrategyError",
    "BacktestTimeError",
    "BacktestTraceEntry",
    "BacktestTradeRecord",
    "CashLedger",
    "ExecutionOutcome",
    "ExecutionSimulator",
    "NextBarCloseFillModel",
    "PortfolioAccounting",
    "PreparedBacktestData",
    "UnsupportedBacktestIntentError",
    "UnsupportedBacktestOrderTypeError",
    "compute_backtest_config_hash",
    "compute_backtest_input_hash",
    "compute_backtest_result_hash",
]
