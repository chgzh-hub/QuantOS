"""M1-14 sealed orchestration order, lifecycle failure, and replay tests."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

import quantos.research.holdout_execution_service as service_module
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holdout_dataset_models import (
    BoundHoldoutDataset,
    HoldoutDatasetQualification,
)
from quantos.research.holdout_execution_artifacts import (
    StrictHoldoutExecutionArtifactStore,
)
from quantos.research.holdout_execution_models import (
    BoundHoldoutExecutionAuthorization,
    HoldoutEvaluationLifecycle,
    StrictHoldoutExecutionSeal,
    StrictHoldoutRunFacts,
)
from quantos.research.holdout_execution_service import StrictHoldoutExecutionService
from quantos.research.holdout_models import StrictHoldoutResearchProtocol
from tests.unit.research.test_holdout_dataset import qualification
from tests.unit.research.test_holdout_execution_models import run_facts
from tests.unit.research.test_holdout_protocol import protocol

UTC = timezone.utc


class RecordingBackend:
    def __init__(
        self,
        values: list[StrictHoldoutRunFacts],
        *,
        fail_at: int | None = None,
    ) -> None:
        self.values = values
        self.fail_at = fail_at
        self.calls: list[str] = []

    async def execute_benchmark(self) -> StrictHoldoutRunFacts:
        return self._next("benchmark")

    async def execute_strategy(self) -> StrictHoldoutRunFacts:
        return self._next("strategy")

    def _next(self, name: str) -> StrictHoldoutRunFacts:
        self.calls.append(name)
        if self.fail_at == len(self.calls):
            raise ResearchProtocolError(f"controlled {name} failure")
        return self.values[len(self.calls) - 1]


class FailingObservationStore(StrictHoldoutExecutionArtifactStore):
    def write_observation(self, value: object) -> Path:
        raise ResearchProtocolError("controlled observation failure")


def setup() -> tuple[
    StrictHoldoutResearchProtocol,
    HoldoutDatasetQualification,
    BoundHoldoutDataset,
    BoundHoldoutExecutionAuthorization,
    StrictHoldoutExecutionSeal,
]:
    locked_protocol = protocol()
    qualified = qualification(protocol_hash=locked_protocol.protocol_hash)
    binding = BoundHoldoutDataset.create(
        qualification=qualified,
        created_at=datetime(2026, 1, 2, tzinfo=UTC),
        created_by="test-suite",
    )
    authorization = BoundHoldoutExecutionAuthorization.create(
        protocol=locked_protocol,
        qualification=qualified,
        binding=binding,
        created_at=datetime(2026, 1, 3, tzinfo=UTC),
    )
    seal = StrictHoldoutExecutionSeal.create(
        protocol=locked_protocol,
        qualification=qualified,
        binding=binding,
        authorization=authorization,
        sealed_at=datetime(2026, 1, 3, tzinfo=UTC),
    )
    return locked_protocol, qualified, binding, authorization, seal


def test_formal_pair_is_sealed_ordered_complete_then_replayed_once(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        locked_protocol, qualified, binding, authorization, seal = setup()
        benchmark = run_facts()
        strategy = run_facts(offset=Decimal("20"))
        backend = RecordingBackend(
            [
                benchmark,
                strategy,
                benchmark.model_copy(update={"run_id": run_facts().run_id}),
                strategy.model_copy(update={"run_id": run_facts().run_id}),
            ]
        )
        store = StrictHoldoutExecutionArtifactStore(tmp_path)
        service = StrictHoldoutExecutionService(backend=backend, artifacts=store)

        formal = await service.execute_formal(
            protocol=locked_protocol,
            qualification=qualified,
            binding=binding,
            authorization=authorization,
            seal=seal,
            corporate_action_schedule_count=4,
        )
        assert backend.calls == ["benchmark", "strategy"]
        assert store.lifecycle_state() is HoldoutEvaluationLifecycle.EVALUATED
        assert formal.observation.statement == "2025 has now been evaluated"
        assert store.observation_count() == 1

        replay = await service.execute_replay(
            protocol=locked_protocol,
            qualification=qualified,
            binding=binding,
            authorization=authorization,
            seal=seal,
            corporate_action_schedule_count=4,
        )
        assert backend.calls == ["benchmark", "strategy"] * 2
        assert replay.result_hash == formal.result.result_hash
        assert store.observation_count() == 1

    asyncio.run(scenario())


@pytest.mark.parametrize("fail_at", [1, 2])
def test_benchmark_or_strategy_failure_never_completes_or_exposes_result(
    fail_at: int, tmp_path: Path
) -> None:
    async def scenario() -> None:
        locked_protocol, qualified, binding, authorization, seal = setup()
        backend = RecordingBackend(
            [run_facts(), run_facts(offset=Decimal("20"))], fail_at=fail_at
        )
        store = StrictHoldoutExecutionArtifactStore(tmp_path)

        with pytest.raises(ResearchProtocolError, match="controlled"):
            await StrictHoldoutExecutionService(
                backend=backend, artifacts=store
            ).execute_formal(
                protocol=locked_protocol,
                qualification=qualified,
                binding=binding,
                authorization=authorization,
                seal=seal,
                corporate_action_schedule_count=4,
            )

        assert len(backend.calls) == fail_at
        assert store.lifecycle_state() is (
            HoldoutEvaluationLifecycle.EVALUATION_ATTEMPTED_INCOMPLETE
        )
        assert not store.formal_result_path.exists()
        assert not store.observation_path.exists()
        assert not store.completion_path.exists()

    asyncio.run(scenario())


def test_comparison_failure_cannot_mark_evaluated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def scenario() -> None:
        locked_protocol, qualified, binding, authorization, seal = setup()
        store = StrictHoldoutExecutionArtifactStore(tmp_path)
        backend = RecordingBackend([run_facts(), run_facts(offset=Decimal("20"))])

        def fail_comparison(*args: object) -> object:
            raise ResearchProtocolError("controlled comparison failure")

        monkeypatch.setattr(service_module, "compare_holdout_runs", fail_comparison)
        with pytest.raises(ResearchProtocolError, match="comparison"):
            await StrictHoldoutExecutionService(
                backend=backend, artifacts=store
            ).execute_formal(
                protocol=locked_protocol,
                qualification=qualified,
                binding=binding,
                authorization=authorization,
                seal=seal,
                corporate_action_schedule_count=4,
            )
        assert store.lifecycle_state() is (
            HoldoutEvaluationLifecycle.EVALUATION_ATTEMPTED_INCOMPLETE
        )
        assert not store.formal_result_path.exists()

    asyncio.run(scenario())


def test_observation_failure_leaves_attempt_incomplete(tmp_path: Path) -> None:
    async def scenario() -> None:
        locked_protocol, qualified, binding, authorization, seal = setup()
        store = FailingObservationStore(tmp_path)
        backend = RecordingBackend([run_facts(), run_facts(offset=Decimal("20"))])

        with pytest.raises(ResearchProtocolError, match="observation"):
            await StrictHoldoutExecutionService(
                backend=backend, artifacts=store
            ).execute_formal(
                protocol=locked_protocol,
                qualification=qualified,
                binding=binding,
                authorization=authorization,
                seal=seal,
                corporate_action_schedule_count=4,
            )
        assert store.lifecycle_state() is (
            HoldoutEvaluationLifecycle.EVALUATION_ATTEMPTED_INCOMPLETE
        )
        assert store.formal_result_path.exists()
        assert not store.completion_path.exists()

    asyncio.run(scenario())
