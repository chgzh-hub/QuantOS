"""Sequential benchmark-once three-point parameter sensitivity orchestration."""

from decimal import Decimal

from quantos.backtest.costs import compute_execution_cost_hash
from quantos.research.cost_stress_models import ExecutionCostFacts
from quantos.research.exceptions import ResearchExperimentError, ResearchProtocolError
from quantos.research.models import ResearchExperiment
from quantos.research.sensitivity_hashing import (
    compute_sensitivity_input_hash,
    compute_sensitivity_result_hash,
)
from quantos.research.sensitivity_models import (
    BaselineCenteredDelta,
    ParameterResponseFacts,
    ParameterSensitivityExperiment,
    ParameterSensitivityResult,
    ParameterSensitivitySummary,
    ParameterWindowFacts,
    PerturbationResult,
    SensitivityBenchmarkResult,
    SensitivityWindowResult,
)
from quantos.research.sensitivity_validation import ParameterSensitivityPreflight
from quantos.research.service import (
    GovernedResearchPair,
    GovernedResearchRun,
    ResearchExperimentService,
)
from quantos.research.snapshots import DatasetSnapshotSlicer, WarmupRangeResolver


def _optional_delta(left: Decimal | None, right: Decimal | None) -> Decimal | None:
    return None if left is None or right is None else left - right


def _baseline_delta(
    neighbor: PerturbationResult,
    baseline: PerturbationResult,
) -> BaselineCenteredDelta:
    return BaselineCenteredDelta(
        total_return=neighbor.metrics.total_return - baseline.metrics.total_return,
        max_drawdown=neighbor.metrics.max_drawdown - baseline.metrics.max_drawdown,
        sharpe_ratio=_optional_delta(
            neighbor.metrics.sharpe_ratio, baseline.metrics.sharpe_ratio
        ),
        turnover=_optional_delta(neighbor.metrics.turnover, baseline.metrics.turnover),
        execution_cost=(
            neighbor.execution_cost_summary.total_execution_cost
            - baseline.execution_cost_summary.total_execution_cost
        ),
    )


def _response(
    windows: tuple[SensitivityWindowResult, ...], index: int
) -> ParameterResponseFacts:
    variants = tuple(item.ordered_variants[index] for item in windows)
    facts = tuple(
        ParameterWindowFacts(
            window_ordinal=window.window.ordinal,
            total_return=variant.metrics.total_return,
            max_drawdown=variant.metrics.max_drawdown,
            sharpe_ratio=variant.metrics.sharpe_ratio,
            turnover=variant.metrics.turnover,
            execution_cost=variant.execution_cost_summary.total_execution_cost,
            return_delta_to_benchmark=(
                variant.comparison_to_benchmark.total_return.delta or Decimal("0")
            ),
        )
        for window, variant in zip(windows, variants, strict=True)
    )
    return ParameterResponseFacts(
        role=variants[0].role,
        parameter_value=variants[0].parameter_value,
        windows=facts,
        total_windows=len(facts),
        positive_return_windows=sum(item.total_return > 0 for item in facts),
        strategy_outperformed_benchmark_windows=sum(
            item.return_delta_to_benchmark > 0 for item in facts
        ),
        strategy_underperformed_benchmark_windows=sum(
            item.return_delta_to_benchmark < 0 for item in facts
        ),
    )


def build_sensitivity_summary(
    windows: tuple[SensitivityWindowResult, ...],
) -> ParameterSensitivitySummary:
    """Build ordered raw response facts and maximum absolute baseline deltas."""
    deltas = tuple(
        delta
        for item in windows
        for delta in (item.lower_vs_baseline, item.upper_vs_baseline)
    )
    return ParameterSensitivitySummary(
        lower=_response(windows, 0),
        baseline=_response(windows, 1),
        upper=_response(windows, 2),
        max_abs_return_delta_from_baseline=max(
            abs(item.total_return) for item in deltas
        ),
        max_abs_drawdown_delta_from_baseline=max(
            abs(item.max_drawdown) for item in deltas
        ),
    )


class ParameterSensitivityExperimentService:
    """Run Window -> Benchmark -> LOWER -> BASELINE -> UPPER without selection."""

    def __init__(
        self,
        *,
        pairs: ResearchExperimentService,
        slicer: DatasetSnapshotSlicer,
        context: WarmupRangeResolver,
        preflight: ParameterSensitivityPreflight,
    ) -> None:
        self._pairs = pairs
        self._slicer = slicer
        self._context = context
        self._preflight = preflight

    async def run(
        self, experiment: ParameterSensitivityExperiment
    ) -> ParameterSensitivityResult:
        checked = await self._preflight.validate(experiment)
        plan = experiment.plan
        walk = experiment.walk_forward_plan
        base = self._slicer.require_base(
            base_snapshot_id=walk.base_snapshot_id,
            base_snapshot_hash=walk.base_snapshot_hash,
            scope_start=walk.base_scope_start,
            scope_end=walk.base_scope_end,
        )
        settings = experiment.common_backtest_settings
        if settings.timeframe is not base.scope.timeframe or (
            settings.adjustment is not base.scope.adjustment
        ):
            raise ResearchProtocolError(
                "Sensitivity settings differ from the Base Snapshot."
            )
        children = []
        for window in walk.windows:
            await self._context.validate_explicit_context(
                base_snapshot_id=base.snapshot_id,
                context_start=window.context_start,
                evaluation_start=window.evaluation_start,
                evaluation_end=window.evaluation_end,
                context_bars_required=walk.context_bars_required,
            )
            children.append(
                self._slicer.slice_scope(
                    base=base,
                    child_key=f"walk-forward:{window.ordinal}:{window.window_hash}",
                    name=f"Walk-forward window {window.ordinal}",
                    created_by=experiment.created_by,
                    context_start=window.context_start,
                    evaluation_start=window.evaluation_start,
                    evaluation_end=window.evaluation_end,
                )
            )

        completed: list[SensitivityWindowResult] = []
        first_pairs: list[GovernedResearchPair] = []
        first_benchmark: GovernedResearchRun | None = None
        for window, child in zip(walk.windows, children, strict=True):
            config = settings.to_range(
                start=window.evaluation_start,
                end=window.evaluation_end,
                execution_costs=experiment.cost_scenario.execution_cost_config,
            )
            benchmark_declaration = ResearchExperiment(
                name=f"Sensitivity window {window.ordinal} benchmark",
                created_by=experiment.created_by,
                strategy_version_id=experiment.strategy_version_ids[1],
                benchmark_strategy_version_id=experiment.benchmark_version_id,
                dataset_snapshot_id=child.snapshot_id,
                backtest_config=config,
                hypothesis=experiment.hypothesis,
            )
            try:
                benchmark = await self._pairs.execute_benchmark(benchmark_declaration)
            except ResearchExperimentError as error:
                raise ResearchProtocolError(
                    f"Sensitivity window {window.ordinal} benchmark failed safely."
                ) from error
            self._validate_benchmark(
                benchmark,
                checked.benchmark_provenance.runtime_id,
                checked.benchmark_provenance.runtime_version,
                checked.benchmark_provenance.runtime_parameter_hash,
            )
            variants = []
            window_pairs = []
            for perturbation, expected_provenance in zip(
                plan.perturbations, checked.provenance.variants, strict=True
            ):
                declaration = ResearchExperiment(
                    name=(
                        f"Sensitivity window {window.ordinal} {perturbation.role.value}"
                    ),
                    created_by=experiment.created_by,
                    strategy_version_id=expected_provenance.strategy_version_id,
                    benchmark_strategy_version_id=experiment.benchmark_version_id,
                    dataset_snapshot_id=child.snapshot_id,
                    backtest_config=config,
                    hypothesis=experiment.hypothesis,
                )
                try:
                    pair = await self._pairs.execute_strategy_against_benchmark(
                        declaration, benchmark
                    )
                except ResearchExperimentError as error:
                    raise ResearchProtocolError(
                        f"Sensitivity window {window.ordinal} "
                        f"{perturbation.role.value} failed safely."
                    ) from error
                variant = self._variant(
                    perturbation.role,
                    perturbation.value,
                    pair,
                )
                self._validate_variant(
                    variant,
                    expected_provenance.strategy_version_id,
                    expected_provenance.runtime_id,
                    expected_provenance.runtime_version,
                    expected_provenance.runtime_parameter_hash,
                    compute_execution_cost_hash(
                        experiment.cost_scenario.execution_cost_config
                    ),
                )
                variants.append(variant)
                window_pairs.append(pair)
            lower, baseline, upper = variants
            completed.append(
                SensitivityWindowResult(
                    window=window,
                    child_snapshot_id=child.snapshot_id,
                    child_snapshot_hash=child.snapshot_hash,
                    parent_snapshot_id=base.snapshot_id,
                    parent_snapshot_hash=base.snapshot_hash,
                    benchmark=self._benchmark(benchmark),
                    lower=lower,
                    baseline=baseline,
                    upper=upper,
                    lower_vs_baseline=_baseline_delta(lower, baseline),
                    upper_vs_baseline=_baseline_delta(upper, baseline),
                )
            )
            if first_benchmark is None:
                first_benchmark = benchmark
                first_pairs = window_pairs

        if first_benchmark is None or len(first_pairs) != 3:
            raise ResearchProtocolError("Sensitivity plan has no complete windows.")
        windows = tuple(completed)
        return ParameterSensitivityResult(
            experiment_id=experiment.experiment_id,
            plan_hash=plan.plan_hash,
            walk_forward_plan_hash=walk.plan_hash,
            base_snapshot_id=base.snapshot_id,
            base_snapshot_hash=base.snapshot_hash,
            declared_window_count=len(walk.windows),
            provenance=checked.provenance,
            window_results=windows,
            sensitivity_summary=build_sensitivity_summary(windows),
            input_hash=compute_sensitivity_input_hash(
                plan_hash=plan.plan_hash,
                walk_forward_plan_hash=walk.plan_hash,
                base_snapshot_hash=base.snapshot_hash,
                cost_scenario_hash=experiment.cost_scenario.scenario_hash,
                provenance=checked.provenance,
                benchmark_run=first_benchmark.governed.run_input,
                strategy_runs=tuple(item.strategy_run_input for item in first_pairs),
            ),
            result_hash=compute_sensitivity_result_hash(windows),
        )

    @staticmethod
    def _benchmark(run: GovernedResearchRun) -> SensitivityBenchmarkResult:
        result = run.governed.execution.result
        if result.result_hash is None:
            raise ResearchProtocolError("Completed Benchmark has no result hash.")
        return SensitivityBenchmarkResult(
            run_id=run.receipt.run_id,
            input_hash=run.receipt.input_hash,
            result_hash=result.result_hash,
            metrics_hash=run.metrics.metrics_hash,
            metrics=run.metrics,
            execution_cost_summary=ExecutionCostFacts.from_result(
                run.governed.run_input.config.execution_costs,
                result,
            ),
        )

    @staticmethod
    def _variant(
        role: object,
        value: int,
        pair: GovernedResearchPair,
    ) -> PerturbationResult:
        from quantos.research.sensitivity_models import PerturbationRole

        assert isinstance(role, PerturbationRole)
        facts = pair.result
        strategy = pair.strategy_run_input
        return PerturbationResult(
            role=role,
            parameter_value=value,
            strategy_version_id=strategy.strategy_version_id,
            strategy_run_id=facts.strategy_run_id,
            benchmark_run_id=facts.benchmark_run_id,
            input_hash=facts.strategy_input_hash,
            result_hash=facts.strategy_result_hash,
            metrics_hash=facts.strategy_metrics_hash,
            runtime_id=strategy.runtime_id,
            runtime_version=strategy.runtime_version,
            runtime_parameter_hash=strategy.runtime_parameter_hash,
            metrics=facts.strategy_metrics,
            comparison_to_benchmark=facts.comparison,
            execution_cost_summary=ExecutionCostFacts.from_result(
                strategy.config.execution_costs,
                pair.strategy_run_result,
            ),
        )

    @staticmethod
    def _validate_benchmark(
        run: GovernedResearchRun,
        runtime_id: str,
        runtime_version: str,
        parameter_hash: str,
    ) -> None:
        actual = run.governed.run_input
        if (
            actual.runtime_id != runtime_id
            or actual.runtime_version != runtime_version
            or actual.runtime_parameter_hash != parameter_hash
        ):
            raise ResearchProtocolError("Benchmark Runtime provenance changed.")

    @staticmethod
    def _validate_variant(
        result: PerturbationResult,
        strategy_version_id: object,
        runtime_id: str,
        runtime_version: str,
        parameter_hash: str,
        cost_hash: str,
    ) -> None:
        if (
            result.strategy_version_id != strategy_version_id
            or result.runtime_id != runtime_id
            or result.runtime_version != runtime_version
            or result.runtime_parameter_hash != parameter_hash
            or result.execution_cost_summary.provenance.execution_cost_hash != cost_hash
        ):
            raise ResearchProtocolError(
                "Sensitivity Runtime or cost provenance changed during execution."
            )
