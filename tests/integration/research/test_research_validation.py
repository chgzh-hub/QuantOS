"""Full six-run chronological research validation and failure gates."""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Protocol
from uuid import uuid4

import pytest
from pydantic import ValidationError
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
from quantos.core.enums import (
    AssetType,
    StrategyParameterType,
    StrategyStatus,
    Timeframe,
)
from quantos.core.models import (
    Bar,
    FrequencySpec,
    ParameterSpec,
    Strategy,
    StrategyRuntimeSpec,
    StrategySpecification,
    StrategyVersion,
    UniverseSpec,
)
from quantos.core.strategy_hashing import hash_strategy_specification
from quantos.data.snapshot import DatasetSnapshotStore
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
    DatasetSnapshotSlicer,
    ResearchCostStressExperimentService,
    ResearchExperimentService,
    ResearchProtocolError,
    ResearchSplitType,
    ResearchValidationExperiment,
    ResearchValidationExperimentService,
    ResearchValidationResult,
    WalkForwardExperimentService,
    WarmupRangeResolver,
)
from quantos.research.sensitivity_service import (
    ParameterSensitivityExperimentService,
)
from quantos.research.sensitivity_validation import ParameterSensitivityPreflight
from quantos.strategy.research import (
    RESEARCH_RUNTIME_VERSION,
    register_research_strategies,
)
from quantos.strategy.runtime import (
    StrategyHistoryRequirement,
    StrategyParameters,
    StrategyRuntimeCapabilities,
    StrategyRuntimeDefinition,
    StrategyRuntimeFactory,
    StrategyRuntimeRegistry,
)
from tests.fixtures.research import ResearchGovernanceFixture
from tests.fixtures.research_validation import (
    ValidationDatasetFixture,
    create_validation_dataset,
    validation_governance,
)

FACT_MODELS = (
    SignalORM,
    OrderIntentORM,
    RiskDecisionORM,
    OrderORM,
    TradeORM,
    PositionORM,
    PortfolioSnapshotORM,
)


@dataclass(frozen=True, slots=True)
class ValidationSystem:
    pairs: ResearchExperimentService
    service: ResearchValidationExperimentService
    cost_service: ResearchCostStressExperimentService
    walk_forward_service: WalkForwardExperimentService
    sensitivity_service: ParameterSensitivityExperimentService
    queries: BacktestQueryService
    version_repository: SQLAlchemyStrategyVersionRepository


class SnapshotFixture(Protocol):
    @property
    def snapshot_store(self) -> DatasetSnapshotStore: ...


class GovernanceFixture(Protocol):
    @property
    def strategies(self) -> Sequence[Strategy]: ...

    @property
    def versions(self) -> Sequence[StrategyVersion]: ...

    @property
    def specifications(self) -> Sequence[StrategySpecification]: ...


async def counts(
    settings: Settings, models: tuple[type[object], ...]
) -> tuple[int, ...]:
    resources = create_database_resources(settings)
    try:
        async with resources.session_factory() as session:
            values = []
            for model in models:
                value = await session.scalar(select(func.count()).select_from(model))
                values.append(int(value or 0))
            return tuple(values)
    finally:
        await resources.engine.dispose()


async def run_count(settings: Settings) -> int:
    return (await counts(settings, (BacktestRunORM,)))[0]


async def build_system(
    *,
    settings: Settings,
    fixture: SnapshotFixture,
    governance: GovernanceFixture,
    artifacts: Path,
    registry: StrategyRuntimeRegistry | None = None,
) -> ValidationSystem:
    resources = create_database_resources(settings)
    strategy_repository = SQLAlchemyStrategyRepository(resources.session_factory)
    version_repository = SQLAlchemyStrategyVersionRepository(resources.session_factory)
    specification_repository = SQLAlchemyStrategySpecificationRepository(
        resources.session_factory
    )
    for strategy in governance.strategies:
        existing_strategy = await strategy_repository.get_by_code(
            strategy.strategy_code
        )
        if existing_strategy is None:
            await strategy_repository.add(strategy)
        elif (
            existing_strategy.strategy_id != strategy.strategy_id
            or existing_strategy.strategy_code != strategy.strategy_code
        ):
            raise AssertionError("Strategy fixture identity conflict")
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
        elif (
            existing_version.strategy_id != version.strategy_id
            or existing_version.version != version.version
            or existing_version.status is not version.status
            or existing_version.spec_hash != version.spec_hash
            or existing_version.code_hash != version.code_hash
            or existing_version.git_commit != version.git_commit
        ):
            raise AssertionError("StrategyVersion fixture identity conflict")
        assert version.spec_hash is not None
        existing_specification = await specification_repository.get_by_strategy_version(
            version.strategy_version_id
        )
        if existing_specification is None:
            await specification_repository.add(
                version.strategy_version_id,
                specification,
                version.spec_hash,
            )
        elif hash_strategy_specification(existing_specification) != (version.spec_hash):
            raise AssertionError("Specification fixture identity conflict")
    runtime_registry = registry or register_research_strategies(
        StrategyRuntimeRegistry()
    )
    if not runtime_registry.is_frozen:
        runtime_registry.freeze()
    runtime_factory = StrategyRuntimeFactory(runtime_registry)
    backtests = BacktestService(
        strategies=strategy_repository,
        strategy_versions=version_repository,
        strategy_specifications=specification_repository,
        snapshot_store=fixture.snapshot_store,
        runtime_factory=runtime_factory,
    )
    artifact_store = BacktestArtifactStore(artifacts)
    queries = BacktestQueryService(
        runs=SQLAlchemyBacktestRunRepository(resources.session_factory),
        metrics=SQLAlchemyBacktestMetricsRepository(resources.session_factory),
        artifacts=SQLAlchemyBacktestArtifactRepository(resources.session_factory),
        artifact_store=artifact_store,
    )
    pairs = ResearchExperimentService(
        backtests=backtests,
        results=BacktestResultService(
            artifacts=artifact_store,
            unit_of_work=SQLAlchemyBacktestPersistenceUnitOfWork(
                resources.session_factory
            ),
        ),
        queries=queries,
        snapshot_store=fixture.snapshot_store,
    )
    return ValidationSystem(
        pairs=pairs,
        service=ResearchValidationExperimentService(
            pairs=pairs,
            slicer=DatasetSnapshotSlicer(fixture.snapshot_store),
            warmup=WarmupRangeResolver(fixture.snapshot_store),
        ),
        cost_service=ResearchCostStressExperimentService(
            pairs=pairs,
            slicer=DatasetSnapshotSlicer(fixture.snapshot_store),
            warmup=WarmupRangeResolver(fixture.snapshot_store),
        ),
        walk_forward_service=WalkForwardExperimentService(
            pairs=pairs,
            slicer=DatasetSnapshotSlicer(fixture.snapshot_store),
            context=WarmupRangeResolver(fixture.snapshot_store),
        ),
        sensitivity_service=ParameterSensitivityExperimentService(
            pairs=pairs,
            slicer=DatasetSnapshotSlicer(fixture.snapshot_store),
            context=WarmupRangeResolver(fixture.snapshot_store),
            preflight=ParameterSensitivityPreflight(
                strategies=strategy_repository,
                versions=version_repository,
                specifications=specification_repository,
                runtime_factory=runtime_factory,
            ),
        ),
        queries=queries,
        version_repository=version_repository,
    )


def declaration(
    fixture: ValidationDatasetFixture,
    governance: ResearchGovernanceFixture,
) -> ResearchValidationExperiment:
    return ResearchValidationExperiment(
        dataset_plan=fixture.plan,
        strategy_version_id=governance.trend_version.strategy_version_id,
        benchmark_version_id=governance.benchmark_version.strategy_version_id,
        backtest_settings=fixture.settings,
        hypothesis=(
            "A fixed SMA rule may behave differently across artificial regimes."
        ),
        created_by="human:test-researcher",
    )


def result_run_ids(result: object) -> set[object]:
    assert isinstance(result, ResearchValidationResult)
    return {
        run_id
        for item in result.ordered_results
        for run_id in (item.run.benchmark_run_id, item.run.strategy_run_id)
    }


def test_six_run_validation_is_persisted_isolated_and_deterministic(
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        fixture = await create_validation_dataset(tmp_path / "dataset")
        await fixture.bar_store.write_bars(
            (
                Bar(
                    symbol="TEST_A",
                    exchange="TESTEX",
                    timestamp=fixture.plan.development.start + timedelta(hours=12),
                    open=Decimal("999"),
                    high=Decimal("999"),
                    low=Decimal("999"),
                    close=Decimal("999"),
                    volume=Decimal("1000"),
                    timeframe=Timeframe.ONE_DAY,
                ),
            ),
            source="synthetic-current-datahub-drift",
        )
        governance = validation_governance()
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=tmp_path / "artifacts",
        )
        experiment = declaration(fixture, governance)
        before_runs = await run_count(test_database_settings)
        before_facts = await counts(test_database_settings, FACT_MODELS)

        first = await system.service.run(experiment)
        second = await system.service.run(experiment)

        assert await run_count(test_database_settings) == before_runs + 12
        assert len(result_run_ids(first)) == 6
        assert len(result_run_ids(second)) == 6
        assert result_run_ids(first).isdisjoint(result_run_ids(second))
        assert first.input_hash == second.input_hash
        assert first.result_hash == second.result_hash
        assert first.plan_hash == fixture.plan.plan_hash
        assert first.base_snapshot_hash == fixture.base_snapshot.snapshot_hash
        assert [item.split_type for item in first.ordered_results] == [
            ResearchSplitType.DEVELOPMENT,
            ResearchSplitType.VALIDATION,
            ResearchSplitType.OUT_OF_SAMPLE,
        ]

        for first_split, second_split, expected_bars in zip(
            first.ordered_results,
            second.ordered_results,
            (30, 20, 20),
            strict=True,
        ):
            assert first_split.run.snapshot_id == second_split.run.snapshot_id
            assert first_split.run.snapshot_hash == second_split.run.snapshot_hash
            assert first_split.run.strategy_input_hash == (
                second_split.run.strategy_input_hash
            )
            assert first_split.run.benchmark_input_hash == (
                second_split.run.benchmark_input_hash
            )
            assert first_split.run.strategy_result_hash == (
                second_split.run.strategy_result_hash
            )
            assert first_split.run.benchmark_result_hash == (
                second_split.run.benchmark_result_hash
            )
            assert first_split.run.strategy_metrics_hash == (
                second_split.run.strategy_metrics_hash
            )
            assert first_split.run.benchmark_metrics_hash == (
                second_split.run.benchmark_metrics_hash
            )
            assert first_split.comparison == second_split.comparison
            assert first_split.strategy_metrics.start_equity == 1000
            assert first_split.benchmark_metrics.start_equity == 1000
            assert first_split.run.warmup_start < (first_split.run.evaluation_start)
            for run_id in (
                first_split.run.strategy_run_id,
                first_split.run.benchmark_run_id,
            ):
                persisted = await system.queries.get_run(run_id)
                assert persisted is not None
                assert persisted.processed_bars == expected_bars
                assert persisted.dataset_snapshot_id == first_split.run.snapshot_id
                assert persisted.dataset_snapshot_hash == first_split.run.snapshot_hash
                assert len(await system.queries.get_artifacts(run_id)) == 2

        strategy_parameters = {
            item.run.strategy_parameter_hash for item in first.ordered_results
        }
        benchmark_parameters = {
            item.run.benchmark_parameter_hash for item in first.ordered_results
        }
        assert len(strategy_parameters) == 1
        assert len(benchmark_parameters) == 1
        assert not hasattr(first, "best_split")
        assert not hasattr(first, "best_strategy")
        assert not hasattr(
            first.robustness_summary, "outperformed_return_in_all_splits"
        )
        expected_metrics = {
            ResearchSplitType.DEVELOPMENT: (
                (
                    "0.028000000000000000",
                    "0.415950625534897900",
                    "0E-18",
                    "0.002911419754746266",
                    "82.463086667986890000",
                    "0.099651384595145695",
                    1,
                    "1028.000000000000000000",
                ),
                (
                    "0.028000000000000000",
                    "0.415950625534897900",
                    "0E-18",
                    "0.002911419754746266",
                    "82.463086667986890000",
                    "0.099651384595145695",
                    1,
                    "1028.000000000000000000",
                ),
            ),
            ResearchSplitType.VALIDATION: (
                (
                    "0.009000000000000000",
                    "0.187957804239979000",
                    "-0.018849206349206349",
                    "0.200491578750024600",
                    "0.687767031404737000",
                    "0.122109898909018116",
                    1,
                    "1009.000000000000000000",
                ),
                (
                    "0.104000000000000000",
                    "5.698953084387039000",
                    "0E-18",
                    "0.109205435475090530",
                    "12.099031281374133000",
                    "1.873790166473093302",
                    16,
                    "1104.000000000000000000",
                ),
            ),
            ResearchSplitType.OUT_OF_SAMPLE: (
                (
                    "0.009000000000000000",
                    "0.187957804239979000",
                    "-0.022817460317460317",
                    "0.260361445846962600",
                    "0.579778658084144000",
                    "0.106286974832046526",
                    1,
                    "1009.000000000000000000",
                ),
                (
                    "0.126000000000000000",
                    "8.788979068840938000",
                    "0E-18",
                    "0.138384336701088520",
                    "11.474302525213275000",
                    "1.388541165142031777",
                    14,
                    "1126.000000000000000000",
                ),
            ),
        }

        def fingerprint(
            metrics: object,
        ) -> tuple[str, str, str, str, str, str, int, str]:
            from quantos.backtest import BacktestMetrics

            assert isinstance(metrics, BacktestMetrics)
            optional_values = (
                metrics.annualized_return,
                metrics.annualized_volatility,
                metrics.sharpe_ratio,
                metrics.turnover,
            )
            assert all(value is not None for value in optional_values)
            return (
                str(metrics.total_return),
                str(metrics.annualized_return),
                str(metrics.max_drawdown),
                str(metrics.annualized_volatility),
                str(metrics.sharpe_ratio),
                str(metrics.turnover),
                metrics.trades_count,
                str(metrics.end_equity),
            )

        for split_result in first.ordered_results:
            benchmark_expected, strategy_expected = expected_metrics[
                split_result.split_type
            ]
            assert fingerprint(split_result.benchmark_metrics) == benchmark_expected
            assert fingerprint(split_result.strategy_metrics) == strategy_expected

        with pytest.raises(ValidationError, match="frozen"):
            setattr(first, "plan_hash", "0" * 64)
        tampered_runtime = first.model_dump()
        tampered_runtime["validation"]["run"]["strategy_parameter_hash"] = "9" * 64
        with pytest.raises(ValidationError, match="Runtime provenance changed"):
            ResearchValidationResult.model_validate(tampered_runtime)
        tampered_result = first.model_dump()
        tampered_result["result_hash"] = "0" * 64
        with pytest.raises(ValidationError, match="result hash is inconsistent"):
            ResearchValidationResult.model_validate(tampered_result)

        benchmark_version = await system.version_repository.get_by_id(
            governance.benchmark_version.strategy_version_id
        )
        strategy_version = await system.version_repository.get_by_id(
            governance.trend_version.strategy_version_id
        )
        assert benchmark_version is not None
        assert strategy_version is not None
        assert benchmark_version.status is StrategyStatus.TESTING
        assert strategy_version.status is StrategyStatus.TESTING
        assert benchmark_version.approved_at is None
        assert strategy_version.approved_at is None
        assert await counts(test_database_settings, FACT_MODELS) == before_facts

    asyncio.run(scenario())


class FailureProbeParameters(StrategyParameters):
    fail_at: str


class FailureProbe:
    def __init__(self, parameters: FailureProbeParameters) -> None:
        self.parameters = parameters

    async def on_start(self, context: object) -> None:
        from quantos.backtest import BacktestContext

        assert isinstance(context, BacktestContext)
        if context.config.start.isoformat() == self.parameters.fail_at:
            raise RuntimeError("synthetic controlled failure")

    async def on_bar(self, context: object, bar: object) -> None:
        return None

    async def on_finish(self, context: object) -> None:
        return None


def failure_factory(parameters: StrategyParameters) -> FailureProbe:
    if not isinstance(parameters, FailureProbeParameters):
        raise TypeError("Failure probe parameters are required")
    return FailureProbe(parameters)


def failure_governance(
    fail_at: str,
    strategy_code: str,
) -> ResearchGovernanceFixture:
    baseline = validation_governance()
    benchmark = baseline.strategies[0]
    benchmark_version = baseline.versions[0]
    benchmark_spec = baseline.specifications[0]
    probe = Strategy(
        strategy_code=strategy_code,
        name="Controlled split failure probe",
    )
    probe_spec = StrategySpecification(
        strategy_id=probe.strategy_id,
        version="1.0.0",
        hypothesis="Exercise sequential split failure gates only.",
        universe=UniverseSpec(
            asset_types=(AssetType.STOCK,),
            symbols=("TEST_A",),
        ),
        frequency=FrequencySpec(bar=Timeframe.ONE_DAY),
        runtime=StrategyRuntimeSpec(
            runtime_id=strategy_code,
            runtime_version="1.0.0",
            parameter_schema_version=1,
        ),
        parameters=(
            ParameterSpec(
                name="fail_at",
                parameter_type=StrategyParameterType.STRING,
                value=fail_at,
            ),
        ),
    )
    probe_version = StrategyVersion(
        strategy_id=probe.strategy_id,
        version="1.0.0",
        status=StrategyStatus.TESTING,
        spec_hash=hash_strategy_specification(probe_spec),
        code_hash="3" * 64,
        git_commit="2" * 40,
    )
    return ResearchGovernanceFixture(
        strategies=(benchmark, probe),
        versions=(benchmark_version, probe_version),
        specifications=(benchmark_spec, probe_spec),
    )


@pytest.mark.parametrize(
    ("failure_split", "expected_runs"),
    [
        (ResearchSplitType.DEVELOPMENT, 2),
        (ResearchSplitType.VALIDATION, 4),
        (ResearchSplitType.OUT_OF_SAMPLE, 6),
    ],
)
def test_split_failure_stops_later_stages_and_keeps_completed_runs(
    failure_split: ResearchSplitType,
    expected_runs: int,
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        root = tmp_path / f"failure-{failure_split.value}-{uuid4().hex}"
        fixture = await create_validation_dataset(root / "dataset")
        target = next(
            item
            for item in fixture.plan.ordered_splits
            if item.split_type is failure_split
        )
        probe_code = f"split_failure_probe_{uuid4().hex}"
        governance = failure_governance(target.start.isoformat(), probe_code)
        registry = register_research_strategies(StrategyRuntimeRegistry())
        registry.register(
            StrategyRuntimeDefinition(
                strategy_code=probe_code,
                runtime_id=probe_code,
                runtime_version=RESEARCH_RUNTIME_VERSION,
                parameter_schema_version=1,
                parameter_model=FailureProbeParameters,
                factory=failure_factory,
                capabilities=StrategyRuntimeCapabilities(),
                history_requirement=StrategyHistoryRequirement(minimum_history_bars=0),
            )
        )
        registry.freeze()
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=root / "artifacts",
            registry=registry,
        )
        experiment = ResearchValidationExperiment(
            dataset_plan=fixture.plan,
            strategy_version_id=governance.trend_version.strategy_version_id,
            benchmark_version_id=governance.benchmark_version.strategy_version_id,
            backtest_settings=fixture.settings,
            hypothesis="Controlled failure gate test.",
            created_by="human:test-researcher",
        )
        before = await run_count(test_database_settings)

        with pytest.raises(ResearchProtocolError, match=failure_split.value):
            await system.service.run(experiment)

        assert await run_count(test_database_settings) == before + expected_runs

    asyncio.run(scenario())
