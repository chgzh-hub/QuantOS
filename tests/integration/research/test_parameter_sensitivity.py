"""Real benchmark-once parameter sensitivity research tests."""

import asyncio
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from quantos.backtest import BacktestContext, BacktestStrategy
from quantos.config import Settings
from quantos.core.enums import AdjustmentType, StrategyStatus, Timeframe
from quantos.core.models import Bar
from quantos.data.contracts import HistoricalBarsRequest
from quantos.data.snapshot import DatasetComponentType, SnapshotDataProvider
from quantos.research import (
    ParameterSensitivityPlan,
    ParameterSensitivityPreflightError,
    ResearchProtocolError,
)
from quantos.strategy.research import (
    BUY_AND_HOLD_CODE,
    RESEARCH_RUNTIME_VERSION,
    SIMPLE_TREND_FILTER_CODE,
    BuyAndHoldParameters,
    SimpleTrendFilterParameters,
    SimpleTrendFilterResearch,
)
from quantos.strategy.research.benchmark import buy_and_hold_factory
from quantos.strategy.runtime import (
    StrategyHistoryRequirement,
    StrategyParameters,
    StrategyRuntimeCapabilities,
    StrategyRuntimeDefinition,
    StrategyRuntimeRegistry,
)
from tests.fixtures.research_sensitivity import create_sensitivity_fixture
from tests.integration.research.test_research_validation import (
    FACT_MODELS,
    build_system,
    counts,
    run_count,
)


def test_real_sensitivity_is_16_runs_persisted_and_deterministic(
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def run() -> None:
        fixture = await create_sensitivity_fixture(tmp_path / "dataset")
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture.dataset,
            governance=fixture.governance,
            artifacts=tmp_path / "artifacts",
        )
        await fixture.dataset.bar_store.write_bars(
            (
                Bar(
                    symbol="TEST_A",
                    exchange="TESTEX",
                    timestamp=(
                        fixture.plan.walk_forward_plan.windows[0].evaluation_start
                        + timedelta(hours=12)
                    ),
                    open=Decimal("999"),
                    high=Decimal("999"),
                    low=Decimal("999"),
                    close=Decimal("999"),
                    volume=Decimal("1000"),
                    timeframe=Timeframe.ONE_DAY,
                ),
            ),
            source="synthetic-current-sensitivity-drift",
        )
        before_runs = await run_count(test_database_settings)
        before_facts = await counts(test_database_settings, FACT_MODELS)

        first = await system.sensitivity_service.run(fixture.experiment)
        second = await system.sensitivity_service.run(fixture.experiment)

        assert await run_count(test_database_settings) == before_runs + 32
        first_ids = {
            run_id
            for window in first.window_results
            for run_id in (
                window.benchmark.run_id,
                *(item.strategy_run_id for item in window.ordered_variants),
            )
        }
        second_ids = {
            run_id
            for window in second.window_results
            for run_id in (
                window.benchmark.run_id,
                *(item.strategy_run_id for item in window.ordered_variants),
            )
        }
        assert len(first_ids) == len(second_ids) == 16
        assert first_ids.isdisjoint(second_ids)
        assert first.input_hash == second.input_hash
        assert first.result_hash == second.result_hash
        assert first.sensitivity_summary == second.sensitivity_summary
        assert first.provenance == second.provenance
        assert len(first.window_results) == 4
        for left, right, expected_bars in zip(
            first.window_results,
            second.window_results,
            (25, 25, 25, 30),
            strict=True,
        ):
            assert left.child_snapshot_id == right.child_snapshot_id
            assert left.child_snapshot_hash == right.child_snapshot_hash
            assert left.benchmark.input_hash == right.benchmark.input_hash
            assert left.benchmark.result_hash == right.benchmark.result_hash
            assert left.benchmark.metrics_hash == right.benchmark.metrics_hash
            assert left.benchmark.metrics.start_equity == Decimal("1000")
            benchmark_ids = {item.benchmark_run_id for item in left.ordered_variants}
            assert benchmark_ids == {left.benchmark.run_id}
            assert len({item.strategy_run_id for item in left.ordered_variants}) == 3
            for variant, repeated in zip(
                left.ordered_variants, right.ordered_variants, strict=True
            ):
                assert variant.input_hash == repeated.input_hash
                assert variant.result_hash == repeated.result_hash
                assert variant.metrics_hash == repeated.metrics_hash
                assert variant.comparison_to_benchmark == (
                    repeated.comparison_to_benchmark
                )
                assert variant.execution_cost_summary == (
                    repeated.execution_cost_summary
                )
                assert variant.metrics.start_equity == Decimal("1000")
            for run_id in (
                left.benchmark.run_id,
                *(item.strategy_run_id for item in left.ordered_variants),
            ):
                persisted = await system.queries.get_run(run_id)
                assert persisted is not None
                assert persisted.processed_bars == expected_bars
                assert len(await system.queries.get_artifacts(run_id)) == 2
        assert tuple(item.parameter_value for item in first.provenance.variants) == (
            4,
            5,
            6,
        )
        assert (
            len({item.runtime_parameter_hash for item in first.provenance.variants})
            == 3
        )
        assert len({item.runtime_id for item in first.provenance.variants}) == 1
        assert len({item.runtime_version for item in first.provenance.variants}) == 1
        assert len({item.code_hash for item in first.provenance.variants}) == 1
        assert len({item.git_commit for item in first.provenance.variants}) == 1
        assert await counts(test_database_settings, FACT_MODELS) == before_facts
        for version in fixture.governance.variant_versions:
            stored = await system.version_repository.get_by_id(
                version.strategy_version_id
            )
            assert stored is not None
            assert stored.status is StrategyStatus.TESTING
            assert stored.approved_at is None
        assert not hasattr(first.sensitivity_summary, "score")
        assert not hasattr(first.sensitivity_summary, "rank")
        assert not hasattr(first.sensitivity_summary, "recommendation")
        window_two = first.window_results[1]
        assert (
            window_two.benchmark.metrics.trades_count,
            window_two.benchmark.metrics.end_equity,
            window_two.benchmark.metrics.total_return,
            window_two.benchmark.execution_cost_summary.total_execution_cost,
        ) == (
            1,
            Decimal("991.810937000000000000"),
            Decimal("-0.008189063000000000"),
            Decimal("0.1890630000000000000000000"),
        )
        expected_window_two = (
            (
                4,
                Decimal("1002.254501500000000000"),
                Decimal("0.002254501500000000"),
                Decimal("0.7454985000000000000000000"),
                Decimal("0.010443564500000000"),
                Decimal("0.001997001000000000"),
            ),
            (
                4,
                Decimal("1000.257500500000000000"),
                Decimal("0.000257500500000000"),
                Decimal("0.7424995000000000000000000"),
                Decimal("0.008446563500000000"),
                Decimal("0"),
            ),
            (
                4,
                Decimal("1000.257500500000000000"),
                Decimal("0.000257500500000000"),
                Decimal("0.7424995000000000000000000"),
                Decimal("0.008446563500000000"),
                Decimal("0"),
            ),
        )
        for index, (variant, expected) in enumerate(
            zip(window_two.ordered_variants, expected_window_two, strict=True)
        ):
            delta = (
                window_two.lower_vs_baseline.total_return
                if index == 0
                else Decimal("0")
                if index == 1
                else window_two.upper_vs_baseline.total_return
            )
            assert (
                variant.metrics.trades_count,
                variant.metrics.end_equity,
                variant.metrics.total_return,
                variant.execution_cost_summary.total_execution_cost,
                variant.comparison_to_benchmark.total_return.delta,
                delta,
            ) == expected

        window_four = first.window_results[3]
        expected_window_four = (
            (
                1,
                Decimal("1053.888963000000000000"),
                Decimal("0.053888963000000000"),
                Decimal("0.1110370000000000000000000"),
                Decimal("-0.002003001000000000"),
                Decimal("0"),
            ),
            (
                1,
                Decimal("1053.888963000000000000"),
                Decimal("0.053888963000000000"),
                Decimal("0.1110370000000000000000000"),
                Decimal("-0.002003001000000000"),
                Decimal("0"),
            ),
            (
                1,
                Decimal("1051.885962000000000000"),
                Decimal("0.051885962000000000"),
                Decimal("0.1140380000000000000000000"),
                Decimal("-0.004006002000000000"),
                Decimal("-0.002003001000000000"),
            ),
        )
        for index, (variant, expected) in enumerate(
            zip(window_four.ordered_variants, expected_window_four, strict=True)
        ):
            delta = (
                window_four.lower_vs_baseline.total_return
                if index == 0
                else Decimal("0")
                if index == 1
                else window_four.upper_vs_baseline.total_return
            )
            assert (
                variant.metrics.trades_count,
                variant.metrics.end_equity,
                variant.metrics.total_return,
                variant.execution_cost_summary.total_execution_cost,
                variant.comparison_to_benchmark.total_return.delta,
                delta,
            ) == expected
        assert first.sensitivity_summary.max_abs_return_delta_from_baseline == Decimal(
            "0.002003001000000000"
        )
        assert (
            first.sensitivity_summary.max_abs_drawdown_delta_from_baseline
            == Decimal("0.000204815775581668")
        )
        assert (
            first.sensitivity_summary.lower.strategy_outperformed_benchmark_windows == 2
        )
        assert (
            first.sensitivity_summary.lower.strategy_underperformed_benchmark_windows
            == 1
        )

    asyncio.run(run())


@pytest.mark.parametrize("failure_kind", ("strategy", "parameter_hash", "runtime"))
def test_all_governance_and_runtime_failures_stop_before_first_run(
    failure_kind: str,
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def run() -> None:
        fixture = await create_sensitivity_fixture(tmp_path / failure_kind / "dataset")
        plan = fixture.plan
        registry = None
        if failure_kind == "strategy":
            plan = ParameterSensitivityPlan.create(
                name=plan.name,
                created_by=plan.created_by,
                perturbations=plan.perturbations,
                strategy_references=plan.strategy_references,
                benchmark_version_id=plan.benchmark_version_id,
                base_strategy_id=uuid4(),
                base_strategy_version_id=plan.base_strategy_version_id,
                walk_forward_plan=plan.walk_forward_plan,
                cost_scenario=plan.cost_scenario,
            )
        elif failure_kind == "parameter_hash":
            references = (
                plan.strategy_references[0].model_copy(
                    update={"runtime_parameter_hash": "9" * 64}
                ),
                plan.strategy_references[1],
                plan.strategy_references[2],
            )
            plan = ParameterSensitivityPlan.create(
                name=plan.name,
                created_by=plan.created_by,
                perturbations=plan.perturbations,
                strategy_references=references,
                benchmark_version_id=plan.benchmark_version_id,
                base_strategy_id=plan.base_strategy_id,
                base_strategy_version_id=plan.base_strategy_version_id,
                walk_forward_plan=plan.walk_forward_plan,
                cost_scenario=plan.cost_scenario,
            )
        else:
            registry = StrategyRuntimeRegistry()
            registry.register(
                StrategyRuntimeDefinition(
                    strategy_code=BUY_AND_HOLD_CODE,
                    runtime_id=BUY_AND_HOLD_CODE,
                    runtime_version=RESEARCH_RUNTIME_VERSION,
                    parameter_schema_version=1,
                    parameter_model=BuyAndHoldParameters,
                    factory=buy_and_hold_factory,
                    capabilities=StrategyRuntimeCapabilities(
                        emits_signals=True, emits_order_intents=True
                    ),
                    history_requirement=StrategyHistoryRequirement(
                        minimum_history_bars=0
                    ),
                )
            )
            registry.freeze()
        experiment = fixture.experiment.model_copy(update={"plan": plan})
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture.dataset,
            governance=fixture.governance,
            artifacts=tmp_path / failure_kind / "artifacts",
            registry=registry,
        )
        before = await run_count(test_database_settings)
        with pytest.raises(ParameterSensitivityPreflightError):
            await system.sensitivity_service.run(experiment)
        assert await run_count(test_database_settings) == before

    asyncio.run(run())


def test_forward_adjustment_is_applied_once_to_every_variant(
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def run() -> None:
        fixture = await create_sensitivity_fixture(
            tmp_path / "dataset", adjustment=AdjustmentType.FORWARD
        )
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture.dataset,
            governance=fixture.governance,
            artifacts=tmp_path / "artifacts",
        )
        before = await run_count(test_database_settings)
        result = await system.sensitivity_service.run(fixture.experiment)
        assert await run_count(test_database_settings) == before + 16
        first = result.window_results[0]
        child = fixture.dataset.snapshot_store.require_valid(first.child_snapshot_id)
        assert child.scope.adjustment is AdjustmentType.FORWARD
        assert DatasetComponentType.ADJUSTMENT_FACTOR_FILE in {
            item.component_type for item in child.components
        }
        bars = await SnapshotDataProvider(
            child.snapshot_id, fixture.dataset.snapshot_store
        ).get_bars(
            HistoricalBarsRequest(
                symbols=("TEST_A",),
                exchange="TESTEX",
                start=first.window.context_start,
                end=first.window.evaluation_end,
                timeframe=Timeframe.ONE_DAY,
                adjustment=AdjustmentType.FORWARD,
            )
        )
        assert bars.bars[0].close == fixture.dataset.bars[0].close * Decimal("0.5")
        assert first.benchmark.execution_cost_summary.total_execution_cost == Decimal(
            "0.07577525"
        )
        assert first.benchmark.metrics.end_equity == Decimal("1011.42422475")
        for variant in first.ordered_variants:
            assert variant.execution_cost_summary.total_execution_cost == Decimal(
                "0.07577525"
            )
            assert variant.metrics.end_equity == Decimal("1011.42422475")

    asyncio.run(run())


@pytest.mark.parametrize(
    ("window_ordinal", "period", "expected_persisted"),
    ((1, 4, 2), (3, 6, 12)),
)
def test_variant_failure_stops_remaining_fixed_order_and_keeps_prior_runs(
    window_ordinal: int,
    period: int,
    expected_persisted: int,
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def run() -> None:
        root = tmp_path / f"failure-{window_ordinal}-{period}-{uuid4().hex}"
        fixture = await create_sensitivity_fixture(root / "dataset")
        target_start = fixture.plan.walk_forward_plan.windows[
            window_ordinal - 1
        ].evaluation_start

        class ControlledFailureTrend(SimpleTrendFilterResearch):
            async def on_start(self, context: BacktestContext) -> None:
                if (
                    self.parameters.sma_period == period
                    and context.config.start == target_start
                ):
                    raise RuntimeError("controlled sensitivity failure")

        def failing_factory(parameters: StrategyParameters) -> BacktestStrategy:
            if not isinstance(parameters, SimpleTrendFilterParameters):
                raise TypeError("Trend parameters required")
            return ControlledFailureTrend(parameters)

        registry = StrategyRuntimeRegistry()
        registry.register(
            StrategyRuntimeDefinition(
                strategy_code=BUY_AND_HOLD_CODE,
                runtime_id=BUY_AND_HOLD_CODE,
                runtime_version=RESEARCH_RUNTIME_VERSION,
                parameter_schema_version=1,
                parameter_model=BuyAndHoldParameters,
                factory=buy_and_hold_factory,
                capabilities=StrategyRuntimeCapabilities(
                    emits_signals=True, emits_order_intents=True
                ),
                history_requirement=StrategyHistoryRequirement(minimum_history_bars=0),
            )
        )
        registry.register(
            StrategyRuntimeDefinition(
                strategy_code=SIMPLE_TREND_FILTER_CODE,
                runtime_id=SIMPLE_TREND_FILTER_CODE,
                runtime_version=RESEARCH_RUNTIME_VERSION,
                parameter_schema_version=1,
                parameter_model=SimpleTrendFilterParameters,
                factory=failing_factory,
                capabilities=StrategyRuntimeCapabilities(
                    supports_history=True,
                    supports_indicators=True,
                    emits_signals=True,
                    emits_order_intents=True,
                ),
                history_requirement=StrategyHistoryRequirement(minimum_history_bars=0),
            )
        )
        registry.freeze()
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture.dataset,
            governance=fixture.governance,
            artifacts=root / "artifacts",
            registry=registry,
        )
        before = await run_count(test_database_settings)
        role = "lower" if period == 4 else "upper"
        with pytest.raises(
            ResearchProtocolError,
            match=f"window {window_ordinal} {role}",
        ):
            await system.sensitivity_service.run(fixture.experiment)
        assert await run_count(test_database_settings) == before + expected_persisted

    asyncio.run(run())
