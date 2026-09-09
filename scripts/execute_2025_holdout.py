"""Execute the exact frozen 2025 holdout once, then replay it offline."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Sequence
from datetime import timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import func, select

from quantos.backtest import (
    BacktestArtifactStore,
    BacktestConfig,
    BacktestQueryService,
    BacktestResultService,
    BacktestService,
    CorporateActionLedger,
    SQLAlchemyBacktestArtifactRepository,
    SQLAlchemyBacktestMetricsRepository,
    SQLAlchemyBacktestPersistenceUnitOfWork,
    SQLAlchemyBacktestRunRepository,
)
from quantos.config import load_settings
from quantos.core.enums import CorporateActionAccountingMode, StrategyStatus, Timeframe
from quantos.core.strategy_hashing import hash_strategy_code
from quantos.core.time import utc_now
from quantos.data import HistoricalBarsRequest
from quantos.data.snapshot import DatasetSnapshotStore, SnapshotDataProvider
from quantos.db import create_database_resources
from quantos.persistence.models import (
    BacktestArtifactORM,
    BacktestMetricsORM,
    BacktestRunORM,
    OrderIntentORM,
    OrderORM,
    PortfolioSnapshotORM,
    PositionORM,
    RiskDecisionORM,
    SignalORM,
    TradeORM,
)
from quantos.persistence.repositories import (
    SQLAlchemyStrategyRepository,
    SQLAlchemyStrategySpecificationRepository,
    SQLAlchemyStrategyVersionRepository,
)
from quantos.research import (
    HoldoutProtocolArtifactStore,
    HoldoutResearchGuard,
    ResearchSplitType,
    ResearchTimeSplit,
    WarmupRangeResolver,
)
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holdout_dataset_artifacts import HoldoutDatasetArtifactStore
from quantos.research.holdout_dataset_models import (
    EXPECTED_WARMUP_TIMESTAMPS,
    HoldoutDatasetQualification,
)
from quantos.research.holdout_execution_artifacts import (
    StrictHoldoutExecutionArtifactStore,
)
from quantos.research.holdout_execution_models import (
    BoundHoldoutExecutionAuthorization,
    HoldoutEvaluationLifecycle,
    StrictHoldoutExecutionSeal,
)
from quantos.research.holdout_execution_service import (
    GovernedHoldoutRunBackend,
    StrictHoldoutExecutionService,
)
from quantos.research.holdout_models import HOLDOUT_END, HOLDOUT_START
from quantos.research.oos_artifacts import load_result
from quantos.strategy.research import register_research_strategies
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeRegistry

UTC = timezone.utc
ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
BACKTEST_ARTIFACT_ROOT = DATA_ROOT / "research"
PROTOCOL_ROOT = DATA_ROOT / "research" / "m1-12"
BOUND_ROOT = DATA_ROOT / "research" / "m1-13"
EXECUTION_ROOT = DATA_ROOT / "research" / "m1-14"
EXPECTED_PROTOCOL_HASH = (
    "cdbd159e17191172f9926b83a373a466c7322757a85c0134bbdba71f1c631fa8"
)
EXPECTED_PROTOCOL_ARTIFACT_HASH = (
    "2105d0f3e22fb0281ccb4e67bc415fec2e29c2f59f75c21f3fd7ff2553a96cda"
)
EXPECTED_SNAPSHOT_ID = UUID("4346fbf7-6943-4652-ad94-a15abb75d5f4")
EXPECTED_SNAPSHOT_HASH = (
    "cf7b26e4995e08f79739dd1b0091a3724c614d43eeae3beca7f492d45212b87e"
)
EXPECTED_QUALIFICATION_HASH = (
    "b3bae7521455832558139d020d4e14fba5c9a901ae24ed7406456922b056bf45"
)
EXPECTED_BOUND_DATASET_HASH = (
    "b2c34392e4b2f8352cac70fbcfb085b0159ae30f49e23dc278e48c8e195e2a62"
)
EXPECTED_COST_HASH = "62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133"
EXPECTED_STRATEGY_VERSION = UUID("b5c3f250-fc08-4d6f-a9f6-5b9704d8f778")
EXPECTED_BENCHMARK_VERSION = UUID("491fb4ce-fa52-4018-964d-43b77c5b13de")
EXPECTED_M1_10_RESULT_HASH = (
    "998a05c2ee5c40a5ce158390fffd69dd78cd56d631211b767dbf5057cd0d776a"
)
PRODUCTION_MODELS = (
    SignalORM,
    OrderIntentORM,
    RiskDecisionORM,
    OrderORM,
    TradeORM,
    PositionORM,
    PortfolioSnapshotORM,
)
RESEARCH_MODELS = (BacktestRunORM, BacktestMetricsORM, BacktestArtifactORM)


async def _counts(
    session_factory: Any,
    models: Sequence[type[Any]],
) -> tuple[int, ...]:
    async with session_factory() as session:
        counts: list[int] = []
        for model in models:
            value = await session.scalar(select(func.count()).select_from(model))
            counts.append(int(value or 0))
        return tuple(counts)


def _qualified_action_schedule_count(
    qualification: HoldoutDatasetQualification,
    *,
    snapshot_source_record_count: int,
) -> int:
    evaluation_count = qualification.corporate_action_count
    if evaluation_count != 4 or snapshot_source_record_count < evaluation_count:
        raise RuntimeError("Frozen 2025 Corporate Action schedule changed.")
    return evaluation_count


def _m1_10_hashes() -> tuple[str, ...]:
    paths = sorted((DATA_ROOT / "research" / "m1-10" / "rounds").glob("*.json"))
    hashes = tuple(load_result(path).result_hash for path in paths)
    if hashes != (EXPECTED_M1_10_RESULT_HASH, EXPECTED_M1_10_RESULT_HASH):
        raise RuntimeError("M1-10 historical result identity changed.")
    return hashes


async def _warmup(snapshot_id: UUID, store: DatasetSnapshotStore) -> tuple[str, ...]:
    split = ResearchTimeSplit(
        split_type=ResearchSplitType.OUT_OF_SAMPLE,
        start=HOLDOUT_START,
        end=HOLDOUT_END,
    )
    resolved = await WarmupRangeResolver(store).resolve(
        base_snapshot_id=snapshot_id,
        split=split,
        warmup_bars=5,
    )
    provider = SnapshotDataProvider(snapshot_id, store)
    bars = await provider.get_bars(
        HistoricalBarsRequest(
            symbols=("SPY",),
            exchange="ARCX",
            start=resolved.warmup_start,
            end=HOLDOUT_START,
            timeframe=Timeframe.ONE_DAY,
        )
    )
    timestamps = tuple(item.timestamp for item in bars.bars[-5:])
    if timestamps != EXPECTED_WARMUP_TIMESTAMPS or any(
        item >= HOLDOUT_START for item in timestamps
    ):
        raise RuntimeError("Frozen holdout warmup differs from pre-registration.")
    return tuple(item.isoformat() for item in timestamps)


async def execute_offline() -> dict[str, object]:
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    protocol_artifact = HoldoutProtocolArtifactStore(PROTOCOL_ROOT).load()
    protocol = protocol_artifact.protocol
    bound_artifact = HoldoutDatasetArtifactStore(BOUND_ROOT).load()
    qualification = bound_artifact.qualification
    binding = bound_artifact.binding
    snapshot_store = DatasetSnapshotStore(DATA_ROOT)
    snapshot = snapshot_store.require_valid(EXPECTED_SNAPSHOT_ID)
    if (
        protocol.protocol_hash != EXPECTED_PROTOCOL_HASH
        or protocol_artifact.artifact_hash != EXPECTED_PROTOCOL_ARTIFACT_HASH
        or snapshot.snapshot_hash != EXPECTED_SNAPSHOT_HASH
        or binding.snapshot_id != EXPECTED_SNAPSHOT_ID
        or qualification.qualification_hash != EXPECTED_QUALIFICATION_HASH
        or binding.bound_dataset_hash != EXPECTED_BOUND_DATASET_HASH
        or protocol.execution_cost_hash != EXPECTED_COST_HASH
        or protocol.strategy.strategy_version_id != EXPECTED_STRATEGY_VERSION
        or protocol.benchmark.strategy_version_id != EXPECTED_BENCHMARK_VERSION
    ):
        raise RuntimeError("Frozen M1-14 authority identity mismatch.")
    current_code_hash = hash_strategy_code(
        (ROOT / "quantos/strategy/research/target_percent.py").read_bytes()
    )
    if current_code_hash != protocol.strategy.strategy_code_hash or (
        current_code_hash != protocol.benchmark.strategy_code_hash
    ):
        raise RuntimeError("Frozen Strategy or Benchmark behavior changed.")
    warmup = await _warmup(snapshot.snapshot_id, snapshot_store)
    ledger = CorporateActionLedger.from_snapshot(
        snapshot=snapshot,
        store=snapshot_store,
        mode=CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS,
    )
    evaluation_action_count = _qualified_action_schedule_count(
        qualification,
        snapshot_source_record_count=ledger.provenance.source_record_count,
    )
    guard = HoldoutResearchGuard(HoldoutProtocolArtifactStore(PROTOCOL_ROOT))
    try:
        guard.require_ordinary_research_allowed(start=HOLDOUT_START, end=HOLDOUT_END)
    except ResearchProtocolError:
        ordinary_guard_blocked = True
    else:
        raise RuntimeError("Ordinary research guard no longer blocks 2025.")
    execution_artifacts = StrictHoldoutExecutionArtifactStore(EXECUTION_ROOT)
    if not execution_artifacts.is_empty():
        raise RuntimeError("M1-14 execution artifacts already exist.")

    settings = load_settings()
    resources = create_database_resources(settings)
    try:
        production_before = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_before = await _counts(resources.session_factory, RESEARCH_MODELS)
        strategies = SQLAlchemyStrategyRepository(resources.session_factory)
        versions = SQLAlchemyStrategyVersionRepository(resources.session_factory)
        specifications = SQLAlchemyStrategySpecificationRepository(
            resources.session_factory
        )
        strategy_version = await versions.get_by_id(EXPECTED_STRATEGY_VERSION)
        benchmark_version = await versions.get_by_id(EXPECTED_BENCHMARK_VERSION)
        strategy_spec = await specifications.get_by_strategy_version(
            EXPECTED_STRATEGY_VERSION
        )
        benchmark_spec = await specifications.get_by_strategy_version(
            EXPECTED_BENCHMARK_VERSION
        )
        if (
            strategy_version is None
            or benchmark_version is None
            or strategy_spec is None
            or benchmark_spec is None
        ):
            raise RuntimeError("Frozen governed Strategy provenance is incomplete.")
        statuses_before = (strategy_version.status, benchmark_version.status)
        if statuses_before != (StrategyStatus.TESTING, StrategyStatus.TESTING):
            raise RuntimeError("Frozen Strategy governance status changed.")
        strategy = await strategies.get_by_id(strategy_version.strategy_id)
        benchmark = await strategies.get_by_id(benchmark_version.strategy_id)
        if strategy is None or benchmark is None:
            raise RuntimeError("Frozen governed Strategy definitions are incomplete.")
        registry = register_research_strategies(StrategyRuntimeRegistry())
        registry.freeze()
        factory = StrategyRuntimeFactory(registry)
        strategy_runtime = factory.create(
            strategy=strategy,
            strategy_version=strategy_version,
            specification=strategy_spec,
        )
        benchmark_runtime = factory.create(
            strategy=benchmark,
            strategy_version=benchmark_version,
            specification=benchmark_spec,
        )
        if (
            strategy_version.spec_hash != protocol.strategy.strategy_specification_hash
            or strategy_version.code_hash != protocol.strategy.strategy_code_hash
            or strategy_runtime.provenance.runtime_parameter_hash
            != protocol.strategy.runtime_parameter_hash
            or benchmark_version.spec_hash
            != protocol.benchmark.strategy_specification_hash
            or benchmark_version.code_hash != protocol.benchmark.strategy_code_hash
            or benchmark_runtime.provenance.runtime_parameter_hash
            != protocol.benchmark.runtime_parameter_hash
        ):
            raise RuntimeError("Runtime provenance differs from frozen Protocol.")
        config = BacktestConfig(
            start=protocol.evaluation_start,
            end=protocol.evaluation_end,
            timeframe=protocol.instrument.timeframe,
            adjustment=protocol.adjustment,
            initial_cash=protocol.initial_cash,
            base_currency=protocol.base_currency,
            execution_mode=protocol.execution_mode,
            position_sizing_mode=protocol.position_sizing_mode,
            position_sizing_version=protocol.position_sizing_version,
            corporate_action_accounting=protocol.corporate_action_accounting,
            seed=0,
            execution_costs=protocol.execution_costs,
        )
        backtest_artifacts = BacktestArtifactStore(BACKTEST_ARTIFACT_ROOT)
        queries = BacktestQueryService(
            runs=SQLAlchemyBacktestRunRepository(resources.session_factory),
            metrics=SQLAlchemyBacktestMetricsRepository(resources.session_factory),
            artifacts=SQLAlchemyBacktestArtifactRepository(resources.session_factory),
            artifact_store=backtest_artifacts,
        )
        backend = GovernedHoldoutRunBackend(
            backtests=BacktestService(
                strategies=strategies,
                strategy_versions=versions,
                strategy_specifications=specifications,
                snapshot_store=snapshot_store,
                runtime_factory=factory,
            ),
            results=BacktestResultService(
                artifacts=backtest_artifacts,
                unit_of_work=SQLAlchemyBacktestPersistenceUnitOfWork(
                    resources.session_factory
                ),
            ),
            queries=queries,
            strategy_version_id=EXPECTED_STRATEGY_VERSION,
            benchmark_version_id=EXPECTED_BENCHMARK_VERSION,
            snapshot_id=snapshot.snapshot_id,
            config=config,
            corporate_action_schedule_count=evaluation_action_count,
        )
        authorization = BoundHoldoutExecutionAuthorization.create(
            protocol=protocol,
            qualification=qualification,
            binding=binding,
            created_at=utc_now(),
        )
        seal = StrictHoldoutExecutionSeal.create(
            protocol=protocol,
            qualification=qualification,
            binding=binding,
            authorization=authorization,
            sealed_at=utc_now(),
        )
        service = StrictHoldoutExecutionService(
            backend=backend,
            artifacts=execution_artifacts,
        )
        formal = await service.execute_formal(
            protocol=protocol,
            qualification=qualification,
            binding=binding,
            authorization=authorization,
            seal=seal,
            corporate_action_schedule_count=evaluation_action_count,
        )
        replay = await service.execute_replay(
            protocol=protocol,
            qualification=qualification,
            binding=binding,
            authorization=authorization,
            seal=seal,
            corporate_action_schedule_count=evaluation_action_count,
        )
        if execution_artifacts.load_authorization() != authorization:
            raise RuntimeError("Authorization disk reload changed.")
        if execution_artifacts.load_seal() != seal:
            raise RuntimeError("Execution Seal disk reload changed.")
        if execution_artifacts.load_formal_result() != formal.result:
            raise RuntimeError("Formal result disk reload changed.")
        if execution_artifacts.load_replay_result() != replay:
            raise RuntimeError("Replay result disk reload changed.")
        if execution_artifacts.load_observation() != formal.observation:
            raise RuntimeError("Observation disk reload changed.")
        if (
            execution_artifacts.lifecycle_state()
            is not HoldoutEvaluationLifecycle.EVALUATED
            or execution_artifacts.observation_count() != 1
        ):
            raise RuntimeError("Holdout lifecycle did not complete exactly once.")
        run_ids = (
            formal.result.benchmark.run_id,
            formal.result.strategy.run_id,
            replay.benchmark.run_id,
            replay.strategy.run_id,
        )
        for run_id in run_ids:
            if len(await queries.get_artifacts(run_id)) != 2:
                raise RuntimeError("A formal Holdout Run lacks persisted artifacts.")
        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        strategy_after = await versions.get_by_id(EXPECTED_STRATEGY_VERSION)
        benchmark_after = await versions.get_by_id(EXPECTED_BENCHMARK_VERSION)
        if strategy_after is None or benchmark_after is None:
            raise RuntimeError("Governed versions disappeared after execution.")
        if (
            production_after != production_before
            or tuple(
                after - before
                for before, after in zip(research_before, research_after, strict=True)
            )
            != (4, 4, 8)
            or (strategy_after.status, benchmark_after.status) != statuses_before
        ):
            raise RuntimeError("Formal Holdout persistence deltas are invalid.")
    finally:
        await resources.engine.dispose()

    if _m1_10_hashes() != (
        EXPECTED_M1_10_RESULT_HASH,
        EXPECTED_M1_10_RESULT_HASH,
    ):
        raise RuntimeError("M1-10 compatibility check failed.")
    if HoldoutProtocolArtifactStore(PROTOCOL_ROOT).load() != protocol_artifact:
        raise RuntimeError("M1-12 Protocol changed during execution.")
    if HoldoutDatasetArtifactStore(BOUND_ROOT).load() != bound_artifact:
        raise RuntimeError("M1-13 Bound Dataset changed during execution.")
    if snapshot_store.require_valid(snapshot.snapshot_id) != snapshot:
        raise RuntimeError("Frozen Holdout Snapshot changed during execution.")
    try:
        guard.require_ordinary_research_allowed(start=HOLDOUT_START, end=HOLDOUT_END)
    except ResearchProtocolError:
        pass
    else:
        raise RuntimeError("Ordinary research guard changed during execution.")
    return {
        "status": "succeeded",
        "provider_calls": 0,
        "protocol_hash": protocol.protocol_hash,
        "bound_dataset_hash": binding.bound_dataset_hash,
        "snapshot_id": str(snapshot.snapshot_id),
        "snapshot_hash": snapshot.snapshot_hash,
        "qualification_hash": qualification.qualification_hash,
        "initial_state": "FETCHED_NOT_EVALUATED",
        "final_state": "EVALUATED",
        "reservation_history": protocol_artifact.reservation.state.name,
        "authorization_hash": authorization.authorization_hash,
        "seal_hash": seal.seal_hash,
        "seal_timing": "before_first_formal_evaluation_bar",
        "warmup_timestamps": warmup,
        "corporate_action_schedule_count": evaluation_action_count,
        "ordinary_guard_blocked": ordinary_guard_blocked,
        "formal": formal.result.model_dump(mode="json"),
        "observation": formal.observation.model_dump(mode="json"),
        "replay": replay.model_dump(mode="json"),
        "observation_count": execution_artifacts.observation_count(),
        "research_counts_before": research_before,
        "research_counts_after": research_after,
        "production_counts_before": production_before,
        "production_counts_after": production_after,
        "governance_status_before": [item.value for item in statuses_before],
        "governance_status_after": [
            strategy_after.status.value,
            benchmark_after.status.value,
        ],
        "m1_10_result_hash": EXPECTED_M1_10_RESULT_HASH,
        "offline_reproducible": True,
        "current_datahub_used": False,
    }


def main() -> int:
    try:
        result = asyncio.run(execute_offline())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
