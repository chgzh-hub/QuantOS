"""M1-10 six-run OOS protocol, determinism, drift, and tamper gates."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest

from quantos.backtest import (
    BacktestRunInput,
    CommissionModelType,
    CommissionSpec,
    CorporateActionLedger,
    ExecutionCostConfig,
    SlippageModelType,
    SlippageSpec,
)
from quantos.config import Settings
from quantos.core.enums import (
    CorporateActionAccountingMode,
    CorporateActionType,
    Timeframe,
)
from quantos.core.models import Bar, CorporateAction
from quantos.data.reference import InstrumentReferenceService, LocalCorporateActionStore
from quantos.data.snapshot import DatasetSnapshotBuilder
from quantos.research import DatasetSnapshotSlicer, WarmupRangeResolver
from quantos.research.exceptions import (
    ResearchExperimentExecutionError,
    ResearchProtocolError,
)
from quantos.research.oos_models import GovernedRuntimeLock, RealMarketOOSPlan
from quantos.research.oos_service import RealMarketOOSExperimentService
from quantos.research.service import (
    GovernedResearchPair,
    GovernedResearchRun,
    ResearchExperimentService,
)
from quantos.research.validation_models import ResearchDatasetPlan
from quantos.strategy.research import register_research_strategies
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeRegistry
from tests.fixtures.research import ResearchGovernanceFixture
from tests.fixtures.research_validation import (
    ValidationDatasetFixture,
    create_validation_dataset,
    validation_governance,
)
from tests.integration.research.test_research_validation import (
    FACT_MODELS,
    build_system,
    counts,
    run_count,
)
from tests.unit.data.reference_helpers import (
    MemoryInstrumentRepository,
    make_reference_instrument,
)


class RecordingPairs:
    """Observe strict order and optionally fail after a persisted target run."""

    def __init__(
        self, delegate: ResearchExperimentService, fail_position: int | None = None
    ) -> None:
        self.delegate = delegate
        self.fail_position = fail_position
        self.calls: list[str] = []

    async def preflight_run_input(
        self,
        *,
        strategy_version_id: UUID,
        dataset_snapshot_id: UUID,
        config: object,
    ) -> BacktestRunInput:
        return await self.delegate.preflight_run_input(
            strategy_version_id=strategy_version_id,
            dataset_snapshot_id=dataset_snapshot_id,
            config=config,
        )

    async def execute_benchmark(self, experiment: object) -> GovernedResearchRun:
        from quantos.research import ResearchExperiment

        assert isinstance(experiment, ResearchExperiment)
        self.calls.append(f"{experiment.name}:benchmark")
        result = await self.delegate.execute_benchmark(experiment)
        self._fail_if_selected()
        return result

    async def execute_strategy_against_benchmark(
        self, experiment: object, benchmark: GovernedResearchRun
    ) -> GovernedResearchPair:
        from quantos.research import ResearchExperiment

        assert isinstance(experiment, ResearchExperiment)
        self.calls.append(f"{experiment.name}:strategy")
        result = await self.delegate.execute_strategy_against_benchmark(
            experiment, benchmark
        )
        self._fail_if_selected()
        return result

    def _fail_if_selected(self) -> None:
        if self.fail_position == len(self.calls):
            raise ResearchExperimentExecutionError("controlled persisted failure")


async def _dataset(root: Path) -> ValidationDatasetFixture:
    original = await create_validation_dataset(root)
    instrument = make_reference_instrument(
        instrument_id=UUID(int=2201), symbol="TEST_A", exchange="TESTEX"
    )
    action_store = LocalCorporateActionStore(root)
    await action_store.write_corporate_actions(
        (
            CorporateAction(
                instrument_id=instrument.instrument_id,
                symbol=instrument.symbol,
                exchange=instrument.exchange,
                action_type=CorporateActionType.CASH_DIVIDEND,
                ex_date=(original.plan.development.start + timedelta(days=10)).date(),
                cash_amount=Decimal("1.25"),
                currency="CNY",
                source="fixture:oos-actions-v1",
            ),
        ),
        source="fixture:oos-actions-v1",
    )
    base = await DatasetSnapshotBuilder(
        bar_store=original.bar_store,
        calendar_store=original.calendar_store,
        instrument_reference=InstrumentReferenceService(
            MemoryInstrumentRepository((instrument,))
        ),
        factor_store=original.factor_store,
        action_store=action_store,
        snapshot_store=original.snapshot_store,
    ).create(original.base_snapshot.scope.model_copy(update={"name": "M1-10 fixture"}))
    plan = ResearchDatasetPlan.create(
        name="M1-10 fixture plan",
        created_by="test-suite",
        base_snapshot_id=base.snapshot_id,
        base_snapshot_hash=base.snapshot_hash,
        development=original.plan.development,
        validation=original.plan.validation,
        out_of_sample=original.plan.out_of_sample,
        warmup_bars=5,
    )
    return replace(original, base_snapshot=base, plan=plan)


def _lock(governance: ResearchGovernanceFixture, index: int) -> GovernedRuntimeLock:
    registry = register_research_strategies(StrategyRuntimeRegistry())
    registry.freeze()
    created = StrategyRuntimeFactory(registry).create(
        strategy=governance.strategies[index],
        strategy_version=governance.versions[index],
        specification=governance.specifications[index],
    )
    version = governance.versions[index]
    assert version.spec_hash and version.code_hash and version.git_commit
    return GovernedRuntimeLock(
        strategy_version_id=version.strategy_version_id,
        strategy_spec_hash=version.spec_hash,
        strategy_code_hash=version.code_hash,
        git_commit=version.git_commit,
        runtime_id=created.provenance.runtime_id,
        runtime_version=created.provenance.runtime_version,
        runtime_parameter_hash=created.provenance.runtime_parameter_hash,
    )


def _costs() -> ExecutionCostConfig:
    return ExecutionCostConfig(
        commission=CommissionSpec(
            model_type=CommissionModelType.PROPORTIONAL,
            rate=Decimal("0.001"),
        ),
        slippage=SlippageSpec(
            model_type=SlippageModelType.BPS,
            bps=Decimal("5"),
        ),
    )


def _plan(
    fixture: ValidationDatasetFixture, governance: ResearchGovernanceFixture
) -> RealMarketOOSPlan:
    ledger = CorporateActionLedger.from_snapshot(
        snapshot=fixture.base_snapshot,
        store=fixture.snapshot_store,
        mode=CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS,
    )
    return RealMarketOOSPlan.create(
        name="M1-10 integration",
        created_by="test-suite",
        dataset_plan=fixture.plan,
        settings=fixture.settings,
        strategy=_lock(governance, 1),
        benchmark=_lock(governance, 0),
        execution_costs=_costs(),
        corporate_action_component_hash=ledger.provenance.component_hash,
    )


def test_two_round_oos_is_ordered_persisted_and_deterministic(
    test_database_settings: Settings, tmp_path: Path
) -> None:
    async def scenario() -> None:
        fixture = await _dataset(tmp_path / "dataset")
        governance = validation_governance()
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=tmp_path / "artifacts",
        )
        recording = RecordingPairs(system.pairs)
        service = RealMarketOOSExperimentService(
            pairs=recording,
            slicer=DatasetSnapshotSlicer(fixture.snapshot_store),
            warmup=WarmupRangeResolver(fixture.snapshot_store),
            snapshot_store=fixture.snapshot_store,
        )
        plan = _plan(fixture, governance)
        before_runs = await run_count(test_database_settings)
        before_facts = await counts(test_database_settings, FACT_MODELS)

        first = await service.run(plan, hypothesis="fixed", created_by="test-suite")
        second = await service.run(plan, hypothesis="fixed", created_by="test-suite")

        assert await run_count(test_database_settings) == before_runs + 12
        assert await counts(test_database_settings, FACT_MODELS) == before_facts
        assert (
            len(
                {
                    item.run_id
                    for result in first.ordered_results
                    for item in (result.benchmark, result.strategy)
                }
            )
            == 6
        )
        assert (
            len(
                {
                    item.run_id
                    for result in second.ordered_results
                    for item in (result.benchmark, result.strategy)
                }
            )
            == 6
        )
        assert {
            item.run_id
            for result in first.ordered_results
            for item in (result.benchmark, result.strategy)
        }.isdisjoint(
            {
                item.run_id
                for result in second.ordered_results
                for item in (result.benchmark, result.strategy)
            }
        )
        assert first.result_hash == second.result_hash
        assert first.oos_seal.seal_hash == second.oos_seal.seal_hash
        assert (
            recording.calls
            == [
                "M1-10 integration [development]:benchmark",
                "M1-10 integration [development]:strategy",
                "M1-10 integration [validation]:benchmark",
                "M1-10 integration [validation]:strategy",
                "M1-10 integration [out_of_sample]:benchmark",
                "M1-10 integration [out_of_sample]:strategy",
            ]
            * 2
        )
        for left, right, expected_bars in zip(
            first.ordered_results, second.ordered_results, (30, 20, 20), strict=True
        ):
            assert left.snapshot_id == right.snapshot_id
            assert left.snapshot_hash == right.snapshot_hash
            assert left.comparison == right.comparison
            assert (
                left.benchmark.model_copy(update={"run_id": right.benchmark.run_id})
                == right.benchmark
            )
            assert (
                left.strategy.model_copy(update={"run_id": right.strategy.run_id})
                == right.strategy
            )
            assert left.benchmark.processed_bars == expected_bars
            assert left.strategy.processed_bars == expected_bars
            assert left.benchmark.corporate_actions_applied >= 0
            assert left.strategy.corporate_actions_applied >= 0
            assert len(await system.queries.get_artifacts(left.benchmark.run_id)) == 2
            assert len(await system.queries.get_artifacts(left.strategy.run_id)) == 2

    asyncio.run(scenario())


@pytest.mark.parametrize("failure_position", range(1, 7))
def test_each_failure_position_stops_all_later_runs(
    failure_position: int,
    test_database_settings: Settings,
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        fixture = await _dataset(tmp_path / f"failure-{failure_position}")
        governance = validation_governance()
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=tmp_path / f"artifacts-{failure_position}",
        )
        recording = RecordingPairs(system.pairs, fail_position=failure_position)
        service = RealMarketOOSExperimentService(
            pairs=recording,
            slicer=DatasetSnapshotSlicer(fixture.snapshot_store),
            warmup=WarmupRangeResolver(fixture.snapshot_store),
            snapshot_store=fixture.snapshot_store,
        )
        before = await run_count(test_database_settings)

        with pytest.raises(ResearchProtocolError):
            await service.run(
                _plan(fixture, governance), hypothesis="fixed", created_by="test"
            )

        assert len(recording.calls) == failure_position
        assert await run_count(test_database_settings) == before + failure_position

    asyncio.run(scenario())


def test_frozen_plan_ignores_current_datahub_drift(
    test_database_settings: Settings, tmp_path: Path
) -> None:
    async def scenario() -> None:
        fixture = await _dataset(tmp_path / "drift")
        governance = validation_governance()
        plan = _plan(fixture, governance)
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
                    volume=Decimal("1"),
                    timeframe=Timeframe.ONE_DAY,
                ),
            ),
            source="fixture:current-drift",
        )
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=tmp_path / "drift-artifacts",
        )
        result = await RealMarketOOSExperimentService(
            pairs=system.pairs,
            slicer=DatasetSnapshotSlicer(fixture.snapshot_store),
            warmup=WarmupRangeResolver(fixture.snapshot_store),
            snapshot_store=fixture.snapshot_store,
        ).run(plan, hypothesis="fixed", created_by="test")

        assert result.plan_hash == plan.plan_hash
        assert fixture.snapshot_store.validate(fixture.base_snapshot.snapshot_id).valid

    asyncio.run(scenario())


def test_base_component_tamper_fails_before_any_run(
    test_database_settings: Settings, tmp_path: Path
) -> None:
    async def scenario() -> None:
        fixture = await _dataset(tmp_path / "tamper")
        governance = validation_governance()
        plan = _plan(fixture, governance)
        component = next(
            item
            for item in fixture.base_snapshot.components
            if item.relative_path and item.component_type.value == "bar_file"
        )
        path = fixture.root / component.relative_path
        path.write_bytes(path.read_bytes() + b"tamper")
        system = await build_system(
            settings=test_database_settings,
            fixture=fixture,
            governance=governance,
            artifacts=tmp_path / "tamper-artifacts",
        )
        before = await run_count(test_database_settings)

        with pytest.raises(ResearchProtocolError):
            await RealMarketOOSExperimentService(
                pairs=system.pairs,
                slicer=DatasetSnapshotSlicer(fixture.snapshot_store),
                warmup=WarmupRangeResolver(fixture.snapshot_store),
                snapshot_store=fixture.snapshot_store,
            ).run(plan, hypothesis="fixed", created_by="test")

        assert await run_count(test_database_settings) == before

    asyncio.run(scenario())
