"""Canonical identities for fixed transaction-cost stress research."""

import hashlib
from collections.abc import Sequence

from quantos.backtest import BacktestRunInput
from quantos.backtest.costs import compute_execution_cost_hash
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.cost_stress_models import (
    CostStressSplitResult,
    ResearchCostScenarioSet,
)
from quantos.research.validation_models import ResearchBacktestSettings


def _runtime(run: BacktestRunInput) -> dict[str, object]:
    return {
        "git_commit": run.git_commit,
        "runtime_id": run.runtime_id,
        "runtime_parameter_hash": run.runtime_parameter_hash,
        "runtime_version": run.runtime_version,
        "strategy_code_hash": run.strategy_code_hash,
        "strategy_spec_hash": run.strategy_spec_hash,
        "strategy_version_id": str(run.strategy_version_id),
    }


def compute_cost_stress_input_hash(
    *,
    plan_hash: str,
    settings: ResearchBacktestSettings,
    scenarios: ResearchCostScenarioSet,
    strategy_run: BacktestRunInput,
    benchmark_run: BacktestRunInput,
) -> str:
    payload = {
        "backtest_settings": settings.model_dump(mode="json"),
        "benchmark": _runtime(benchmark_run),
        "plan_hash": plan_hash,
        "scenarios": [
            {
                "execution_cost_hash": compute_execution_cost_hash(
                    item.execution_cost_config
                ),
                "scenario_hash": item.scenario_hash,
                "scenario_type": item.scenario_type.value,
            }
            for item in scenarios.ordered
        ],
        "strategy": _runtime(strategy_run),
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def compute_cost_stress_result_hash(
    splits: Sequence[CostStressSplitResult],
) -> str:
    payload = {
        "splits": [
            {
                "scenarios": [
                    {
                        "benchmark_costs": item.run.benchmark_costs.model_dump(
                            mode="json"
                        ),
                        "benchmark_metrics_hash": item.run.benchmark_metrics_hash,
                        "benchmark_result_hash": item.run.benchmark_result_hash,
                        "comparison": item.comparison.model_dump(mode="json"),
                        "scenario_hash": item.scenario_hash,
                        "scenario_type": item.scenario_type.value,
                        "strategy_costs": item.run.strategy_costs.model_dump(
                            mode="json"
                        ),
                        "strategy_metrics_hash": item.run.strategy_metrics_hash,
                        "strategy_result_hash": item.run.strategy_result_hash,
                    }
                    for item in split.ordered
                ],
                "snapshot_hash": split.zero.run.snapshot_hash,
                "split_type": split.split_type.value,
            }
            for split in splits
        ]
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
