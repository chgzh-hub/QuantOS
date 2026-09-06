"""Sequential DEV, Validation, and OOS research orchestration."""

from quantos.research.exceptions import (
    ResearchExperimentError,
    ResearchProtocolError,
)
from quantos.research.models import ResearchExperiment
from quantos.research.service import GovernedResearchPair, ResearchExperimentService
from quantos.research.snapshots import DatasetSnapshotSlicer, WarmupRangeResolver
from quantos.research.validation_hashing import (
    compute_validation_input_hash,
    compute_validation_result_hash,
)
from quantos.research.validation_models import (
    ResearchRobustnessSummary,
    ResearchSplitRun,
    ResearchValidationExperiment,
    ResearchValidationResult,
    SplitResearchResult,
)


class ResearchValidationExperimentService:
    """Run all chronological splits in order without tuning or state carryover."""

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
        self,
        experiment: ResearchValidationExperiment,
    ) -> ResearchValidationResult:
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

        completed: list[SplitResearchResult] = []
        governed_pairs: list[GovernedResearchPair] = []
        for split in plan.ordered_splits:
            split_config = await self._warmup.resolve(
                base_snapshot_id=plan.base_snapshot_id,
                split=split,
                warmup_bars=plan.warmup_bars,
            )
            child = self._slicer.slice(
                plan=plan,
                split=split,
                split_config=split_config,
            )
            declaration = ResearchExperiment(
                name=f"{plan.name} [{split.split_type.value}]",
                created_by=experiment.created_by,
                strategy_version_id=experiment.strategy_version_id,
                benchmark_strategy_version_id=experiment.benchmark_version_id,
                dataset_snapshot_id=child.snapshot_id,
                backtest_config=settings.to_config(split),
                hypothesis=experiment.hypothesis,
            )
            try:
                governed = await self._pairs.execute_pair(declaration)
            except ResearchExperimentError as error:
                raise ResearchProtocolError(
                    f"{split.split_type.value} research pair failed safely."
                ) from error
            governed_pairs.append(governed)
            current = self._build_split_result(child, governed)
            self._validate_fixed_runtime(completed, current)
            completed.append(current)

        development, validation, out_of_sample = completed
        first_pair = governed_pairs[0]
        input_hash = compute_validation_input_hash(
            plan_hash=plan.plan_hash,
            settings=settings,
            strategy_run=first_pair.strategy_run_input,
            benchmark_run=first_pair.benchmark_run_input,
        )
        result_hash = compute_validation_result_hash(completed)
        return ResearchValidationResult(
            experiment_id=experiment.experiment_id,
            base_snapshot_id=base.snapshot_id,
            base_snapshot_hash=base.snapshot_hash,
            plan_hash=plan.plan_hash,
            development=development,
            validation=validation,
            out_of_sample=out_of_sample,
            robustness_summary=self._robustness(
                development,
                validation,
                out_of_sample,
            ),
            input_hash=input_hash,
            result_hash=result_hash,
        )

    @staticmethod
    def _build_split_result(
        child: object,
        pair: GovernedResearchPair,
    ) -> SplitResearchResult:
        from quantos.research.validation_models import SplitSnapshotReference

        assert isinstance(child, SplitSnapshotReference)
        strategy_input = pair.strategy_run_input
        benchmark_input = pair.benchmark_run_input
        facts = pair.result
        run = ResearchSplitRun(
            split_type=child.split_type,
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
        )
        return SplitResearchResult(
            split_type=child.split_type,
            run=run,
            strategy_metrics=facts.strategy_metrics,
            benchmark_metrics=facts.benchmark_metrics,
            comparison=facts.comparison,
        )

    @staticmethod
    def _validate_fixed_runtime(
        completed: list[SplitResearchResult],
        current: SplitResearchResult,
    ) -> None:
        if not completed:
            return
        first = completed[0].run
        candidate = current.run
        if (
            candidate.strategy_version_id != first.strategy_version_id
            or candidate.strategy_runtime_id != first.strategy_runtime_id
            or candidate.strategy_runtime_version != first.strategy_runtime_version
            or candidate.strategy_parameter_hash != first.strategy_parameter_hash
            or candidate.benchmark_version_id != first.benchmark_version_id
            or candidate.benchmark_runtime_id != first.benchmark_runtime_id
            or candidate.benchmark_runtime_version != first.benchmark_runtime_version
            or candidate.benchmark_parameter_hash != first.benchmark_parameter_hash
        ):
            raise ResearchProtocolError(
                "Strategy or Benchmark runtime provenance changed between splits."
            )

    @staticmethod
    def _robustness(
        development: SplitResearchResult,
        validation: SplitResearchResult,
        out_of_sample: SplitResearchResult,
    ) -> ResearchRobustnessSummary:
        return ResearchRobustnessSummary(
            development_total_return_delta=(
                development.comparison.total_return.delta
            ),
            validation_total_return_delta=(
                validation.comparison.total_return.delta
            ),
            oos_total_return_delta=(
                out_of_sample.comparison.total_return.delta
            ),
            development_max_drawdown_delta=(
                development.comparison.max_drawdown.delta
            ),
            validation_max_drawdown_delta=(
                validation.comparison.max_drawdown.delta
            ),
            oos_max_drawdown_delta=(
                out_of_sample.comparison.max_drawdown.delta
            ),
            development_sharpe_delta=development.comparison.sharpe_ratio.delta,
            validation_sharpe_delta=validation.comparison.sharpe_ratio.delta,
            oos_sharpe_delta=out_of_sample.comparison.sharpe_ratio.delta,
        )
