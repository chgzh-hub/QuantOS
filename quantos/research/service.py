"""Governed orchestration of one benchmark and one research backtest."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from quantos.backtest import (
    BacktestMetrics,
    BacktestQueryService,
    BacktestResultService,
    BacktestRunInput,
    BacktestRunResult,
    BacktestService,
    GovernedBacktestExecution,
    PersistedBacktestResult,
)
from quantos.core.enums import BacktestRunStatus
from quantos.core.exceptions import QuantOSError
from quantos.data.snapshot import DatasetSnapshotStore
from quantos.data.snapshot.exceptions import DatasetSnapshotError
from quantos.research.comparison import (
    compare_research_metrics,
    compute_experiment_input_hash,
    compute_experiment_result_hash,
)
from quantos.research.exceptions import (
    ResearchExperimentExecutionError,
    ResearchExperimentValidationError,
)
from quantos.research.holdout_artifacts import HoldoutProtocolArtifactStore
from quantos.research.holdout_guard import HoldoutResearchGuard
from quantos.research.models import (
    ResearchExperiment,
    ResearchExperimentResult,
    ResearchExperimentStatus,
)


@dataclass(frozen=True, slots=True)
class GovernedResearchRun:
    """One completed persisted governed run reusable as an immutable benchmark."""

    governed: GovernedBacktestExecution
    receipt: PersistedBacktestResult
    metrics: BacktestMetrics


@dataclass(frozen=True, slots=True)
class GovernedResearchPair:
    """Pair result plus exact governed runtime inputs for protocol validation."""

    result: ResearchExperimentResult
    strategy_run_input: BacktestRunInput
    benchmark_run_input: BacktestRunInput
    strategy_run_result: BacktestRunResult
    benchmark_run_result: BacktestRunResult


class ResearchExperimentService:
    """Compare two isolated governed runs; never execute trading logic itself."""

    def __init__(
        self,
        *,
        backtests: BacktestService,
        results: BacktestResultService,
        queries: BacktestQueryService,
        snapshot_store: DatasetSnapshotStore,
        holdout_guard: HoldoutResearchGuard | None = None,
    ) -> None:
        self._backtests = backtests
        self._results = results
        self._queries = queries
        self._snapshot_store = snapshot_store
        if holdout_guard is None:
            holdout_artifacts = HoldoutProtocolArtifactStore(
                snapshot_store.root / "research" / "m1-12"
            )
            if holdout_artifacts.lock_path.is_file():
                holdout_guard = HoldoutResearchGuard(holdout_artifacts)
        self._holdout_guard = holdout_guard

    async def preflight_run_input(
        self,
        *,
        strategy_version_id: UUID,
        dataset_snapshot_id: UUID,
        config: object,
    ) -> BacktestRunInput:
        """Resolve current governance and Snapshot facts without executing a run."""
        from quantos.backtest import BacktestConfig

        if not isinstance(config, BacktestConfig):
            raise ResearchExperimentValidationError("Backtest config type is invalid.")
        self._guard_range(config.start, config.end)
        return await self._backtests.build_run_input(
            strategy_version_id=strategy_version_id,
            dataset_snapshot_id=dataset_snapshot_id,
            config=config,
        )

    async def run(
        self,
        experiment: ResearchExperiment,
    ) -> ResearchExperimentResult:
        """Run one fair pair while preserving the M1-01 public contract."""
        return (await self.execute_pair(experiment)).result

    async def execute_pair(
        self,
        experiment: ResearchExperiment,
    ) -> GovernedResearchPair:
        """Run and persist Benchmark then Strategy, exposing immutable inputs."""
        benchmark = await self.execute_benchmark(experiment)
        return await self.execute_strategy_against_benchmark(experiment, benchmark)

    async def execute_benchmark(
        self,
        experiment: ResearchExperiment,
    ) -> GovernedResearchRun:
        """Run one governed benchmark after validating the declaration Snapshot."""
        self._validate_experiment(experiment)
        return await self._run_and_persist(
            label="Benchmark",
            strategy_version_id=experiment.benchmark_strategy_version_id,
            experiment=experiment,
        )

    async def execute_strategy_against_benchmark(
        self,
        experiment: ResearchExperiment,
        benchmark: GovernedResearchRun,
    ) -> GovernedResearchPair:
        """Run one strategy and compare it with a compatible immutable benchmark."""
        snapshot = self._validate_experiment(experiment)
        benchmark_input = benchmark.governed.run_input
        if (
            benchmark_input.strategy_version_id
            != experiment.benchmark_strategy_version_id
            or benchmark_input.dataset_snapshot_id != experiment.dataset_snapshot_id
            or benchmark_input.config != experiment.backtest_config
        ):
            raise ResearchExperimentValidationError(
                "The reusable Benchmark is incompatible with this experiment."
            )
        strategy = await self._run_and_persist(
            label="Research strategy",
            strategy_version_id=experiment.strategy_version_id,
            experiment=experiment,
        )
        return self._build_pair(experiment, snapshot, benchmark, strategy)

    def _validate_experiment(self, experiment: ResearchExperiment) -> object:
        if experiment.status is not ResearchExperimentStatus.PLANNED:
            raise ResearchExperimentValidationError(
                "Only a planned research experiment can start."
            )
        self._guard_range(
            experiment.backtest_config.start,
            experiment.backtest_config.end,
        )
        try:
            snapshot = self._snapshot_store.require_valid(
                experiment.dataset_snapshot_id
            )
        except DatasetSnapshotError as error:
            raise ResearchExperimentValidationError(
                "The experiment Dataset Snapshot failed validation."
            ) from error

        return snapshot

    def _guard_range(self, start: object, end: object) -> None:
        from datetime import datetime

        if self._holdout_guard is None:
            return
        if not isinstance(start, datetime) or not isinstance(end, datetime):
            raise ResearchExperimentValidationError(
                "Research evaluation boundaries are invalid."
            )
        self._holdout_guard.require_ordinary_research_allowed(start=start, end=end)

    def _build_pair(
        self,
        experiment: ResearchExperiment,
        snapshot: object,
        benchmark: GovernedResearchRun,
        strategy: GovernedResearchRun,
    ) -> GovernedResearchPair:
        from quantos.data.snapshot import DatasetSnapshot

        assert isinstance(snapshot, DatasetSnapshot)
        self._validate_fair_inputs(benchmark, strategy, experiment)
        comparison = compare_research_metrics(strategy.metrics, benchmark.metrics)
        strategy_result_hash = strategy.governed.execution.result.result_hash
        benchmark_result_hash = benchmark.governed.execution.result.result_hash
        if strategy_result_hash is None or benchmark_result_hash is None:
            raise ResearchExperimentExecutionError(
                "A completed research run has no result identity."
            )
        experiment_input_hash = compute_experiment_input_hash(
            strategy_input_hash=strategy.governed.run_input.input_hash,
            benchmark_input_hash=benchmark.governed.run_input.input_hash,
            dataset_snapshot_id=snapshot.snapshot_id,
            dataset_snapshot_hash=snapshot.snapshot_hash,
            config=experiment.backtest_config,
        )
        experiment_result_hash = compute_experiment_result_hash(
            strategy_result_hash=strategy_result_hash,
            benchmark_result_hash=benchmark_result_hash,
            strategy_metrics_hash=strategy.metrics.metrics_hash,
            benchmark_metrics_hash=benchmark.metrics.metrics_hash,
            comparison=comparison,
        )
        result = ResearchExperimentResult(
            experiment_id=experiment.experiment_id,
            strategy_run_id=strategy.receipt.run_id,
            benchmark_run_id=benchmark.receipt.run_id,
            strategy_input_hash=strategy.receipt.input_hash,
            benchmark_input_hash=benchmark.receipt.input_hash,
            strategy_result_hash=strategy_result_hash,
            benchmark_result_hash=benchmark_result_hash,
            strategy_metrics_hash=strategy.metrics.metrics_hash,
            benchmark_metrics_hash=benchmark.metrics.metrics_hash,
            dataset_snapshot_id=snapshot.snapshot_id,
            dataset_snapshot_hash=snapshot.snapshot_hash,
            strategy_metrics=strategy.metrics,
            benchmark_metrics=benchmark.metrics,
            comparison=comparison,
            experiment_input_hash=experiment_input_hash,
            experiment_result_hash=experiment_result_hash,
            conclusion=None,
        )
        return GovernedResearchPair(
            result=result,
            strategy_run_input=strategy.governed.run_input,
            benchmark_run_input=benchmark.governed.run_input,
            strategy_run_result=strategy.governed.execution.result,
            benchmark_run_result=benchmark.governed.execution.result,
        )

    async def _run_and_persist(
        self,
        *,
        label: str,
        strategy_version_id: UUID,
        experiment: ResearchExperiment,
    ) -> GovernedResearchRun:
        try:
            governed = await self._backtests.execute_strategy_version(
                strategy_version_id=strategy_version_id,
                dataset_snapshot_id=experiment.dataset_snapshot_id,
                config=experiment.backtest_config,
            )
        except QuantOSError as error:
            raise ResearchExperimentExecutionError(
                f"{label} could not start through the governed runtime."
            ) from error
        receipt = await self._results.persist(
            execution=governed.execution,
            run_input=governed.run_input,
            strategy_version=governed.strategy_version,
        )
        if governed.execution.result.status is not BacktestRunStatus.SUCCEEDED:
            raise ResearchExperimentExecutionError(f"{label} backtest failed safely.")
        metrics = await self._queries.get_metrics(receipt.run_id)
        if metrics is None:
            raise ResearchExperimentExecutionError(
                f"{label} metrics were not persisted."
            )
        return GovernedResearchRun(governed, receipt, metrics)

    @staticmethod
    def _validate_fair_inputs(
        benchmark: GovernedResearchRun,
        strategy: GovernedResearchRun,
        experiment: ResearchExperiment,
    ) -> None:
        benchmark_input = benchmark.governed.run_input
        strategy_input = strategy.governed.run_input
        if (
            benchmark_input.dataset_snapshot_id != strategy_input.dataset_snapshot_id
            or benchmark_input.dataset_snapshot_hash
            != strategy_input.dataset_snapshot_hash
            or benchmark_input.dataset_snapshot_id != experiment.dataset_snapshot_id
        ):
            raise ResearchExperimentValidationError(
                "Research and benchmark must use the same Dataset Snapshot."
            )
        if (
            benchmark_input.config != strategy_input.config
            or benchmark_input.config != experiment.backtest_config
        ):
            raise ResearchExperimentValidationError(
                "Research and benchmark must use the same BacktestConfig."
            )
