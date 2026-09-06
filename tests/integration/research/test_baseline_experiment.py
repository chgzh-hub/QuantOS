"""Full synthetic Strategy-vs-Benchmark governed research experiment."""

import asyncio
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select

from quantos.backtest import (
    BacktestArtifactStore,
    BacktestQueryService,
    BacktestResultService,
    BacktestService,
    SQLAlchemyBacktestArtifactRepository,
    SQLAlchemyBacktestMetricsRepository,
    SQLAlchemyBacktestPersistenceUnitOfWork,
    SQLAlchemyBacktestRunRepository,
)
from quantos.config import Settings
from quantos.core.enums import StrategyStatus
from quantos.core.models import StrategyRuntimeSpec
from quantos.core.strategy_hashing import hash_strategy_specification
from quantos.db import create_database_resources
from quantos.persistence.models import (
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
    ResearchExperiment,
    ResearchExperimentExecutionError,
    ResearchExperimentService,
    ResearchExperimentStatus,
    ResearchExperimentValidationError,
)
from quantos.strategy.research import register_research_strategies
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeRegistry
from tests.fixtures.research import (
    ResearchGovernanceFixture,
    create_research_snapshot,
    research_config,
    research_governance,
)
from tests.fixtures.strategy_runtime import (
    MemoryStrategyRepository,
    MemoryStrategySpecificationRepository,
)
from tests.unit.backtest.helpers import MemoryStrategyVersionRepository

FACT_MODELS = (
    SignalORM,
    OrderIntentORM,
    RiskDecisionORM,
    OrderORM,
    TradeORM,
    PositionORM,
    PortfolioSnapshotORM,
)
METRIC_QUANTUM = Decimal("0.000000000000000001")


async def fact_counts(settings: Settings) -> tuple[int, ...]:
    resources = create_database_resources(settings)
    try:
        async with resources.session_factory() as session:
            counts: list[int] = []
            for model in FACT_MODELS:
                value = await session.scalar(select(func.count()).select_from(model))
                counts.append(int(value or 0))
            return tuple(counts)
    finally:
        await resources.engine.dispose()


async def backtest_run_count(settings: Settings) -> int:
    resources = create_database_resources(settings)
    try:
        async with resources.session_factory() as session:
            return int(
                await session.scalar(select(func.count()).select_from(BacktestRunORM))
                or 0
            )
    finally:
        await resources.engine.dispose()


def memory_backtests(
    governance: ResearchGovernanceFixture,
    snapshot_store: object,
) -> BacktestService:
    from quantos.data.snapshot import DatasetSnapshotStore

    assert isinstance(snapshot_store, DatasetSnapshotStore)
    registry = register_research_strategies(StrategyRuntimeRegistry())
    registry.freeze()
    return BacktestService(
        strategies=MemoryStrategyRepository(governance.strategies),
        strategy_versions=MemoryStrategyVersionRepository(governance.versions),
        strategy_specifications=MemoryStrategySpecificationRepository(
            (
                (
                    governance.benchmark_version.strategy_version_id,
                    governance.specifications[0],
                ),
                (
                    governance.trend_version.strategy_version_id,
                    governance.specifications[1],
                ),
            )
        ),
        snapshot_store=snapshot_store,
        runtime_factory=StrategyRuntimeFactory(registry),
    )


def experiment(
    governance: ResearchGovernanceFixture,
    fixture: object,
) -> ResearchExperiment:
    from tests.fixtures.research import ResearchSnapshotFixture

    assert isinstance(fixture, ResearchSnapshotFixture)
    return ResearchExperiment(
        name="M1-01 synthetic governed baseline",
        created_by="human:test-researcher",
        strategy_version_id=governance.trend_version.strategy_version_id,
        benchmark_strategy_version_id=(
            governance.benchmark_version.strategy_version_id
        ),
        dataset_snapshot_id=fixture.snapshot.snapshot_id,
        backtest_config=research_config(fixture),
        hypothesis=(
            "A transparent trend filter may reduce downside exposure in this "
            "artificial trend-then-decline sequence."
        ),
    )


def quantized_ratio(numerator: str, denominator: str) -> Decimal:
    return (Decimal(numerator) / Decimal(denominator) - Decimal("1")).quantize(
        METRIC_QUANTUM,
        rounding=ROUND_HALF_EVEN,
    )


def test_full_synthetic_research_experiment_is_persisted_and_reproducible(
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        fixture = await create_research_snapshot(tmp_path / "snapshot")
        governance = research_governance()
        resources = create_database_resources(test_database_settings)
        try:
            strategy_repository = SQLAlchemyStrategyRepository(
                resources.session_factory
            )
            version_repository = SQLAlchemyStrategyVersionRepository(
                resources.session_factory
            )
            specification_repository = SQLAlchemyStrategySpecificationRepository(
                resources.session_factory
            )
            for strategy in governance.strategies:
                existing_strategy = await strategy_repository.get_by_code(
                    strategy.strategy_code
                )
                if existing_strategy is None:
                    await strategy_repository.add(strategy)
                else:
                    assert existing_strategy.strategy_id == strategy.strategy_id
            for version, specification in zip(
                governance.versions,
                governance.specifications,
                strict=True,
            ):
                existing_version = await version_repository.get_by_id(
                    version.strategy_version_id
                )
                if existing_version is None:
                    await version_repository.add(version)
                else:
                    assert existing_version.spec_hash == version.spec_hash
                    assert existing_version.code_hash == version.code_hash
                assert version.spec_hash is not None
                existing_specification = (
                    await specification_repository.get_by_strategy_version(
                        version.strategy_version_id
                    )
                )
                if existing_specification is None:
                    await specification_repository.add(
                        version.strategy_version_id,
                        specification,
                        version.spec_hash,
                    )
                else:
                    assert hash_strategy_specification(
                        existing_specification
                    ) == version.spec_hash

            registry = register_research_strategies(StrategyRuntimeRegistry())
            registry.freeze()
            backtests = BacktestService(
                strategies=strategy_repository,
                strategy_versions=version_repository,
                strategy_specifications=specification_repository,
                snapshot_store=fixture.store,
                runtime_factory=StrategyRuntimeFactory(registry),
            )
            run_repository = SQLAlchemyBacktestRunRepository(
                resources.session_factory
            )
            metrics_repository = SQLAlchemyBacktestMetricsRepository(
                resources.session_factory
            )
            artifact_repository = SQLAlchemyBacktestArtifactRepository(
                resources.session_factory
            )
            artifact_store = BacktestArtifactStore(tmp_path / "artifacts")
            results = BacktestResultService(
                artifacts=artifact_store,
                unit_of_work=SQLAlchemyBacktestPersistenceUnitOfWork(
                    resources.session_factory
                ),
            )
            queries = BacktestQueryService(
                runs=run_repository,
                metrics=metrics_repository,
                artifacts=artifact_repository,
                artifact_store=artifact_store,
            )
            service = ResearchExperimentService(
                backtests=backtests,
                results=results,
                queries=queries,
                snapshot_store=fixture.store,
            )
            declaration = experiment(governance, fixture)
            before_facts = await fact_counts(test_database_settings)

            with pytest.raises(
                ResearchExperimentValidationError,
                match="planned",
            ):
                await service.run(
                    declaration.model_copy(
                        update={"status": ResearchExperimentStatus.RUNNING}
                    )
                )

            first = await service.run(declaration)
            second = await service.run(declaration)

            assert first.strategy_run_id != first.benchmark_run_id
            assert {
                first.strategy_run_id,
                first.benchmark_run_id,
            }.isdisjoint({second.strategy_run_id, second.benchmark_run_id})
            assert first.strategy_input_hash == second.strategy_input_hash
            assert first.benchmark_input_hash == second.benchmark_input_hash
            assert first.strategy_result_hash == second.strategy_result_hash
            assert first.benchmark_result_hash == second.benchmark_result_hash
            assert first.strategy_metrics_hash == second.strategy_metrics_hash
            assert first.benchmark_metrics_hash == second.benchmark_metrics_hash
            assert first.experiment_input_hash == second.experiment_input_hash
            assert first.experiment_result_hash == second.experiment_result_hash
            assert first.comparison == second.comparison

            assert first.benchmark_metrics.end_equity == Decimal("988")
            assert first.benchmark_metrics.total_return == Decimal("-0.012")
            assert first.benchmark_metrics.max_drawdown == quantized_ratio(
                "988", "1006"
            )
            assert first.benchmark_metrics.trades_count == 1
            assert first.strategy_metrics.end_equity == Decimal("994")
            assert first.strategy_metrics.total_return == Decimal("-0.006")
            assert first.strategy_metrics.max_drawdown == quantized_ratio(
                "994", "1002"
            )
            assert first.strategy_metrics.trades_count == 2
            assert first.comparison.total_return.delta == Decimal("0.006")
            assert first.comparison.trades_count.delta == 1
            assert first.comparison.annualized_return.delta is not None
            assert first.comparison.annualized_volatility.delta is not None
            assert first.comparison.sharpe_ratio.delta is not None
            assert first.comparison.turnover.delta is not None
            assert first.conclusion is None

            for run_id in (
                first.benchmark_run_id,
                first.strategy_run_id,
                second.benchmark_run_id,
                second.strategy_run_id,
            ):
                assert await queries.get_run(run_id) is not None
                assert await queries.get_metrics(run_id) is not None
                assert len(await queries.get_artifacts(run_id)) == 2

            stored_benchmark = await queries.get_run(first.benchmark_run_id)
            stored_strategy = await queries.get_run(first.strategy_run_id)
            assert stored_benchmark is not None
            assert stored_strategy is not None
            assert stored_benchmark.dataset_snapshot_id == (
                stored_strategy.dataset_snapshot_id
            )
            assert stored_benchmark.dataset_snapshot_hash == (
                stored_strategy.dataset_snapshot_hash
            )
            assert stored_benchmark.config_hash == stored_strategy.config_hash

            benchmark_version = await version_repository.get_by_id(
                governance.benchmark_version.strategy_version_id
            )
            trend_version = await version_repository.get_by_id(
                governance.trend_version.strategy_version_id
            )
            assert benchmark_version is not None
            assert trend_version is not None
            assert benchmark_version.status is StrategyStatus.TESTING
            assert trend_version.status is StrategyStatus.TESTING
            assert benchmark_version.approved_at is None
            assert trend_version.approved_at is None

            good_benchmark, good_trend = governance.specifications
            unknown_runtime = StrategyRuntimeSpec(
                runtime_id="unregistered_research_runtime",
                runtime_version="1.0.0",
                parameter_schema_version=1,
            )
            bad_trend_spec = good_trend.model_copy(
                update={"runtime": unknown_runtime}
            )
            bad_trend_version = governance.trend_version.model_copy(
                update={"spec_hash": hash_strategy_specification(bad_trend_spec)}
            )
            trend_unknown = ResearchGovernanceFixture(
                strategies=governance.strategies,
                versions=(governance.benchmark_version, bad_trend_version),
                specifications=(good_benchmark, bad_trend_spec),
            )
            trend_unknown_service = ResearchExperimentService(
                backtests=memory_backtests(trend_unknown, fixture.store),
                results=results,
                queries=queries,
                snapshot_store=fixture.store,
            )
            before_trend_failure = await backtest_run_count(test_database_settings)
            with pytest.raises(
                ResearchExperimentExecutionError,
                match="Research strategy could not start",
            ):
                await trend_unknown_service.run(experiment(trend_unknown, fixture))
            assert await backtest_run_count(test_database_settings) == (
                before_trend_failure + 1
            )

            bad_benchmark_spec = good_benchmark.model_copy(
                update={"runtime": unknown_runtime}
            )
            bad_benchmark_version = governance.benchmark_version.model_copy(
                update={"spec_hash": hash_strategy_specification(bad_benchmark_spec)}
            )
            benchmark_unknown = ResearchGovernanceFixture(
                strategies=governance.strategies,
                versions=(bad_benchmark_version, governance.trend_version),
                specifications=(bad_benchmark_spec, good_trend),
            )
            benchmark_unknown_service = ResearchExperimentService(
                backtests=memory_backtests(benchmark_unknown, fixture.store),
                results=results,
                queries=queries,
                snapshot_store=fixture.store,
            )
            before_benchmark_failure = await backtest_run_count(
                test_database_settings
            )
            with pytest.raises(
                ResearchExperimentExecutionError,
                match="Benchmark could not start",
            ):
                await benchmark_unknown_service.run(
                    experiment(benchmark_unknown, fixture)
                )
            assert (
                await backtest_run_count(test_database_settings)
                == before_benchmark_failure
            )

            assert await fact_counts(test_database_settings) == before_facts
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())
