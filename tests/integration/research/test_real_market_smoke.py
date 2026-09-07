"""Smoke-only research on one frozen Provider-shaped SPY dataset."""

import asyncio
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from quantos.backtest import (
    BacktestConfig,
    CommissionModelType,
    CommissionSpec,
    ExecutionCostConfig,
    SlippageModelType,
    SlippageSpec,
)
from quantos.config import Settings
from quantos.core.enums import AdjustmentType, StrategyStatus, Timeframe
from quantos.core.models import StrategyVersion
from quantos.core.strategy_hashing import hash_strategy_specification
from quantos.data.real_market.service import RealMarketDataImportService
from quantos.data.reference import InstrumentReferenceService
from quantos.data.snapshot import (
    DatasetSnapshotBuilder,
    DatasetSnapshotRequest,
    DatasetSnapshotStore,
)
from quantos.db import create_database_resources
from quantos.persistence.repositories import SQLAlchemyInstrumentRepository
from quantos.research import ResearchExperiment
from quantos.strategy.research import (
    buy_and_hold_specification,
    simple_trend_filter_specification,
)
from tests.fixtures.real_market import SPY_KEY, real_market_components
from tests.fixtures.research import ResearchGovernanceFixture, research_governance
from tests.integration.research.test_research_validation import (
    FACT_MODELS,
    build_system,
    counts,
    run_count,
)


@dataclass(frozen=True, slots=True)
class SnapshotFixture:
    snapshot_store: DatasetSnapshotStore


def real_governance() -> ResearchGovernanceFixture:
    baseline = research_governance()
    benchmark, trend = baseline.strategies
    benchmark_spec = buy_and_hold_specification(
        strategy_id=benchmark.strategy_id,
        version="1.0.6",
        symbols=("SPY",),
    )
    trend_spec = simple_trend_filter_specification(
        strategy_id=trend.strategy_id,
        version="1.0.6",
        symbols=("SPY",),
        sma_period=5,
    )
    benchmark_version = StrategyVersion(
        strategy_version_id=UUID("00000000-0000-0000-0000-000000001601"),
        strategy_id=benchmark.strategy_id,
        version=benchmark_spec.version,
        status=StrategyStatus.TESTING,
        spec_hash=hash_strategy_specification(benchmark_spec),
        code_hash="d" * 64,
        git_commit="c" * 40,
    )
    trend_version = StrategyVersion(
        strategy_version_id=UUID("00000000-0000-0000-0000-000000001602"),
        strategy_id=trend.strategy_id,
        version=trend_spec.version,
        status=StrategyStatus.TESTING,
        spec_hash=hash_strategy_specification(trend_spec),
        code_hash="e" * 64,
        git_commit="c" * 40,
    )
    return ResearchGovernanceFixture(
        strategies=(benchmark, trend),
        versions=(benchmark_version, trend_version),
        specifications=(benchmark_spec, trend_spec),
    )


def test_real_market_snapshot_runs_fixed_benchmark_and_trend_smoke(
    test_database_settings: Settings, tmp_path: Path
) -> None:
    async def scenario() -> None:
        components = await real_market_components(tmp_path / "data")
        resources = create_database_resources(test_database_settings)
        try:
            repository = SQLAlchemyInstrumentRepository(resources.session_factory)
            reference = InstrumentReferenceService(repository)
            existing = await reference.get_instrument("SPY", "ARCX")
            if existing is None:
                await repository.add(components.instrument)
            else:
                assert existing == components.instrument
            importer = RealMarketDataImportService(
                adapter=components.adapter,
                mappings=components.mappings,
                instrument_reference=reference,
                calendar_store=components.calendar,
                bar_store=components.bar_store,
            )
            report = await importer.import_dataset(components.request)
            snapshot_store = DatasetSnapshotStore(tmp_path / "data")
            snapshot = await DatasetSnapshotBuilder(
                bar_store=components.bar_store,
                calendar_store=components.calendar,
                instrument_reference=reference,
                snapshot_store=snapshot_store,
            ).create(
                DatasetSnapshotRequest(
                    name="M1-06 SPY real-market smoke",
                    description="Provider-shaped fixture; smoke only.",
                    created_by="human:test-researcher",
                    instruments=(SPY_KEY,),
                    start=components.request.start,
                    end=components.request.end,
                    timeframe=Timeframe.ONE_DAY,
                    adjustment=AdjustmentType.NONE,
                )
            )
            governance = real_governance()
            system = await build_system(
                settings=test_database_settings,
                fixture=SnapshotFixture(snapshot_store),
                governance=governance,
                artifacts=tmp_path / "artifacts",
            )
            config = BacktestConfig(
                start=snapshot.scope.start,
                end=snapshot.scope.end,
                timeframe=Timeframe.ONE_DAY,
                adjustment=AdjustmentType.NONE,
                initial_cash=Decimal("10000"),
                base_currency="USD",
                seed=0,
                execution_costs=ExecutionCostConfig(
                    commission=CommissionSpec(
                        model_type=CommissionModelType.PROPORTIONAL,
                        rate=Decimal("0.001"),
                    ),
                    slippage=SlippageSpec(
                        model_type=SlippageModelType.BPS,
                        bps=Decimal("5"),
                    ),
                ),
            )
            declaration = ResearchExperiment(
                name="M1-06 fixed SPY smoke",
                created_by="human:test-researcher",
                strategy_version_id=governance.trend_version.strategy_version_id,
                benchmark_strategy_version_id=(
                    governance.benchmark_version.strategy_version_id
                ),
                dataset_snapshot_id=snapshot.snapshot_id,
                backtest_config=config,
                hypothesis="Pipeline smoke only; no performance conclusion.",
            )
            before_runs = await run_count(test_database_settings)
            before_facts = await counts(test_database_settings, FACT_MODELS)
            first = await system.pairs.run(declaration)
            second = await system.pairs.run(declaration)
            assert report.written_count == 10
            assert await run_count(test_database_settings) == before_runs + 4
            assert first.strategy_run_id != second.strategy_run_id
            assert first.benchmark_run_id != second.benchmark_run_id
            assert first.strategy_input_hash == second.strategy_input_hash
            assert first.benchmark_input_hash == second.benchmark_input_hash
            assert first.strategy_result_hash == second.strategy_result_hash
            assert first.benchmark_result_hash == second.benchmark_result_hash
            assert first.strategy_metrics_hash == second.strategy_metrics_hash
            assert first.benchmark_metrics_hash == second.benchmark_metrics_hash
            assert first.comparison == second.comparison
            assert first.dataset_snapshot_hash == snapshot.snapshot_hash
            assert first.conclusion is None
            assert first.benchmark_metrics.trades_count == 1
            assert first.benchmark_metrics.end_equity == Decimal(
                "10010.29101375000000000000000"
            )
            assert first.benchmark_metrics.total_return == Decimal(
                "0.001029101375000000"
            )
            assert first.benchmark_metrics.max_drawdown == Decimal(
                "-0.000299721528315925"
            )
            assert first.strategy_metrics.trades_count == 2
            assert first.strategy_metrics.end_equity == Decimal(
                "10004.55850300000000000000000"
            )
            assert first.strategy_metrics.total_return == Decimal(
                "0.000455850300000000"
            )
            assert first.strategy_metrics.max_drawdown == Decimal(
                "-0.000299871549684337"
            )
            assert await counts(test_database_settings, FACT_MODELS) == before_facts
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())
