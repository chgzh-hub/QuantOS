"""Execute or safely resume the fixed, fully offline M1-10 research protocol."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import func, select

from quantos.backtest import (
    BacktestArtifactStore,
    BacktestQueryService,
    BacktestResultService,
    BacktestService,
    CommissionModelType,
    CommissionSpec,
    CorporateActionLedger,
    ExecutionCostConfig,
    SlippageModelType,
    SlippageSpec,
    SQLAlchemyBacktestArtifactRepository,
    SQLAlchemyBacktestMetricsRepository,
    SQLAlchemyBacktestPersistenceUnitOfWork,
    SQLAlchemyBacktestRunRepository,
)
from quantos.config import load_settings
from quantos.core.enums import (
    AdjustmentType,
    CorporateActionAccountingMode,
    Timeframe,
)
from quantos.data import HistoricalBarsRequest
from quantos.data.calendar import TradingCalendarRequest
from quantos.data.real_market.warmup_context_scope import (
    M1_10_BASE_SNAPSHOT_HASH,
    M1_10_BASE_SNAPSHOT_ID,
)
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
    DatasetSnapshotSlicer,
    ResearchBacktestSettings,
    ResearchDatasetPlan,
    ResearchExperimentService,
    ResearchSplitType,
    ResearchTimeSplit,
    WarmupRangeResolver,
)
from quantos.research.oos_artifacts import (
    RealMarketOOSArtifactStore,
    load_observation,
    load_result,
)
from quantos.research.oos_models import (
    GovernedRuntimeLock,
    OOSObservationRecord,
    OOSRunFacts,
    RealMarketOOSPlan,
    RealMarketOOSResult,
)
from quantos.research.oos_service import RealMarketOOSExperimentService
from quantos.strategy.research import register_research_strategies
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeRegistry

UTC = timezone.utc
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = PROJECT_ROOT / "data" / "parquet"
BACKTEST_ARTIFACT_ROOT = DATA_ROOT / "research"
EXPERIMENT_ARTIFACT_ROOT = BACKTEST_ARTIFACT_ROOT / "m1-10"
BENCHMARK_VERSION_ID = UUID("00000000-0000-0000-0000-000000001701")
STRATEGY_VERSION_ID = UUID("00000000-0000-0000-0000-000000001702")
PRODUCTION_FACT_MODELS = (
    SignalORM,
    OrderIntentORM,
    RiskDecisionORM,
    OrderORM,
    TradeORM,
    PositionORM,
    PortfolioSnapshotORM,
)
RESEARCH_MODELS = (BacktestRunORM, BacktestMetricsORM, BacktestArtifactORM)


async def _counts(session_factory: Any, models: Sequence[type[Any]]) -> tuple[int, ...]:
    async with session_factory() as session:
        values = []
        for model in models:
            value = await session.scalar(select(func.count()).select_from(model))
            values.append(int(value or 0))
        return tuple(values)


async def _runtime_lock(
    *,
    version_id: UUID,
    strategies: SQLAlchemyStrategyRepository,
    versions: SQLAlchemyStrategyVersionRepository,
    specifications: SQLAlchemyStrategySpecificationRepository,
    factory: StrategyRuntimeFactory,
) -> GovernedRuntimeLock:
    version = await versions.get_by_id(version_id)
    if version is None:
        raise RuntimeError("Required governed StrategyVersion is absent.")
    strategy = await strategies.get_by_id(version.strategy_id)
    specification = await specifications.get_by_strategy_version(version_id)
    if strategy is None or specification is None:
        raise RuntimeError("Required governed Strategy provenance is incomplete.")
    runtime = factory.create(
        strategy=strategy,
        strategy_version=version,
        specification=specification,
    )
    if (
        version.spec_hash is None
        or version.code_hash is None
        or version.git_commit is None
    ):
        raise RuntimeError("Required governed StrategyVersion hashes are incomplete.")
    return GovernedRuntimeLock(
        strategy_version_id=version.strategy_version_id,
        strategy_spec_hash=version.spec_hash,
        strategy_code_hash=version.code_hash,
        git_commit=version.git_commit,
        runtime_id=runtime.provenance.runtime_id,
        runtime_version=runtime.provenance.runtime_version,
        runtime_parameter_hash=runtime.provenance.runtime_parameter_hash,
    )


def _assert_fixed_parameters(
    *, strategy_parameters: dict[str, object], benchmark_parameters: dict[str, object]
) -> None:
    if strategy_parameters != {"quantity": Decimal("1"), "sma_period": 5}:
        raise RuntimeError("Strategy parameters differ from the fixed M1-10 protocol.")
    if benchmark_parameters != {"quantity": Decimal("1")}:
        raise RuntimeError("Benchmark parameters differ from the fixed M1-10 protocol.")


def _costs() -> ExecutionCostConfig:
    return ExecutionCostConfig(
        commission=CommissionSpec(
            model_type=CommissionModelType.PROPORTIONAL,
            rate=Decimal("0.001"),
        ),
        slippage=SlippageSpec(
            model_type=SlippageModelType.BPS,
            bps=Decimal("5"),
        ),
    )


def _dataset_plan(base_id: UUID, base_hash: str) -> ResearchDatasetPlan:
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
    out_of_sample = ResearchTimeSplit(
        split_type=ResearchSplitType.OUT_OF_SAMPLE,
        start=validation.end,
        end=datetime(2025, 1, 1, tzinfo=UTC),
    )
    return ResearchDatasetPlan.create(
        name="M1-10 fixed chronological SPY research",
        created_by="human:m1-10-governed-research",
        base_snapshot_id=base_id,
        base_snapshot_hash=base_hash,
        development=development,
        validation=validation,
        out_of_sample=out_of_sample,
        warmup_bars=5,
    )


def _fingerprint(result: RealMarketOOSResult) -> tuple[object, ...]:
    return tuple(
        (
            item.snapshot_hash,
            item.benchmark.input_hash,
            item.benchmark.result_hash,
            item.benchmark.metrics_hash,
            item.strategy.input_hash,
            item.strategy.result_hash,
            item.strategy.metrics_hash,
            item.comparison,
        )
        for item in result.ordered_results
    ) + (result.result_hash, result.oos_seal.seal_hash)


def _existing_rounds(plan_hash: str) -> list[RealMarketOOSResult]:
    directory = EXPERIMENT_ARTIFACT_ROOT / "rounds"
    if not directory.is_dir():
        return []
    found = [
        load_result(path) for path in sorted(directory.glob("*.json")) if path.is_file()
    ]
    return [item for item in found if item.plan_hash == plan_hash]


def _existing_observation(plan_hash: str) -> OOSObservationRecord | None:
    directory = EXPERIMENT_ARTIFACT_ROOT / "observations"
    if not directory.is_dir():
        return None
    matches = [
        load_observation(path)
        for path in sorted(directory.glob("*.json"))
        if path.is_file()
    ]
    matching = [item for item in matches if item.plan_hash == plan_hash]
    if len(matching) > 1:
        raise RuntimeError("Multiple M1-10 observation records exist.")
    return matching[0] if matching else None


def _run_summary(facts: OOSRunFacts) -> dict[str, object]:
    return facts.model_dump(mode="json")


async def run_offline() -> dict[str, object]:
    settings = load_settings()
    resources = create_database_resources(settings)
    try:
        snapshot_store = DatasetSnapshotStore(DATA_ROOT)
        base = snapshot_store.require_valid(M1_10_BASE_SNAPSHOT_ID)
        if base.snapshot_hash != M1_10_BASE_SNAPSHOT_HASH:
            raise RuntimeError("M1-10A Base Snapshot hash changed.")
        if (
            base.scope.timeframe is not Timeframe.ONE_DAY
            or base.scope.adjustment is not AdjustmentType.NONE
        ):
            raise RuntimeError("M1-10A Base Snapshot scope changed.")
        provider = SnapshotDataProvider(base.snapshot_id, snapshot_store)
        bars = await provider.get_bars(
            HistoricalBarsRequest(
                symbols=("SPY",),
                exchange="ARCX",
                start=base.scope.start,
                end=base.scope.end,
                timeframe=Timeframe.ONE_DAY,
                adjustment=AdjustmentType.NONE,
            )
        )
        sessions = await provider.get_trading_calendar(
            TradingCalendarRequest(
                exchange="ARCX",
                start=base.scope.start.date(),
                end=datetime(2024, 12, 31, tzinfo=UTC).date(),
            )
        )
        ledger = CorporateActionLedger.from_snapshot(
            snapshot=base,
            store=snapshot_store,
            mode=CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS,
        )
        if (
            len(bars.bars) != 775
            or len(sessions.sessions) != 775
            or ledger.provenance.source_record_count != 13
        ):
            raise RuntimeError("M1-10A Base Dataset counts changed.")

        strategy_repository = SQLAlchemyStrategyRepository(resources.session_factory)
        version_repository = SQLAlchemyStrategyVersionRepository(
            resources.session_factory
        )
        specification_repository = SQLAlchemyStrategySpecificationRepository(
            resources.session_factory
        )
        registry = register_research_strategies(StrategyRuntimeRegistry())
        registry.freeze()
        factory = StrategyRuntimeFactory(registry)
        strategy_lock = await _runtime_lock(
            version_id=STRATEGY_VERSION_ID,
            strategies=strategy_repository,
            versions=version_repository,
            specifications=specification_repository,
            factory=factory,
        )
        benchmark_lock = await _runtime_lock(
            version_id=BENCHMARK_VERSION_ID,
            strategies=strategy_repository,
            versions=version_repository,
            specifications=specification_repository,
            factory=factory,
        )
        strategy_spec = await specification_repository.get_by_strategy_version(
            STRATEGY_VERSION_ID
        )
        benchmark_spec = await specification_repository.get_by_strategy_version(
            BENCHMARK_VERSION_ID
        )
        if strategy_spec is None or benchmark_spec is None:
            raise RuntimeError("Fixed M1-10 Strategy specifications are absent.")
        _assert_fixed_parameters(
            strategy_parameters={
                item.name: item.value for item in strategy_spec.parameters
            },
            benchmark_parameters={
                item.name: item.value for item in benchmark_spec.parameters
            },
        )
        plan = RealMarketOOSPlan.create(
            name="M1-10 First Governed Real-Market Chronological OOS Research",
            created_by="human:m1-10-governed-research",
            dataset_plan=_dataset_plan(base.snapshot_id, base.snapshot_hash),
            settings=ResearchBacktestSettings(
                timeframe=Timeframe.ONE_DAY,
                adjustment=AdjustmentType.NONE,
                initial_cash=Decimal("10000"),
                base_currency="USD",
                seed=0,
            ),
            strategy=strategy_lock,
            benchmark=benchmark_lock,
            execution_costs=_costs(),
            corporate_action_component_hash=ledger.provenance.component_hash,
        )

        backtest_artifacts = BacktestArtifactStore(BACKTEST_ARTIFACT_ROOT)
        queries = BacktestQueryService(
            runs=SQLAlchemyBacktestRunRepository(resources.session_factory),
            metrics=SQLAlchemyBacktestMetricsRepository(resources.session_factory),
            artifacts=SQLAlchemyBacktestArtifactRepository(resources.session_factory),
            artifact_store=backtest_artifacts,
        )
        pairs = ResearchExperimentService(
            backtests=BacktestService(
                strategies=strategy_repository,
                strategy_versions=version_repository,
                strategy_specifications=specification_repository,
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
            snapshot_store=snapshot_store,
        )
        service = RealMarketOOSExperimentService(
            pairs=pairs,
            slicer=DatasetSnapshotSlicer(snapshot_store),
            warmup=WarmupRangeResolver(snapshot_store),
            snapshot_store=snapshot_store,
        )
        research_artifacts = RealMarketOOSArtifactStore(EXPERIMENT_ARTIFACT_ROOT)
        production_before = await _counts(
            resources.session_factory, PRODUCTION_FACT_MODELS
        )
        research_before = await _counts(resources.session_factory, RESEARCH_MODELS)
        rounds = _existing_rounds(plan.plan_hash)
        if len(rounds) > 2:
            raise RuntimeError("More than two M1-10 rounds already exist.")
        while len(rounds) < 2:
            completed = await service.run(
                plan,
                hypothesis=(
                    "The fixed SimpleTrendFilterResearch behavior is evaluated "
                    "without tuning against the fixed BuyAndHoldBenchmark."
                ),
                created_by="human:m1-10-governed-research",
            )
            research_artifacts.write_result(completed)
            rounds.append(completed)
            if len(rounds) == 1 and _existing_observation(plan.plan_hash) is None:
                research_artifacts.write_observation(
                    OOSObservationRecord(
                        base_snapshot_id=base.snapshot_id,
                        base_snapshot_hash=base.snapshot_hash,
                        oos_start=plan.dataset_plan.out_of_sample.start,
                        oos_end=plan.dataset_plan.out_of_sample.end,
                        strategy_version_id=plan.strategy.strategy_version_id,
                        plan_hash=plan.plan_hash,
                        result_hash=completed.result_hash,
                    )
                )
        first, second = rounds
        if _fingerprint(first) != _fingerprint(second):
            raise RuntimeError("M1-10 two-round determinism failed.")
        all_run_ids = {
            facts.run_id
            for round_result in rounds
            for split in round_result.ordered_results
            for facts in (split.benchmark, split.strategy)
        }
        if len(all_run_ids) != 12:
            raise RuntimeError("M1-10 requires 12 distinct Run IDs.")
        for run_id in all_run_ids:
            if len(await queries.get_artifacts(run_id)) != 2:
                raise RuntimeError("A persisted M1-10 run has incomplete artifacts.")
        observation = _existing_observation(plan.plan_hash)
        if observation is None or observation.statement != "2024 has now been observed":
            raise RuntimeError("M1-10 OOS observation record is absent.")
        production_after = await _counts(
            resources.session_factory, PRODUCTION_FACT_MODELS
        )
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        if production_before != production_after:
            raise RuntimeError("M1-10 changed production trading facts.")

        return {
            "status": "succeeded",
            "network_access": "not_used",
            "provider_calls": 0,
            "base": {
                "snapshot_id": str(base.snapshot_id),
                "snapshot_hash": base.snapshot_hash,
                "bars": len(bars.bars),
                "sessions": len(sessions.sessions),
                "corporate_actions": ledger.provenance.source_record_count,
                "corporate_action_component_hash": ledger.provenance.component_hash,
            },
            "plan": plan.model_dump(mode="json"),
            "rounds": [
                {
                    "experiment_id": str(item.experiment_id),
                    "result_hash": item.result_hash,
                    "seal_hash": item.oos_seal.seal_hash,
                    "splits": [
                        {
                            "split_type": split.split_type.value,
                            "snapshot_id": str(split.snapshot_id),
                            "snapshot_hash": split.snapshot_hash,
                            "warmup_start": split.warmup_start.isoformat(),
                            "evaluation_start": split.evaluation_start.isoformat(),
                            "evaluation_end": split.evaluation_end.isoformat(),
                            "benchmark": _run_summary(split.benchmark),
                            "strategy": _run_summary(split.strategy),
                            "comparison": split.comparison.model_dump(mode="json"),
                        }
                        for split in item.ordered_results
                    ],
                }
                for item in rounds
            ],
            "distinct_run_ids": len(all_run_ids),
            "deterministic": True,
            "observation": observation.model_dump(mode="json"),
            "production_counts_before": production_before,
            "production_counts_after": production_after,
            "research_counts_before": research_before,
            "research_counts_after": research_after,
            "db_password_source": "runtime configuration only",
        }
    finally:
        await resources.engine.dispose()


def main() -> int:
    try:
        result = asyncio.run(run_offline())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
