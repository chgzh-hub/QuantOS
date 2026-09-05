"""Research experiment, comparison, and deterministic hash tests."""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from quantos.backtest import BacktestMetrics
from quantos.research import (
    ResearchExperiment,
    ResearchExperimentResult,
    ResearchExperimentStatus,
    compare_research_metrics,
    compute_experiment_input_hash,
    compute_experiment_result_hash,
)
from tests.unit.backtest.helpers import make_config

UTC = timezone.utc


def metrics(
    *,
    run_id: UUID | None = None,
    total_return: str,
    annualized_return: str,
    max_drawdown: str,
    volatility: str,
    sharpe: str | None,
    turnover: str,
    trades_count: int,
    hash_digit: str,
) -> BacktestMetrics:
    return BacktestMetrics(
        run_id=run_id or uuid4(),
        total_return=Decimal(total_return),
        annualized_return=Decimal(annualized_return),
        max_drawdown=Decimal(max_drawdown),
        annualized_volatility=Decimal(volatility),
        sharpe_ratio=None if sharpe is None else Decimal(sharpe),
        trades_count=trades_count,
        closed_trade_events=0,
        winning_trades=0,
        losing_trades=0,
        breakeven_trades=0,
        win_rate=None,
        turnover=Decimal(turnover),
        start_equity=Decimal("1000"),
        end_equity=Decimal("1010"),
        sharpe_reason=None if sharpe is not None else "zero_return_variance",
        metrics_hash=hash_digit * 64,
    )


def experiment(**changes: object) -> ResearchExperiment:
    values: dict[str, object] = {
        "name": "Synthetic baseline comparison",
        "created_at": datetime(2026, 1, 5, tzinfo=UTC),
        "created_by": "human:researcher",
        "strategy_version_id": UUID(int=1),
        "benchmark_strategy_version_id": UUID(int=2),
        "dataset_snapshot_id": UUID(int=3),
        "backtest_config": make_config(),
        "hypothesis": "Transparent synthetic research hypothesis.",
    }
    values.update(changes)
    return ResearchExperiment.model_validate(values)


def test_experiment_is_frozen_utc_planned_and_uses_distinct_versions() -> None:
    value = experiment()

    assert value.status is ResearchExperimentStatus.PLANNED
    assert value.created_at.tzinfo is not None
    with pytest.raises(ValidationError):
        value.name = "changed"
    with pytest.raises(ValidationError, match="distinct"):
        experiment(benchmark_strategy_version_id=UUID(int=1))
    with pytest.raises(ValidationError):
        experiment(created_at=datetime(2026, 1, 5))


def test_metric_comparison_preserves_decimal_none_and_drawdown_sign() -> None:
    strategy = metrics(
        total_return="0.02",
        annualized_return="0.1",
        max_drawdown="-0.10",
        volatility="0.2",
        sharpe=None,
        turnover="0.3",
        trades_count=2,
        hash_digit="1",
    )
    benchmark = metrics(
        total_return="-0.01",
        annualized_return="-0.05",
        max_drawdown="-0.30",
        volatility="0.4",
        sharpe="-1",
        turnover="0.1",
        trades_count=1,
        hash_digit="2",
    )

    comparison = compare_research_metrics(strategy, benchmark)

    assert comparison.total_return.delta == Decimal("0.03")
    assert comparison.max_drawdown.delta == Decimal("0.20")
    assert comparison.sharpe_ratio.strategy_value is None
    assert comparison.sharpe_ratio.delta is None
    assert comparison.trades_count.delta == 1
    assert not hasattr(comparison, "better")


def test_experiment_hashes_exclude_random_run_ids_and_result_is_frozen() -> None:
    declaration = experiment()
    strategy = metrics(
        total_return="0.02",
        annualized_return="0.1",
        max_drawdown="-0.1",
        volatility="0.2",
        sharpe="1",
        turnover="0.3",
        trades_count=2,
        hash_digit="1",
    )
    benchmark = metrics(
        total_return="0.01",
        annualized_return="0.05",
        max_drawdown="-0.2",
        volatility="0.3",
        sharpe="0.5",
        turnover="0.1",
        trades_count=1,
        hash_digit="2",
    )
    comparison = compare_research_metrics(strategy, benchmark)
    input_hash = compute_experiment_input_hash(
        strategy_input_hash="3" * 64,
        benchmark_input_hash="4" * 64,
        dataset_snapshot_id=declaration.dataset_snapshot_id,
        dataset_snapshot_hash="5" * 64,
        config=declaration.backtest_config,
    )
    result_hash = compute_experiment_result_hash(
        strategy_result_hash="6" * 64,
        benchmark_result_hash="7" * 64,
        strategy_metrics_hash=strategy.metrics_hash,
        benchmark_metrics_hash=benchmark.metrics_hash,
        comparison=comparison,
    )
    result = ResearchExperimentResult(
        experiment_id=declaration.experiment_id,
        strategy_run_id=strategy.run_id,
        benchmark_run_id=benchmark.run_id,
        strategy_input_hash="3" * 64,
        benchmark_input_hash="4" * 64,
        strategy_result_hash="6" * 64,
        benchmark_result_hash="7" * 64,
        strategy_metrics_hash=strategy.metrics_hash,
        benchmark_metrics_hash=benchmark.metrics_hash,
        dataset_snapshot_id=declaration.dataset_snapshot_id,
        dataset_snapshot_hash="5" * 64,
        strategy_metrics=strategy,
        benchmark_metrics=benchmark,
        comparison=comparison,
        experiment_input_hash=input_hash,
        experiment_result_hash=result_hash,
    )

    assert result.conclusion is None
    assert result.status is ResearchExperimentStatus.COMPLETED
    with pytest.raises(ValidationError):
        result.conclusion = "automatic claim"
