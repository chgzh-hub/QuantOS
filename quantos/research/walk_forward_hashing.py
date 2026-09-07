"""Canonical identities for fixed-parameter walk-forward research."""

import hashlib
from collections.abc import Sequence

from quantos.backtest import BacktestRunInput
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.walk_forward_models import WalkForwardWindowResult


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


def compute_walk_forward_input_hash(
    *,
    plan_hash: str,
    cost_scenario_hash: str,
    strategy_run: BacktestRunInput,
    benchmark_run: BacktestRunInput,
) -> str:
    """Hash fixed plan, runtime provenance, settings, and cost selection."""
    payload = {
        "benchmark": _runtime(benchmark_run),
        "cost_scenario_hash": cost_scenario_hash,
        "plan_hash": plan_hash,
        "strategy": _runtime(strategy_run),
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def compute_walk_forward_result_hash(
    results: Sequence[WalkForwardWindowResult],
) -> str:
    """Hash every ordered result fact while excluding random Run identities."""
    payload = {
        "windows": [
            {
                "benchmark_cost_summary": item.benchmark_cost_summary.model_dump(
                    mode="json"
                ),
                "benchmark_metrics_hash": item.benchmark_metrics_hash,
                "benchmark_result_hash": item.benchmark_result_hash,
                "comparison": item.comparison.model_dump(mode="json"),
                "snapshot_hash": item.child_snapshot_hash,
                "strategy_cost_summary": item.strategy_cost_summary.model_dump(
                    mode="json"
                ),
                "strategy_metrics_hash": item.strategy_metrics_hash,
                "strategy_result_hash": item.strategy_result_hash,
                "window_hash": item.window_hash,
            }
            for item in results
        ]
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
