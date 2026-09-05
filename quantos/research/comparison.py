"""Deterministic factual comparison and experiment identities."""

import hashlib
from decimal import Decimal
from uuid import UUID

from quantos.backtest import BacktestConfig, BacktestMetrics
from quantos.backtest.hashing import compute_backtest_config_hash
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.models import (
    ResearchComparison,
    ResearchCountComparison,
    ResearchMetricComparison,
)


def _metric(
    strategy: Decimal | None,
    benchmark: Decimal | None,
) -> ResearchMetricComparison:
    delta = None if strategy is None or benchmark is None else strategy - benchmark
    return ResearchMetricComparison(
        strategy_value=strategy,
        benchmark_value=benchmark,
        delta=delta,
    )


def compare_research_metrics(
    strategy: BacktestMetrics,
    benchmark: BacktestMetrics,
) -> ResearchComparison:
    """Compare named facts without scoring or automatic conclusions."""
    return ResearchComparison(
        total_return=_metric(strategy.total_return, benchmark.total_return),
        annualized_return=_metric(
            strategy.annualized_return, benchmark.annualized_return
        ),
        max_drawdown=_metric(strategy.max_drawdown, benchmark.max_drawdown),
        annualized_volatility=_metric(
            strategy.annualized_volatility,
            benchmark.annualized_volatility,
        ),
        sharpe_ratio=_metric(strategy.sharpe_ratio, benchmark.sharpe_ratio),
        turnover=_metric(strategy.turnover, benchmark.turnover),
        trades_count=ResearchCountComparison(
            strategy_value=strategy.trades_count,
            benchmark_value=benchmark.trades_count,
            delta=strategy.trades_count - benchmark.trades_count,
        ),
    )


def compute_experiment_input_hash(
    *,
    strategy_input_hash: str,
    benchmark_input_hash: str,
    dataset_snapshot_id: UUID,
    dataset_snapshot_hash: str,
    config: BacktestConfig,
) -> str:
    """Hash fixed comparison inputs while excluding Run and Experiment IDs."""
    payload = {
        "benchmark_input_hash": benchmark_input_hash,
        "config_hash": compute_backtest_config_hash(config),
        "dataset_snapshot_hash": dataset_snapshot_hash,
        "dataset_snapshot_id": str(dataset_snapshot_id),
        "strategy_input_hash": strategy_input_hash,
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def compute_experiment_result_hash(
    *,
    strategy_result_hash: str,
    benchmark_result_hash: str,
    strategy_metrics_hash: str,
    benchmark_metrics_hash: str,
    comparison: ResearchComparison,
) -> str:
    """Hash behavior and metrics without random run identities."""
    payload = {
        "benchmark_metrics_hash": benchmark_metrics_hash,
        "benchmark_result_hash": benchmark_result_hash,
        "comparison": comparison.model_dump(mode="json"),
        "strategy_metrics_hash": strategy_metrics_hash,
        "strategy_result_hash": strategy_result_hash,
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
