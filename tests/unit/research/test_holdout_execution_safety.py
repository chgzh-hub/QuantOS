"""M1-14 metrics-failure lifecycle and offline entrypoint safety tests."""

import ast
import asyncio
from decimal import Decimal
from pathlib import Path

import pytest

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holdout_execution_artifacts import (
    StrictHoldoutExecutionArtifactStore,
)
from quantos.research.holdout_execution_models import (
    HoldoutEvaluationLifecycle,
    StrictHoldoutRunFacts,
)
from quantos.research.holdout_execution_service import StrictHoldoutExecutionService
from scripts.execute_2025_holdout import _qualified_action_schedule_count
from tests.unit.research.test_holdout_execution_models import run_facts
from tests.unit.research.test_holdout_execution_service import setup


class MetricsFailureBackend:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def execute_benchmark(self) -> StrictHoldoutRunFacts:
        self.calls.append("benchmark")
        return run_facts()

    async def execute_strategy(self) -> StrictHoldoutRunFacts:
        self.calls.append("strategy_metrics")
        raise ResearchProtocolError("controlled Metrics failure")


def test_metrics_failure_leaves_attempt_incomplete_without_result(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        locked_protocol, qualified, binding, authorization, seal = setup()
        backend = MetricsFailureBackend()
        store = StrictHoldoutExecutionArtifactStore(tmp_path)

        with pytest.raises(ResearchProtocolError, match="Metrics failure"):
            await StrictHoldoutExecutionService(
                backend=backend,
                artifacts=store,
            ).execute_formal(
                protocol=locked_protocol,
                qualification=qualified,
                binding=binding,
                authorization=authorization,
                seal=seal,
                corporate_action_schedule_count=4,
            )

        assert backend.calls == ["benchmark", "strategy_metrics"]
        assert (
            store.lifecycle_state()
            is HoldoutEvaluationLifecycle.EVALUATION_ATTEMPTED_INCOMPLETE
        )
        assert not store.formal_result_path.exists()
        assert not store.observation_path.exists()
        assert not store.completion_path.exists()

    asyncio.run(scenario())


def test_formal_entrypoint_has_no_provider_or_http_adapter_imports() -> None:
    source = Path("scripts/execute_2025_holdout.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    modules = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }
    modules.update(
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    )
    forbidden = ("httpx", "requests", "urllib", "quantos.data.adapters")

    assert not any(
        module == prefix or module.startswith(f"{prefix}.")
        for module in modules
        for prefix in forbidden
    )
    assert 'os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)' in source
    assert "SnapshotDataProvider" in source


def test_run_fixture_still_enforces_non_negative_cash() -> None:
    assert run_facts(offset=Decimal("0")).capital_allocation.minimum_cash >= 0


def test_evaluation_action_count_uses_bound_qualification_scope() -> None:
    _, qualified, _, _, _ = setup()

    assert (
        _qualified_action_schedule_count(
            qualified,
            snapshot_source_record_count=8,
        )
        == 4
    )
