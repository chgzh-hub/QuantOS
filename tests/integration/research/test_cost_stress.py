"""Real 18-run transaction-cost robustness stress integration tests."""

import asyncio
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from quantos.backtest import (
    CommissionModelType,
    CommissionSpec,
    ExecutionCostConfig,
    SlippageModelType,
    SlippageSpec,
)
from quantos.config import Settings
from quantos.core.enums import StrategyStatus
from quantos.research import (
    CostScenarioResult,
    ResearchCostScenario,
    ResearchCostScenarioSet,
    ResearchCostScenarioType,
    ResearchCostStressExperiment,
    ResearchCostStressResult,
    ResearchProtocolError,
    ResearchSplitType,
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
from tests.fixtures.research_validation import (
    ValidationDatasetFixture,
    create_validation_dataset,
    validation_governance,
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


def explicit_cost(rate: str, bps: str) -> ExecutionCostConfig:
    return ExecutionCostConfig(
        commission=CommissionSpec(
            model_type=CommissionModelType.PROPORTIONAL,
            rate=Decimal(rate),
        ),
        slippage=SlippageSpec(
            model_type=SlippageModelType.BPS,
            bps=Decimal(bps),
        ),
    )


def scenarios() -> ResearchCostScenarioSet:
    return ResearchCostScenarioSet(
        zero=ResearchCostScenario.create(
            ResearchCostScenarioType.ZERO, ExecutionCostConfig.zero()
        ),
        base=ResearchCostScenario.create(
            ResearchCostScenarioType.BASE, explicit_cost("0.001", "5")
        ),
        adverse=ResearchCostScenario.create(
            ResearchCostScenarioType.ADVERSE, explicit_cost("0.002", "20")
        ),
    )


def declaration(
    fixture: ValidationDatasetFixture,
    governance: ResearchGovernanceFixture,
) -> ResearchCostStressExperiment:
    return ResearchCostStressExperiment(
        dataset_plan=fixture.plan,
        strategy_version_id=governance.trend_version.strategy_version_id,
        benchmark_version_id=governance.benchmark_version.strategy_version_id,
        backtest_settings=fixture.settings,
        scenarios=scenarios(),
        hypothesis="Fixed strategy under three predeclared synthetic cost assumptions.",
        created_by="human:test-researcher",
    )


def all_scenarios(
    result: ResearchCostStressResult,
) -> tuple[CostScenarioResult, ...]:
    return tuple(item for split in result.ordered_splits for item in split.ordered)


def test_real_cost_stress_is_18_runs_fair_persisted_and_deterministic(
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def run() -> None:
        fixture = await create_validation_dataset(tmp_path / "dataset")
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

        first = await system.cost_service.run(experiment)
        second = await system.cost_service.run(experiment)
        first_items = all_scenarios(first)
        second_items = all_scenarios(second)

        assert await run_count(test_database_settings) == before_runs + 36
        assert len(first_items) == len(second_items) == 9
        first_ids = {
            run_id
            for item in first_items
            for run_id in (item.run.benchmark_run_id, item.run.strategy_run_id)
        }
        second_ids = {
            run_id
            for item in second_items
            for run_id in (item.run.benchmark_run_id, item.run.strategy_run_id)
        }
        assert len(first_ids) == len(second_ids) == 18
        assert first_ids.isdisjoint(second_ids)
        assert first.input_hash == second.input_hash
        assert first.result_hash == second.result_hash
        assert tuple(item.split_type for item in first.ordered_splits) == (
            ResearchSplitType.DEVELOPMENT,
            ResearchSplitType.VALIDATION,
            ResearchSplitType.OUT_OF_SAMPLE,
        )

        for index, (left, right) in enumerate(
            zip(first_items, second_items, strict=True)
        ):
            assert left.scenario_type is scenarios().ordered[index % 3].scenario_type
            assert left.scenario_hash == right.scenario_hash
            assert left.run.strategy_input_hash == right.run.strategy_input_hash
            assert left.run.benchmark_input_hash == right.run.benchmark_input_hash
            assert left.run.strategy_result_hash == right.run.strategy_result_hash
            assert left.run.benchmark_result_hash == right.run.benchmark_result_hash
            assert left.run.strategy_metrics_hash == right.run.strategy_metrics_hash
            assert left.run.benchmark_metrics_hash == right.run.benchmark_metrics_hash
            assert left.run.strategy_costs == right.run.strategy_costs
            assert left.run.benchmark_costs == right.run.benchmark_costs
            assert left.comparison == right.comparison
            assert (
                left.run.strategy_costs.provenance
                == left.run.benchmark_costs.provenance
            )
            for run_id in (left.run.benchmark_run_id, left.run.strategy_run_id):
                persisted = await system.queries.get_run(run_id)
                assert persisted is not None
                assert (
                    persisted.execution_cost_hash
                    == left.run.strategy_costs.provenance.execution_cost_hash
                )
                provenance = left.run.strategy_costs.provenance
                assert persisted.commission_model is provenance.commission_model
                assert persisted.commission_rate == provenance.commission_rate
                assert persisted.slippage_model is provenance.slippage_model
                assert persisted.slippage_bps == provenance.slippage_bps
                assert len(await system.queries.get_artifacts(run_id)) == 2

        assert len({item.run.strategy_version_id for item in first_items}) == 1
        assert len({item.run.strategy_runtime_id for item in first_items}) == 1
        assert len({item.run.strategy_parameter_hash for item in first_items}) == 1
        assert len({item.run.benchmark_version_id for item in first_items}) == 1
        assert len({item.run.benchmark_runtime_id for item in first_items}) == 1
        assert len({item.run.benchmark_parameter_hash for item in first_items}) == 1

        expected_zero = (
            ("1028.000000000000000000", "1028.000000000000000000"),
            ("1009.000000000000000000", "1104.000000000000000000"),
            ("1009.000000000000000000", "1126.000000000000000000"),
        )
        for split, (benchmark_equity, strategy_equity) in zip(
            first.ordered_splits, expected_zero, strict=True
        ):
            assert str(split.zero.benchmark_metrics.end_equity) == benchmark_equity
            assert str(split.zero.strategy_metrics.end_equity) == strategy_equity
            assert split.zero.run.benchmark_costs.total_execution_cost == 0
            assert split.zero.run.strategy_costs.total_execution_cost == 0

        assert all(
            item.base.run.strategy_costs.total_execution_cost
            > item.base.run.benchmark_costs.total_execution_cost
            for item in first.ordered_splits[1:]
        )
        assert all(
            item.adverse.run.strategy_costs.total_execution_cost
            > item.base.run.strategy_costs.total_execution_cost
            for item in first.ordered_splits
        )
        assert not hasattr(first, "robust")
        assert not hasattr(first, "best_scenario")
        assert not hasattr(experiment, "search_space")

        benchmark_version = await system.version_repository.get_by_id(
            governance.benchmark_version.strategy_version_id
        )
        strategy_version = await system.version_repository.get_by_id(
            governance.trend_version.strategy_version_id
        )
        assert benchmark_version is not None and strategy_version is not None
        assert benchmark_version.status is StrategyStatus.TESTING
        assert strategy_version.status is StrategyStatus.TESTING
        assert benchmark_version.approved_at is None
        assert strategy_version.approved_at is None
        assert await counts(test_database_settings, FACT_MODELS) == before_facts

        validation = first.validation
        assert validation.base.strategy_metrics.end_equity == Decimal("1101.096052")
        assert validation.base.strategy_metrics.total_return == Decimal("0.101096052")
        assert validation.base.run.strategy_costs.total_commission == Decimal(
            "1.935948"
        )
        assert validation.base.run.strategy_costs.total_slippage_cost == Decimal(
            "0.968"
        )
        assert validation.adverse.strategy_metrics.end_equity == Decimal("1096.256416")
        assert validation.adverse.strategy_metrics.total_return == Decimal(
            "0.096256416"
        )
        assert validation.adverse.run.strategy_costs.total_commission == Decimal(
            "3.871584"
        )
        assert validation.adverse.run.strategy_costs.total_slippage_cost == Decimal(
            "3.872"
        )
        tampered = first.model_dump()
        tampered["robustness_summary"]["validation"]["strategy_base_return_delta"] = (
            Decimal("999")
        )
        with pytest.raises(ValidationError, match="summary is inconsistent"):
            ResearchCostStressResult.model_validate(tampered)

    asyncio.run(run())


@pytest.mark.parametrize(
    ("failing_role", "expected_persisted"),
    (("benchmark", 7), ("strategy", 8)),
)
def test_benchmark_or_strategy_failure_stops_remaining_scenarios(
    test_database_settings: Settings,
    tmp_path: Path,
    failing_role: str,
    expected_persisted: int,
) -> None:
    async def run() -> None:
        fixture = await create_validation_dataset(tmp_path / "dataset")
        governance = failure_governance(
            fixture.plan.validation.start.isoformat(),
            f"m103_failure_{failing_role}",
        )
        registry = register_research_strategies(StrategyRuntimeRegistry())
        registry.register(
            StrategyRuntimeDefinition(
                strategy_code=f"m103_failure_{failing_role}",
                runtime_id=f"m103_failure_{failing_role}",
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
            artifacts=tmp_path / "artifacts",
            registry=registry,
        )
        experiment = ResearchCostStressExperiment(
            dataset_plan=fixture.plan,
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
            scenarios=scenarios(),
            hypothesis="A controlled failure must halt the remaining fixed matrix.",
            created_by="human:test-researcher",
        )
        before = await run_count(test_database_settings)
        with pytest.raises(ResearchProtocolError, match="validation/zero"):
            await system.cost_service.run(experiment)
        assert await run_count(test_database_settings) == before + expected_persisted

    asyncio.run(run())
