"""Canonical identities for three-point parameter sensitivity research."""

import hashlib
from collections.abc import Sequence

from quantos.backtest import BacktestRunInput
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.sensitivity_models import (
    ParameterSensitivityProvenance,
    SensitivityWindowResult,
)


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


def compute_sensitivity_input_hash(
    *,
    plan_hash: str,
    walk_forward_plan_hash: str,
    base_snapshot_hash: str,
    cost_scenario_hash: str,
    provenance: ParameterSensitivityProvenance,
    benchmark_run: BacktestRunInput,
    strategy_runs: Sequence[BacktestRunInput],
) -> str:
    """Hash all fixed research inputs while excluding random Run identities."""
    payload = {
        "base_snapshot_hash": base_snapshot_hash,
        "benchmark": _runtime(benchmark_run),
        "cost_scenario_hash": cost_scenario_hash,
        "plan_hash": plan_hash,
        "provenance": provenance.model_dump(mode="json"),
        "strategies": [_runtime(item) for item in strategy_runs],
        "walk_forward_plan_hash": walk_forward_plan_hash,
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def compute_sensitivity_result_hash(
    windows: Sequence[SensitivityWindowResult],
) -> str:
    """Hash ordered Benchmark and role facts without random identities."""
    payload = {
        "windows": [
            {
                "benchmark": {
                    "costs": item.benchmark.execution_cost_summary.model_dump(
                        mode="json"
                    ),
                    "metrics_hash": item.benchmark.metrics_hash,
                    "result_hash": item.benchmark.result_hash,
                },
                "child_snapshot_hash": item.child_snapshot_hash,
                "lower_vs_baseline": item.lower_vs_baseline.model_dump(mode="json"),
                "ordinal": item.window.ordinal,
                "perturbations": [
                    {
                        "comparison": variant.comparison_to_benchmark.model_dump(
                            mode="json"
                        ),
                        "costs": variant.execution_cost_summary.model_dump(mode="json"),
                        "metrics_hash": variant.metrics_hash,
                        "parameter_value": variant.parameter_value,
                        "result_hash": variant.result_hash,
                        "role": variant.role.value,
                        "runtime_parameter_hash": variant.runtime_parameter_hash,
                        "strategy_version_id": str(variant.strategy_version_id),
                    }
                    for variant in item.ordered_variants
                ],
                "upper_vs_baseline": item.upper_vs_baseline.model_dump(mode="json"),
                "window_hash": item.window.window_hash,
            }
            for item in windows
        ]
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
