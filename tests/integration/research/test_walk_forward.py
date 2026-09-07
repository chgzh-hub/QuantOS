"""Real fixed-parameter multi-window temporal robustness tests."""

import asyncio
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from quantos.backtest import ExecutionCostConfig
from quantos.config import Settings
from quantos.core.enums import AdjustmentType, Timeframe
from quantos.core.models import Bar
from quantos.data.contracts import HistoricalBarsRequest
from quantos.data.snapshot import (
    DatasetComponentType,
    DatasetSnapshotError,
    SnapshotDataProvider,
)
from quantos.research import (
    DatasetSnapshotSlicer,
    ResearchCostScenario,
    ResearchCostScenarioType,
    ResearchDatasetPlanError,
    ResearchProtocolError,
    WalkForwardContextInsufficientError,
    WalkForwardExperiment,
    WalkForwardPlanBuilder,
)
from quantos.strategy.research import (
    RESEARCH_RUNTIME_VERSION,
    register_research_strategies,
)
from quantos.strategy.runtime import (
    StrategyHistoryRequirement,
    StrategyRuntimeCapabilities,
    StrategyRuntimeDefinition,
    StrategyRuntimeRegistry,
)
from tests.fixtures.research import ResearchGovernanceFixture
from tests.fixtures.research_validation import validation_governance
from tests.fixtures.research_walk_forward import (
    create_walk_forward_dataset,
)
from tests.integration.research.test_research_validation import (
    FACT_MODELS,
    FailureProbeParameters,
    build_system,
    counts,
    failure_factory,
    failure_governance,
    run_count,
)


def declaration(
    fixture: object,
) -> tuple[ResearchGovernanceFixture, WalkForwardExperiment]:
    from tests.fixtures.research_walk_forward import WalkForwardDatasetFixture

    assert isinstance(fixture, WalkForwardDatasetFixture)
    governance = validation_governance()
    return governance, WalkForwardExperiment(
        plan=fixture.plan,
        strategy_version_id=governance.trend_version.strategy_version_id,
        benchmark_version_id=governance.benchmark_version.strategy_version_id,
        backtest_settings=fixture.settings,
        hypothesis="One fixed rule may behave differently across time regimes.",
        created_by="human:test-researcher",
    )


def test_real_four_window_experiment_is_persisted_and_deterministic(
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def run() -> None:
        fixture = await create_walk_forward_dataset(tmp_path / "dataset")
        governance, experiment = declaration(fixture)
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=tmp_path / "artifacts",
        )
        await fixture.bar_store.write_bars(
            (
                Bar(
                    symbol="TEST_A",
                    exchange="TESTEX",
                    timestamp=fixture.plan.windows[0].evaluation_start
                    + timedelta(hours=12),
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
        before_runs = await run_count(test_database_settings)
        before_facts = await counts(test_database_settings, FACT_MODELS)

        first = await system.walk_forward_service.run(experiment)
        second = await system.walk_forward_service.run(experiment)

        assert await run_count(test_database_settings) == before_runs + 16
        first_ids = {
            run_id
            for item in first.window_results
            for run_id in (item.benchmark_run_id, item.strategy_run_id)
        }
        second_ids = {
            run_id
            for item in second.window_results
            for run_id in (item.benchmark_run_id, item.strategy_run_id)
        }
        assert len(first_ids) == len(second_ids) == 8
        assert first_ids.isdisjoint(second_ids)
        assert first.input_hash == second.input_hash
        assert first.result_hash == second.result_hash
        assert first.temporal_summary == second.temporal_summary
        assert tuple(item.ordinal for item in first.window_results) == (1, 2, 3, 4)
        assert first.temporal_summary.strategy_outperformed_return_windows >= 1
        assert first.temporal_summary.strategy_underperformed_return_windows >= 1
        for left, right, expected_bars in zip(
            first.window_results,
            second.window_results,
            (25, 25, 25, 30),
            strict=True,
        ):
            assert left.child_snapshot_id == right.child_snapshot_id
            assert left.child_snapshot_hash == right.child_snapshot_hash
            assert left.strategy_input_hash == right.strategy_input_hash
            assert left.benchmark_input_hash == right.benchmark_input_hash
            assert left.strategy_result_hash == right.strategy_result_hash
            assert left.benchmark_result_hash == right.benchmark_result_hash
            assert left.strategy_metrics_hash == right.strategy_metrics_hash
            assert left.benchmark_metrics_hash == right.benchmark_metrics_hash
            assert left.comparison == right.comparison
            assert left.strategy_metrics.start_equity == Decimal("1000")
            assert left.benchmark_metrics.start_equity == Decimal("1000")
            assert left.strategy_cost_summary.provenance == (
                left.benchmark_cost_summary.provenance
            )
            for run_id in (left.benchmark_run_id, left.strategy_run_id):
                persisted = await system.queries.get_run(run_id)
                assert persisted is not None
                assert persisted.processed_bars == expected_bars
                artifacts = await system.queries.get_artifacts(run_id)
                assert len(artifacts) == 2
                equity = next(
                    item
                    for item in artifacts
                    if item.artifact_type.value == "equity_curve"
                )
                assert equity.record_count == expected_bars
        assert len({item.strategy_parameter_hash for item in first.window_results}) == 1
        assert (
            len({item.benchmark_parameter_hash for item in first.window_results}) == 1
        )
        assert (
            len(
                {
                    item.strategy_cost_summary.provenance.execution_cost_hash
                    for item in first.window_results
                }
            )
            == 1
        )
        assert await counts(test_database_settings, FACT_MODELS) == before_facts
        expected = (
            (
                (
                    1,
                    "1022.848449500000000000",
                    "0.022848449500000000",
                    "0.1515505000000000000000000",
                ),
                (
                    1,
                    "1022.848449500000000000",
                    "0.022848449500000000",
                    "0.1515505000000000000000000",
                ),
                "0E-18",
            ),
            (
                (
                    1,
                    "991.810937000000000000",
                    "-0.008189063000000000",
                    "0.1890630000000000000000000",
                ),
                (
                    4,
                    "1000.257500500000000000",
                    "0.000257500500000000",
                    "0.7424995000000000000000000",
                ),
                "0.008446563500000000",
            ),
            (
                (
                    1,
                    "953.825942000000000000",
                    "-0.046174058000000000",
                    "0.1740580000000000000000000",
                ),
                (0, "1000.000000000000000000", "0E-18", "0"),
                "0.046174058000000000",
            ),
            (
                (
                    1,
                    "1055.891964000000000000",
                    "0.055891964000000000",
                    "0.1080360000000000000000000",
                ),
                (
                    1,
                    "1053.888963000000000000",
                    "0.053888963000000000",
                    "0.1110370000000000000000000",
                ),
                "-0.002003001000000000",
            ),
        )

        def economics(item: object, role: str) -> tuple[int, str, str, str]:
            from quantos.research import WalkForwardWindowResult

            assert isinstance(item, WalkForwardWindowResult)
            metrics = (
                item.benchmark_metrics if role == "benchmark" else item.strategy_metrics
            )
            costs = (
                item.benchmark_cost_summary
                if role == "benchmark"
                else item.strategy_cost_summary
            )
            return (
                metrics.trades_count,
                str(metrics.end_equity),
                str(metrics.total_return),
                str(costs.total_execution_cost),
            )

        for item, (benchmark, strategy, delta) in zip(
            first.window_results, expected, strict=True
        ):
            assert economics(item, "benchmark") == benchmark
            assert economics(item, "strategy") == strategy
            assert str(item.comparison.total_return.delta) == delta
        assert first.temporal_summary.window_count == 4
        assert first.temporal_summary.strategy_positive_return_windows == 3
        assert first.temporal_summary.benchmark_positive_return_windows == 2
        assert first.temporal_summary.strategy_outperformed_return_windows == 2
        assert first.temporal_summary.strategy_underperformed_return_windows == 1
        assert not hasattr(first.temporal_summary, "robustness_score")
        assert not hasattr(first.temporal_summary, "rank")

    asyncio.run(run())


def test_context_insufficient_fails_before_any_run(
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def run() -> None:
        fixture = await create_walk_forward_dataset(tmp_path / "dataset")
        governance, _ = declaration(fixture)
        plan = WalkForwardPlanBuilder.build(
            name=fixture.plan.name,
            created_by=fixture.plan.created_by,
            base_snapshot_id=fixture.plan.base_snapshot_id,
            base_snapshot_hash=fixture.plan.base_snapshot_hash,
            base_scope_start=fixture.plan.base_scope_start,
            base_scope_end=fixture.plan.base_scope_end,
            windows=fixture.plan.windows,
            cost_scenario=fixture.plan.cost_scenario,
            backtest_settings=fixture.plan.backtest_settings,
            context_bars_required=21,
        )
        experiment = WalkForwardExperiment(
            plan=plan,
            strategy_version_id=governance.trend_version.strategy_version_id,
            benchmark_version_id=governance.benchmark_version.strategy_version_id,
            backtest_settings=fixture.settings,
            hypothesis="Insufficient context must stop safely.",
            created_by="human:test-researcher",
        )
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=tmp_path / "artifacts",
        )
        before = await run_count(test_database_settings)
        with pytest.raises(WalkForwardContextInsufficientError, match="insufficient"):
            await system.walk_forward_service.run(experiment)
        assert await run_count(test_database_settings) == before

    asyncio.run(run())


def test_base_snapshot_tamper_fails_before_any_run(
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def run() -> None:
        fixture = await create_walk_forward_dataset(tmp_path / "dataset")
        governance, experiment = declaration(fixture)
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=tmp_path / "artifacts",
        )
        component = next(
            item
            for item in fixture.base_snapshot.components
            if item.component_type is DatasetComponentType.BAR_FILE
        )
        fixture.snapshot_store.component_path(component).write_bytes(b"tampered")
        before = await run_count(test_database_settings)
        with pytest.raises(ResearchDatasetPlanError, match="validation"):
            await system.walk_forward_service.run(experiment)
        assert await run_count(test_database_settings) == before

    asyncio.run(run())


def test_existing_child_snapshot_tamper_stops_its_window(
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def run() -> None:
        fixture = await create_walk_forward_dataset(tmp_path / "dataset")
        governance, experiment = declaration(fixture)
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=tmp_path / "artifacts",
        )
        slicer = DatasetSnapshotSlicer(fixture.snapshot_store)
        window = fixture.plan.windows[0]
        child = slicer.slice_scope(
            base=fixture.base_snapshot,
            child_key=f"walk-forward:{window.ordinal}:{window.window_hash}",
            name="Walk-forward window 1",
            created_by=experiment.created_by,
            context_start=window.context_start,
            evaluation_start=window.evaluation_start,
            evaluation_end=window.evaluation_end,
        )
        manifest = (
            fixture.snapshot_store.root
            / "snapshots"
            / str(child.snapshot_id)
            / "snapshot.json"
        )
        manifest.write_text("{}", encoding="utf-8")
        before = await run_count(test_database_settings)
        with pytest.raises(DatasetSnapshotError, match="invalid"):
            await system.walk_forward_service.run(experiment)
        assert await run_count(test_database_settings) == before

    asyncio.run(run())


@pytest.mark.parametrize(
    ("ordinal", "failing_role", "expected_persisted"),
    [(1, "benchmark", 1), (1, "strategy", 2), (3, "benchmark", 5), (3, "strategy", 6)],
)
def test_window_failure_stops_later_runs_and_keeps_prior_runs(
    ordinal: int,
    failing_role: str,
    expected_persisted: int,
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def run() -> None:
        root = tmp_path / f"failure-{ordinal}-{failing_role}-{uuid4().hex}"
        fixture = await create_walk_forward_dataset(root / "dataset")
        target = fixture.plan.windows[ordinal - 1]
        probe_code = f"m104_failure_{uuid4().hex}"
        governance = failure_governance(target.evaluation_start.isoformat(), probe_code)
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
        experiment = WalkForwardExperiment(
            plan=fixture.plan,
            strategy_version_id=(
                governance.trend_version.strategy_version_id
                if failing_role == "strategy"
                else governance.benchmark_version.strategy_version_id
            ),
            benchmark_version_id=(
                governance.benchmark_version.strategy_version_id
                if failing_role == "strategy"
                else governance.trend_version.strategy_version_id
            ),
            backtest_settings=fixture.settings,
            hypothesis="A controlled failure must halt later windows.",
            created_by="human:test-researcher",
        )
        before = await run_count(test_database_settings)
        with pytest.raises(ResearchProtocolError, match=f"window {ordinal}"):
            await system.walk_forward_service.run(experiment)
        assert await run_count(test_database_settings) == (before + expected_persisted)

    asyncio.run(run())


def test_forward_adjusted_child_history_and_costs_are_applied_once(
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def run() -> None:
        fixture = await create_walk_forward_dataset(
            tmp_path / "dataset", adjustment=AdjustmentType.FORWARD
        )
        governance, experiment = declaration(fixture)
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=tmp_path / "artifacts",
        )
        result = await system.walk_forward_service.run(experiment)
        first = result.window_results[0]
        child = fixture.snapshot_store.require_valid(first.child_snapshot_id)
        component_types = {item.component_type for item in child.components}
        assert DatasetComponentType.ADJUSTMENT_FACTOR_FILE in component_types
        assert child.scope.adjustment is AdjustmentType.FORWARD
        bars = await SnapshotDataProvider(
            child.snapshot_id, fixture.snapshot_store
        ).get_bars(
            HistoricalBarsRequest(
                symbols=("TEST_A",),
                exchange="TESTEX",
                start=first.context_start,
                end=first.evaluation_end,
                timeframe=Timeframe.ONE_DAY,
                adjustment=AdjustmentType.FORWARD,
            )
        )
        assert bars.bars[0].close == fixture.bars[0].close * Decimal("0.5")
        assert first.benchmark_cost_summary.total_slippage_cost == Decimal("0.02525")
        assert first.benchmark_cost_summary.total_commission == Decimal("0.05052525")
        assert first.benchmark_cost_summary.total_execution_cost == Decimal(
            "0.07577525"
        )
        assert first.benchmark_metrics.end_equity == Decimal("1011.42422475")

    asyncio.run(run())


def test_zero_cost_window_preserves_original_no_cost_economics(
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def run() -> None:
        zero = ResearchCostScenario.create(
            ResearchCostScenarioType.ZERO, ExecutionCostConfig.zero()
        )
        fixture = await create_walk_forward_dataset(
            tmp_path / "dataset", cost_scenario=zero
        )
        governance, experiment = declaration(fixture)
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=tmp_path / "artifacts",
        )
        result = await system.walk_forward_service.run(experiment)
        first = result.window_results[0]
        assert first.benchmark_cost_summary.total_execution_cost == 0
        assert first.strategy_cost_summary.total_execution_cost == 0
        assert first.benchmark_metrics.trades_count == 1
        assert first.strategy_metrics.trades_count == 1
        assert first.benchmark_metrics.end_equity == Decimal("1023")
        assert first.strategy_metrics.end_equity == Decimal("1023")
        assert first.benchmark_metrics.total_return == Decimal("0.023")
        assert first.strategy_metrics.total_return == Decimal("0.023")

    asyncio.run(run())


def test_result_model_rejects_missing_window_and_tampered_runtime(
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def run() -> None:
        fixture = await create_walk_forward_dataset(tmp_path / "dataset")
        governance, experiment = declaration(fixture)
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=tmp_path / "artifacts",
        )
        result = await system.walk_forward_service.run(experiment)
        incomplete = result.model_dump()
        incomplete["window_results"] = incomplete["window_results"][:-1]
        with pytest.raises(ValidationError):
            type(result).model_validate(incomplete)
        tampered = result.model_dump()
        tampered["window_results"][1]["strategy_parameter_hash"] = "9" * 64
        with pytest.raises(ValidationError, match="Runtime provenance changed"):
            type(result).model_validate(tampered)

    asyncio.run(run())
