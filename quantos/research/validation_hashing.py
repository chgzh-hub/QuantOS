"""Canonical identities for chronological research validation."""

import hashlib
from collections.abc import Sequence

from quantos.backtest.models import BacktestRunInput
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.validation_models import (
    ResearchBacktestSettings,
    SplitResearchResult,
)


def _runtime_provenance(run: BacktestRunInput) -> dict[str, object]:
    return {
        "git_commit": run.git_commit,
        "runtime_id": run.runtime_id,
        "runtime_parameter_hash": run.runtime_parameter_hash,
        "runtime_version": run.runtime_version,
        "strategy_code_hash": run.strategy_code_hash,
        "strategy_spec_hash": run.strategy_spec_hash,
        "strategy_version_id": str(run.strategy_version_id),
    }


def compute_validation_input_hash(
    *,
    plan_hash: str,
    settings: ResearchBacktestSettings,
    strategy_run: BacktestRunInput,
    benchmark_run: BacktestRunInput,
) -> str:
    """Hash plan and fixed governed behavior; hypothesis text is metadata."""
    payload = {
        "backtest_settings": settings.model_dump(mode="json"),
        "benchmark": _runtime_provenance(benchmark_run),
        "plan_hash": plan_hash,
        "strategy": _runtime_provenance(strategy_run),
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def compute_validation_result_hash(
    results: Sequence[SplitResearchResult],
) -> str:
    """Hash all split facts without random Run or Experiment identities."""
    payload = {
        "splits": [
            {
                "benchmark_metrics_hash": item.run.benchmark_metrics_hash,
                "benchmark_result_hash": item.run.benchmark_result_hash,
                "comparison": item.comparison.model_dump(mode="json"),
                "snapshot_hash": item.run.snapshot_hash,
                "split_type": item.split_type.value,
                "strategy_metrics_hash": item.run.strategy_metrics_hash,
                "strategy_result_hash": item.run.strategy_result_hash,
            }
            for item in results
        ]
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
