"""M1-10 immutable plan, seal, and observation artifact tests."""

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.backtest import (
    CommissionModelType,
    CommissionSpec,
    ExecutionCostConfig,
    SlippageModelType,
    SlippageSpec,
)
from quantos.core.enums import AdjustmentType, Timeframe
from quantos.research.oos_artifacts import (
    RealMarketOOSArtifactStore,
    load_observation,
)
from quantos.research.oos_models import (
    GovernedRuntimeLock,
    OOSObservationRecord,
    RealMarketOOSPlan,
)
from quantos.research.validation_models import (
    ResearchBacktestSettings,
    ResearchDatasetPlan,
    ResearchSplitType,
    ResearchTimeSplit,
)

UTC = timezone.utc


def _runtime(version_id: int, marker: str) -> GovernedRuntimeLock:
    return GovernedRuntimeLock(
        strategy_version_id=UUID(int=version_id),
        strategy_spec_hash=marker * 64,
        strategy_code_hash="c" * 64,
        git_commit="d" * 40,
        runtime_id=f"runtime_{version_id}",
        runtime_version="1.0.0",
        runtime_parameter_hash="e" * 64,
    )


def _plan() -> RealMarketOOSPlan:
    development = ResearchTimeSplit(
        split_type=ResearchSplitType.DEVELOPMENT,
        start=datetime(2022, 1, 1, tzinfo=UTC),
        end=datetime(2023, 1, 1, tzinfo=UTC),
    )
    validation = ResearchTimeSplit(
        split_type=ResearchSplitType.VALIDATION,
        start=development.end,
        end=datetime(2024, 1, 1, tzinfo=UTC),
    )
    oos = ResearchTimeSplit(
        split_type=ResearchSplitType.OUT_OF_SAMPLE,
        start=validation.end,
        end=datetime(2025, 1, 1, tzinfo=UTC),
    )
    dataset = ResearchDatasetPlan.create(
        name="fixed",
        created_by="test",
        base_snapshot_id=UUID(int=10),
        base_snapshot_hash="a" * 64,
        development=development,
        validation=validation,
        out_of_sample=oos,
        warmup_bars=5,
    )
    return RealMarketOOSPlan.create(
        name="M1-10",
        created_by="test",
        dataset_plan=dataset,
        settings=ResearchBacktestSettings(
            timeframe=Timeframe.ONE_DAY,
            adjustment=AdjustmentType.NONE,
            initial_cash=Decimal("10000"),
            base_currency="USD",
            seed=0,
        ),
        strategy=_runtime(11, "b"),
        benchmark=_runtime(12, "f"),
        execution_costs=ExecutionCostConfig(
            commission=CommissionSpec(
                model_type=CommissionModelType.PROPORTIONAL,
                rate=Decimal("0.001"),
            ),
            slippage=SlippageSpec(
                model_type=SlippageModelType.BPS,
                bps=Decimal("5"),
            ),
        ),
        corporate_action_component_hash="9" * 64,
    )


def test_plan_hash_locks_all_behavioral_inputs() -> None:
    first = _plan()
    second = _plan()

    assert first.plan_id != second.plan_id
    assert first.plan_hash == second.plan_hash
    tampered = first.model_dump()
    tampered["settings"]["initial_cash"] = Decimal("10001")
    with pytest.raises(ValidationError, match="plan hash is inconsistent"):
        RealMarketOOSPlan.model_validate(tampered)


def test_observation_artifact_is_immutable_and_reloadable(tmp_path: Path) -> None:
    plan = _plan()
    record = OOSObservationRecord(
        base_snapshot_id=plan.dataset_plan.base_snapshot_id,
        base_snapshot_hash=plan.dataset_plan.base_snapshot_hash,
        oos_start=plan.dataset_plan.out_of_sample.start,
        oos_end=plan.dataset_plan.out_of_sample.end,
        strategy_version_id=plan.strategy.strategy_version_id,
        plan_hash=plan.plan_hash,
        result_hash="8" * 64,
    )
    store = RealMarketOOSArtifactStore(tmp_path)
    path = store.write_observation(record)

    assert load_observation(path) == record
    assert store.write_observation(record) == path
    content_hash = store.content_hash(path)
    store.validate(path, content_hash)
    assert record.statement == "2024 has now been observed"
