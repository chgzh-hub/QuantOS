"""Sequential fixed-matrix transaction-cost stress orchestration."""

from quantos.research.cost_stress_hashing import (
    compute_cost_stress_input_hash,
    compute_cost_stress_result_hash,
)
from quantos.research.cost_stress_models import (
    CostScenarioResult,
    CostStressSplitResult,
    ExecutionCostFacts,
    ResearchCostRobustnessSummary,
    ResearchCostRun,
    ResearchCostScenario,
    ResearchCostStressExperiment,
    ResearchCostStressResult,
    compute_cost_degradation,
)
from quantos.research.exceptions import ResearchExperimentError, ResearchProtocolError
from quantos.research.models import ResearchExperiment
from quantos.research.service import GovernedResearchPair, ResearchExperimentService
from quantos.research.snapshots import DatasetSnapshotSlicer, WarmupRangeResolver
from quantos.research.validation_models import SplitSnapshotReference


class ResearchCostStressExperimentService:
    """Run Split -> Scenario -> Benchmark -> Strategy, stopping on first failure."""

    def __init__(
        self,
        *,
        pairs: ResearchExperimentService,
        slicer: DatasetSnapshotSlicer,
        warmup: WarmupRangeResolver,
    ) -> None:
        self._pairs = pairs
        self._slicer = slicer
        self._warmup = warmup

    async def run(
        self, experiment: ResearchCostStressExperiment
    ) -> ResearchCostStressResult:
        plan = experiment.dataset_plan
        base = self._slicer.require_plan_base(plan)
        settings = experiment.backtest_settings
        if settings.timeframe is not base.scope.timeframe:
            raise ResearchProtocolError(
                "Research timeframe must match the Base Snapshot."
            )
        if settings.adjustment is not base.scope.adjustment:
            raise ResearchProtocolError(
                "Research adjustment must match the Base Snapshot."
            )

        split_results: list[CostStressSplitResult] = []
        pairs: list[GovernedResearchPair] = []
        for split in plan.ordered_splits:
            split_config = await self._warmup.resolve(
                base_snapshot_id=plan.base_snapshot_id,
                split=split,
                warmup_bars=plan.warmup_bars,
            )
            child = self._slicer.slice(
                plan=plan, split=split, split_config=split_config
            )
            scenario_results: list[CostScenarioResult] = []
            for scenario in experiment.scenarios.ordered:
                declaration = ResearchExperiment(
                    name=(
                        f"{plan.name} [{split.split_type.value}/"
                        f"{scenario.scenario_type.value}]"
                    ),
                    created_by=experiment.created_by,
                    strategy_version_id=experiment.strategy_version_id,
                    benchmark_strategy_version_id=experiment.benchmark_version_id,
                    dataset_snapshot_id=child.snapshot_id,
                    backtest_config=settings.to_config(
                        split, execution_costs=scenario.execution_cost_config
                    ),
                    hypothesis=experiment.hypothesis,
                )
                try:
                    pair = await self._pairs.execute_pair(declaration)
                except ResearchExperimentError as error:
                    raise ResearchProtocolError(
                        f"{split.split_type.value}/{scenario.scenario_type.value} "
                        "research pair failed safely."
                    ) from error
                pairs.append(pair)
                current = self._build_scenario_result(child, scenario, pair)
                self._validate_fixed_runtime(scenario_results, split_results, current)
                scenario_results.append(current)
            zero, base_result, adverse = scenario_results
            split_results.append(
                CostStressSplitResult(
                    split_type=split.split_type,
                    zero=zero,
                    base=base_result,
                    adverse=adverse,
                )
            )

        development, validation, out_of_sample = split_results
        first = pairs[0]
        return ResearchCostStressResult(
            experiment_id=experiment.experiment_id,
            base_snapshot_id=base.snapshot_id,
            base_snapshot_hash=base.snapshot_hash,
            plan_hash=plan.plan_hash,
            development=development,
            validation=validation,
            out_of_sample=out_of_sample,
            robustness_summary=ResearchCostRobustnessSummary(
                development=compute_cost_degradation(development),
                validation=compute_cost_degradation(validation),
                out_of_sample=compute_cost_degradation(out_of_sample),
            ),
            input_hash=compute_cost_stress_input_hash(
                plan_hash=plan.plan_hash,
                settings=settings,
                scenarios=experiment.scenarios,
                strategy_run=first.strategy_run_input,
                benchmark_run=first.benchmark_run_input,
            ),
            result_hash=compute_cost_stress_result_hash(split_results),
        )

    @staticmethod
    def _build_scenario_result(
        child: SplitSnapshotReference,
        scenario: ResearchCostScenario,
        pair: GovernedResearchPair,
    ) -> CostScenarioResult:
        facts = pair.result
        strategy_input = pair.strategy_run_input
        benchmark_input = pair.benchmark_run_input
        expected = scenario.execution_cost_config
        if strategy_input.config.execution_costs != expected or (
            benchmark_input.config.execution_costs != expected
        ):
            raise ResearchProtocolError(
                "Benchmark and Strategy did not receive the declared cost scenario."
            )
        run = ResearchCostRun(
            split_type=child.split_type,
            scenario_type=scenario.scenario_type,
            scenario_hash=scenario.scenario_hash,
            snapshot_id=child.snapshot_id,
            snapshot_hash=child.snapshot_hash,
            parent_snapshot_id=child.parent_snapshot_id,
            parent_snapshot_hash=child.parent_snapshot_hash,
            warmup_start=child.config.warmup_start,
            evaluation_start=child.config.evaluation_start,
            evaluation_end=child.config.evaluation_end,
            strategy_run_id=facts.strategy_run_id,
            benchmark_run_id=facts.benchmark_run_id,
            strategy_version_id=strategy_input.strategy_version_id,
            benchmark_version_id=benchmark_input.strategy_version_id,
            strategy_runtime_id=strategy_input.runtime_id,
            benchmark_runtime_id=benchmark_input.runtime_id,
            strategy_runtime_version=strategy_input.runtime_version,
            benchmark_runtime_version=benchmark_input.runtime_version,
            strategy_parameter_hash=strategy_input.runtime_parameter_hash,
            benchmark_parameter_hash=benchmark_input.runtime_parameter_hash,
            strategy_input_hash=facts.strategy_input_hash,
            benchmark_input_hash=facts.benchmark_input_hash,
            strategy_result_hash=facts.strategy_result_hash,
            benchmark_result_hash=facts.benchmark_result_hash,
            strategy_metrics_hash=facts.strategy_metrics_hash,
            benchmark_metrics_hash=facts.benchmark_metrics_hash,
            strategy_costs=ExecutionCostFacts.from_result(
                expected, pair.strategy_run_result
            ),
            benchmark_costs=ExecutionCostFacts.from_result(
                expected, pair.benchmark_run_result
            ),
        )
        return CostScenarioResult(
            scenario_type=scenario.scenario_type,
            scenario_hash=scenario.scenario_hash,
            run=run,
            strategy_metrics=facts.strategy_metrics,
            benchmark_metrics=facts.benchmark_metrics,
            comparison=facts.comparison,
        )

    @staticmethod
    def _validate_fixed_runtime(
        current_split: list[CostScenarioResult],
        prior_splits: list[CostStressSplitResult],
        current: CostScenarioResult,
    ) -> None:
        prior = [item for split in prior_splits for item in split.ordered]
        prior.extend(current_split)
        if not prior:
            return
        first = prior[0].run
        candidate = current.run
        fixed = (
            candidate.strategy_version_id == first.strategy_version_id,
            candidate.strategy_runtime_id == first.strategy_runtime_id,
            candidate.strategy_runtime_version == first.strategy_runtime_version,
            candidate.strategy_parameter_hash == first.strategy_parameter_hash,
            candidate.benchmark_version_id == first.benchmark_version_id,
            candidate.benchmark_runtime_id == first.benchmark_runtime_id,
            candidate.benchmark_runtime_version == first.benchmark_runtime_version,
            candidate.benchmark_parameter_hash == first.benchmark_parameter_hash,
        )
        if not all(fixed):
            raise ResearchProtocolError(
                "Strategy or Benchmark runtime provenance changed during cost stress."
            )
