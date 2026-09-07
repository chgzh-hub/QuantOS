"""Sequential fixed-runtime walk-forward temporal research orchestration."""

from uuid import UUID

from quantos.backtest.costs import compute_execution_cost_hash
from quantos.research.cost_stress_models import ExecutionCostFacts
from quantos.research.exceptions import ResearchExperimentError, ResearchProtocolError
from quantos.research.models import ResearchExperiment
from quantos.research.service import GovernedResearchPair, ResearchExperimentService
from quantos.research.snapshots import DatasetSnapshotSlicer, WarmupRangeResolver
from quantos.research.walk_forward_hashing import (
    compute_walk_forward_input_hash,
    compute_walk_forward_result_hash,
)
from quantos.research.walk_forward_models import (
    TemporalRobustnessSummary,
    WalkForwardExperiment,
    WalkForwardResult,
    WalkForwardWindow,
    WalkForwardWindowResult,
)


class WalkForwardExperimentService:
    """Run Window -> Benchmark -> Strategy with no tuning or state carryover."""

    def __init__(
        self,
        *,
        pairs: ResearchExperimentService,
        slicer: DatasetSnapshotSlicer,
        context: WarmupRangeResolver,
    ) -> None:
        self._pairs = pairs
        self._slicer = slicer
        self._context = context

    async def run(self, experiment: WalkForwardExperiment) -> WalkForwardResult:
        plan = experiment.plan
        base = self._slicer.require_base(
            base_snapshot_id=plan.base_snapshot_id,
            base_snapshot_hash=plan.base_snapshot_hash,
            scope_start=plan.base_scope_start,
            scope_end=plan.base_scope_end,
        )
        settings = experiment.backtest_settings
        if settings.timeframe is not base.scope.timeframe:
            raise ResearchProtocolError(
                "Research timeframe must match the Base Snapshot."
            )
        if settings.adjustment is not base.scope.adjustment:
            raise ResearchProtocolError(
                "Research adjustment must match the Base Snapshot."
            )

        completed: list[WalkForwardWindowResult] = []
        first_pair: GovernedResearchPair | None = None
        for window in plan.windows:
            await self._context.validate_explicit_context(
                base_snapshot_id=base.snapshot_id,
                context_start=window.context_start,
                evaluation_start=window.evaluation_start,
                evaluation_end=window.evaluation_end,
                context_bars_required=plan.context_bars_required,
            )
            child = self._slicer.slice_scope(
                base=base,
                child_key=f"walk-forward:{window.ordinal}:{window.window_hash}",
                name=f"Walk-forward window {window.ordinal}",
                created_by=experiment.created_by,
                context_start=window.context_start,
                evaluation_start=window.evaluation_start,
                evaluation_end=window.evaluation_end,
            )
            declaration = ResearchExperiment(
                name=f"Walk-forward window {window.ordinal}",
                created_by=experiment.created_by,
                strategy_version_id=experiment.strategy_version_id,
                benchmark_strategy_version_id=experiment.benchmark_version_id,
                dataset_snapshot_id=child.snapshot_id,
                backtest_config=settings.to_range(
                    start=window.evaluation_start,
                    end=window.evaluation_end,
                    execution_costs=(
                        plan.cost_scenario.execution_cost_config
                    ),
                ),
                hypothesis=experiment.hypothesis,
            )
            try:
                pair = await self._pairs.execute_pair(declaration)
            except ResearchExperimentError as error:
                raise ResearchProtocolError(
                    f"Walk-forward window {window.ordinal} failed safely."
                ) from error
            current = self._build_window_result(
                window=window,
                base_snapshot_id=base.snapshot_id,
                base_snapshot_hash=base.snapshot_hash,
                child_snapshot_id=child.snapshot_id,
                child_snapshot_hash=child.snapshot_hash,
                pair=pair,
            )
            self._validate_locks(
                prior=completed,
                current=current,
                expected_execution_cost_hash=(
                    compute_execution_cost_hash(
                        plan.cost_scenario.execution_cost_config
                    )
                ),
            )
            completed.append(current)
            if first_pair is None:
                first_pair = pair

        if first_pair is None:
            raise ResearchProtocolError("Walk-forward plan has no runnable windows.")
        results = tuple(completed)
        return WalkForwardResult(
            experiment_id=experiment.experiment_id,
            base_snapshot_id=base.snapshot_id,
            base_snapshot_hash=base.snapshot_hash,
            plan_hash=plan.plan_hash,
            declared_window_count=len(plan.windows),
            window_results=results,
            temporal_summary=TemporalRobustnessSummary.from_results(results),
            input_hash=compute_walk_forward_input_hash(
                plan_hash=plan.plan_hash,
                cost_scenario_hash=plan.cost_scenario.scenario_hash,
                strategy_run=first_pair.strategy_run_input,
                benchmark_run=first_pair.benchmark_run_input,
            ),
            result_hash=compute_walk_forward_result_hash(results),
        )

    @staticmethod
    def _build_window_result(
        *,
        window: WalkForwardWindow,
        base_snapshot_id: UUID,
        base_snapshot_hash: str,
        child_snapshot_id: UUID,
        child_snapshot_hash: str,
        pair: GovernedResearchPair,
    ) -> WalkForwardWindowResult:
        strategy_input = pair.strategy_run_input
        benchmark_input = pair.benchmark_run_input
        facts = pair.result
        expected = strategy_input.config.execution_costs
        if benchmark_input.config.execution_costs != expected:
            raise ResearchProtocolError(
                "Benchmark and Strategy did not receive the same cost assumptions."
            )
        return WalkForwardWindowResult(
            window_id=window.window_id,
            ordinal=window.ordinal,
            window_hash=window.window_hash,
            context_start=window.context_start,
            evaluation_start=window.evaluation_start,
            evaluation_end=window.evaluation_end,
            child_snapshot_id=child_snapshot_id,
            child_snapshot_hash=child_snapshot_hash,
            parent_snapshot_id=base_snapshot_id,
            parent_snapshot_hash=base_snapshot_hash,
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
            strategy_metrics=facts.strategy_metrics,
            benchmark_metrics=facts.benchmark_metrics,
            comparison=facts.comparison,
            strategy_cost_summary=ExecutionCostFacts.from_result(
                expected, pair.strategy_run_result
            ),
            benchmark_cost_summary=ExecutionCostFacts.from_result(
                expected, pair.benchmark_run_result
            ),
        )

    @staticmethod
    def _validate_locks(
        *,
        prior: list[WalkForwardWindowResult],
        current: WalkForwardWindowResult,
        expected_execution_cost_hash: str,
    ) -> None:
        if (
            current.strategy_cost_summary.provenance.execution_cost_hash
            != expected_execution_cost_hash
            or current.benchmark_cost_summary.provenance.execution_cost_hash
            != expected_execution_cost_hash
        ):
            raise ResearchProtocolError(
                "Execution cost assumptions changed inside a window."
            )
        if not prior:
            return
        first = prior[0]
        fixed = (
            current.strategy_version_id == first.strategy_version_id,
            current.strategy_runtime_id == first.strategy_runtime_id,
            current.strategy_runtime_version == first.strategy_runtime_version,
            current.strategy_parameter_hash == first.strategy_parameter_hash,
            current.benchmark_version_id == first.benchmark_version_id,
            current.benchmark_runtime_id == first.benchmark_runtime_id,
            current.benchmark_runtime_version == first.benchmark_runtime_version,
            current.benchmark_parameter_hash == first.benchmark_parameter_hash,
            current.strategy_cost_summary.provenance.execution_cost_hash
            == first.strategy_cost_summary.provenance.execution_cost_hash,
        )
        if not all(fixed):
            raise ResearchProtocolError(
                "Runtime or cost provenance changed between walk-forward windows."
            )
