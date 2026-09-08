"""Fail-closed Benchmark-first orchestration for chronological OOS research."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from quantos.backtest import BacktestConfig, BacktestRunInput
from quantos.backtest.corporate_actions import CorporateActionLedger
from quantos.core.enums import CorporateActionAccountingMode
from quantos.data.snapshot import DatasetSnapshotStore
from quantos.data.snapshot.exceptions import DatasetSnapshotError
from quantos.research.exceptions import ResearchExperimentError, ResearchProtocolError
from quantos.research.models import ResearchExperiment
from quantos.research.oos_models import (
    GovernedRuntimeLock,
    OOSExecutionSeal,
    OOSRunFacts,
    OOSSplitResult,
    RealMarketOOSPlan,
    RealMarketOOSResult,
    compare_run_facts,
    compute_oos_seal_hash,
    compute_real_market_oos_result_hash,
)
from quantos.research.service import (
    GovernedResearchPair,
    GovernedResearchRun,
)
from quantos.research.snapshots import DatasetSnapshotSlicer, WarmupRangeResolver
from quantos.research.validation_models import (
    ResearchSplitType,
    ResearchTimeSplit,
    SplitSnapshotReference,
)


class ResearchPairExecutor(Protocol):
    async def execute_benchmark(
        self, experiment: ResearchExperiment
    ) -> GovernedResearchRun: ...

    async def execute_strategy_against_benchmark(
        self, experiment: ResearchExperiment, benchmark: GovernedResearchRun
    ) -> GovernedResearchPair: ...

    async def preflight_run_input(
        self,
        *,
        strategy_version_id: UUID,
        dataset_snapshot_id: UUID,
        config: object,
    ) -> BacktestRunInput: ...


class RealMarketOOSExperimentService:
    """Execute DEV, Validation, then sealed OOS with no input mutation."""

    def __init__(
        self,
        *,
        pairs: ResearchPairExecutor,
        slicer: DatasetSnapshotSlicer,
        warmup: WarmupRangeResolver,
        snapshot_store: DatasetSnapshotStore,
    ) -> None:
        self._pairs = pairs
        self._slicer = slicer
        self._warmup = warmup
        self._snapshot_store = snapshot_store

    async def run(
        self,
        plan: RealMarketOOSPlan,
        *,
        hypothesis: str,
        created_by: str,
    ) -> RealMarketOOSResult:
        """Run exactly six persisted runs; return no partial completed result."""
        base = self._slicer.require_plan_base(plan.dataset_plan)
        self._validate_base_and_plan(plan, base.snapshot_hash)
        development_split, validation_split, oos_split = (
            plan.dataset_plan.ordered_splits
        )
        children = (
            await self._create_child(plan, development_split),
            await self._create_child(plan, validation_split),
            await self._create_child(plan, oos_split),
        )
        development = await self._execute_split(
            plan, children[0], hypothesis=hypothesis, created_by=created_by
        )
        validation = await self._execute_split(
            plan, children[1], hypothesis=hypothesis, created_by=created_by
        )
        seal = await self._seal_oos(plan, children, (development, validation))
        out_of_sample = await self._execute_split(
            plan, children[2], hypothesis=hypothesis, created_by=created_by
        )
        completed = (development, validation, out_of_sample)
        result_hash = compute_real_market_oos_result_hash(
            plan_hash=plan.plan_hash,
            splits=completed,
            seal_hash=seal.seal_hash,
        )
        return RealMarketOOSResult(
            plan_hash=plan.plan_hash,
            development=development,
            validation=validation,
            out_of_sample=out_of_sample,
            oos_seal=seal,
            result_hash=result_hash,
        )

    async def _create_child(
        self, plan: RealMarketOOSPlan, split: ResearchTimeSplit
    ) -> SplitSnapshotReference:
        config = await self._warmup.resolve(
            base_snapshot_id=plan.dataset_plan.base_snapshot_id,
            split=split,
            warmup_bars=plan.dataset_plan.warmup_bars,
        )
        try:
            return self._slicer.slice(
                plan=plan.dataset_plan,
                split=split,
                split_config=config,
            )
        except DatasetSnapshotError as error:
            raise ResearchProtocolError(
                "Child Snapshot creation or validation failed."
            ) from error

    async def _execute_split(
        self,
        plan: RealMarketOOSPlan,
        child: SplitSnapshotReference,
        *,
        hypothesis: str,
        created_by: str,
    ) -> OOSSplitResult:
        split = next(
            item
            for item in plan.dataset_plan.ordered_splits
            if item.split_type is child.split_type
        )
        declaration = ResearchExperiment(
            name=f"{plan.name} [{split.split_type.value}]",
            created_by=created_by,
            strategy_version_id=plan.strategy.strategy_version_id,
            benchmark_strategy_version_id=plan.benchmark.strategy_version_id,
            dataset_snapshot_id=child.snapshot_id,
            backtest_config=self._config(plan, split),
            hypothesis=hypothesis,
        )
        try:
            benchmark = await self._pairs.execute_benchmark(declaration)
        except ResearchExperimentError as error:
            raise ResearchProtocolError(
                f"{split.split_type.value} Benchmark failed safely."
            ) from error
        self._validate_governed_run(plan, child, benchmark, benchmark=True)
        try:
            pair = await self._pairs.execute_strategy_against_benchmark(
                declaration, benchmark
            )
        except ResearchExperimentError as error:
            raise ResearchProtocolError(
                f"{split.split_type.value} Strategy failed safely."
            ) from error
        self._validate_input(plan.strategy, pair.strategy_run_input)
        self._validate_input(plan.benchmark, pair.benchmark_run_input)
        self._validate_result_accounting(plan, pair.strategy_run_result)
        self._validate_result_accounting(plan, pair.benchmark_run_result)
        benchmark_facts = OOSRunFacts.from_run(
            result=pair.benchmark_run_result,
            metrics=pair.result.benchmark_metrics,
            input_hash=pair.result.benchmark_input_hash,
        )
        strategy_facts = OOSRunFacts.from_run(
            result=pair.strategy_run_result,
            metrics=pair.result.strategy_metrics,
            input_hash=pair.result.strategy_input_hash,
        )
        return OOSSplitResult(
            split_type=split.split_type,
            snapshot_id=child.snapshot_id,
            snapshot_hash=child.snapshot_hash,
            parent_snapshot_id=child.parent_snapshot_id,
            parent_snapshot_hash=child.parent_snapshot_hash,
            warmup_start=child.config.warmup_start,
            evaluation_start=child.config.evaluation_start,
            evaluation_end=child.config.evaluation_end,
            benchmark=benchmark_facts,
            strategy=strategy_facts,
            comparison=compare_run_facts(
                performance=pair.result.comparison,
                strategy=strategy_facts,
                benchmark=benchmark_facts,
            ),
        )

    @staticmethod
    def _config(plan: RealMarketOOSPlan, split: ResearchTimeSplit) -> BacktestConfig:
        settings = plan.settings
        return BacktestConfig(
            start=split.start,
            end=split.end,
            timeframe=settings.timeframe,
            adjustment=settings.adjustment,
            initial_cash=settings.initial_cash,
            base_currency=settings.base_currency,
            execution_mode=settings.execution_mode,
            corporate_action_accounting=(
                CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
            ),
            seed=settings.seed,
            execution_costs=plan.execution_costs,
        )

    def _validate_base_and_plan(
        self, plan: RealMarketOOSPlan, base_snapshot_hash: str
    ) -> None:
        if base_snapshot_hash != plan.dataset_plan.base_snapshot_hash:
            raise ResearchProtocolError(
                "Base Snapshot hash changed after plan creation."
            )
        ledger = CorporateActionLedger.from_snapshot(
            snapshot=self._snapshot_store.require_valid(
                plan.dataset_plan.base_snapshot_id
            ),
            store=self._snapshot_store,
            mode=CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS,
        )
        if ledger.provenance.component_hash != plan.corporate_action_component_hash:
            raise ResearchProtocolError(
                "Corporate Action component changed after plan creation."
            )

    def _validate_governed_run(
        self,
        plan: RealMarketOOSPlan,
        child: SplitSnapshotReference,
        run: GovernedResearchRun,
        *,
        benchmark: bool,
    ) -> None:
        expected = plan.benchmark if benchmark else plan.strategy
        self._validate_input(expected, run.governed.run_input)
        if run.governed.run_input.dataset_snapshot_id != child.snapshot_id:
            raise ResearchProtocolError("A run used an undeclared child Snapshot.")
        self._validate_result_accounting(plan, run.governed.execution.result)

    @staticmethod
    def _validate_input(
        expected: GovernedRuntimeLock, actual: BacktestRunInput
    ) -> None:
        observed = GovernedRuntimeLock(
            strategy_version_id=actual.strategy_version_id,
            strategy_spec_hash=actual.strategy_spec_hash,
            strategy_code_hash=actual.strategy_code_hash,
            git_commit=actual.git_commit,
            runtime_id=actual.runtime_id,
            runtime_version=actual.runtime_version,
            runtime_parameter_hash=actual.runtime_parameter_hash,
        )
        if observed != expected:
            raise ResearchProtocolError("Governed runtime provenance changed.")

    @staticmethod
    def _validate_result_accounting(plan: RealMarketOOSPlan, result: object) -> None:
        from quantos.backtest import BacktestRunResult

        if not isinstance(result, BacktestRunResult):
            raise ResearchProtocolError("Backtest result type is invalid.")
        if (
            result.corporate_action_accounting
            is not CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
            or result.corporate_action_accounting_version
            != plan.corporate_action_accounting_version
            or result.corporate_action_component_hash
            != plan.corporate_action_component_hash
        ):
            raise ResearchProtocolError("Corporate Action accounting lock changed.")

    async def _seal_oos(
        self,
        plan: RealMarketOOSPlan,
        children: tuple[
            SplitSnapshotReference, SplitSnapshotReference, SplitSnapshotReference
        ],
        completed: tuple[OOSSplitResult, OOSSplitResult],
    ) -> OOSExecutionSeal:
        if tuple(item.split_type for item in completed) != (
            ResearchSplitType.DEVELOPMENT,
            ResearchSplitType.VALIDATION,
        ):
            raise ResearchProtocolError("OOS cannot run before DEV and Validation.")
        try:
            base = self._snapshot_store.require_valid(
                plan.dataset_plan.base_snapshot_id
            )
            reloaded = tuple(
                self._snapshot_store.require_valid(item.snapshot_id)
                for item in children
            )
        except DatasetSnapshotError as error:
            raise ResearchProtocolError("OOS Snapshot preflight failed.") from error
        self._validate_base_and_plan(plan, base.snapshot_hash)
        hashes = tuple(item.snapshot_hash for item in reloaded)
        expected = tuple(item.snapshot_hash for item in children)
        if hashes != expected:
            raise ResearchProtocolError("A child Snapshot changed before OOS.")
        typed_hashes = (hashes[0], hashes[1], hashes[2])
        oos_config = self._config(plan, plan.dataset_plan.out_of_sample)
        benchmark_input = await self._pairs.preflight_run_input(
            strategy_version_id=plan.benchmark.strategy_version_id,
            dataset_snapshot_id=children[2].snapshot_id,
            config=oos_config,
        )
        strategy_input = await self._pairs.preflight_run_input(
            strategy_version_id=plan.strategy.strategy_version_id,
            dataset_snapshot_id=children[2].snapshot_id,
            config=oos_config,
        )
        self._validate_input(plan.benchmark, benchmark_input)
        self._validate_input(plan.strategy, strategy_input)
        if (
            benchmark_input.dataset_snapshot_hash != children[2].snapshot_hash
            or strategy_input.dataset_snapshot_hash != children[2].snapshot_hash
            or benchmark_input.corporate_action_component_hash
            != plan.corporate_action_component_hash
            or strategy_input.corporate_action_component_hash
            != plan.corporate_action_component_hash
            or benchmark_input.config != oos_config
            or strategy_input.config != oos_config
        ):
            raise ResearchProtocolError("OOS governed input preflight changed.")
        seal_hash = compute_oos_seal_hash(
            plan_hash=plan.plan_hash,
            base_snapshot_hash=base.snapshot_hash,
            child_snapshot_hashes=typed_hashes,
        )
        return OOSExecutionSeal(
            plan_hash=plan.plan_hash,
            base_snapshot_hash=base.snapshot_hash,
            child_snapshot_hashes=typed_hashes,
            seal_hash=seal_hash,
        )
