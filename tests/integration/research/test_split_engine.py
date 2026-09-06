"""Warmup visibility and split-evaluation isolation through the real engine."""

import asyncio
from pathlib import Path

from quantos.backtest import BacktestService
from quantos.research import DatasetSnapshotSlicer, WarmupRangeResolver
from quantos.strategy.research import register_research_strategies
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeRegistry
from tests.fixtures.research_validation import (
    create_validation_dataset,
    validation_governance,
)
from tests.fixtures.strategy_runtime import (
    MemoryStrategyRepository,
    MemoryStrategySpecificationRepository,
)
from tests.unit.backtest.helpers import MemoryStrategyVersionRepository


def test_warmup_is_history_only_and_evaluation_state_starts_clean(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        fixture = await create_validation_dataset(tmp_path / "dataset")
        governance = validation_governance()
        split = fixture.plan.development
        split_config = await WarmupRangeResolver(
            fixture.snapshot_store
        ).resolve(
            base_snapshot_id=fixture.base_snapshot.snapshot_id,
            split=split,
            warmup_bars=fixture.plan.warmup_bars,
        )
        child = DatasetSnapshotSlicer(fixture.snapshot_store).slice(
            plan=fixture.plan,
            split=split,
            split_config=split_config,
        )
        registry = register_research_strategies(StrategyRuntimeRegistry())
        registry.freeze()
        backtests = BacktestService(
            strategies=MemoryStrategyRepository(governance.strategies),
            strategy_versions=MemoryStrategyVersionRepository(governance.versions),
            strategy_specifications=MemoryStrategySpecificationRepository(
                tuple(
                    (
                        version.strategy_version_id,
                        specification,
                    )
                    for version, specification in zip(
                        governance.versions,
                        governance.specifications,
                        strict=True,
                    )
                )
            ),
            snapshot_store=fixture.snapshot_store,
            runtime_factory=StrategyRuntimeFactory(registry),
        )

        executions = []
        for version in governance.versions:
            governed = await backtests.execute_strategy_version(
                strategy_version_id=version.strategy_version_id,
                dataset_snapshot_id=child.snapshot_id,
                config=fixture.settings.to_config(split),
            )
            executions.append(governed.execution)

        for execution in executions:
            assert execution.result.processed_bars == 30
            assert len(execution.equity_points) == 30
            assert execution.equity_points[0].timestamp == split.start
            assert all(
                item.timestamp >= split.start for item in execution.equity_points
            )
            assert all(item.timestamp >= split.start for item in execution.trace)
            assert all(item.timestamp >= split.start for item in execution.signals)
            assert all(
                item.created_at >= split.start for item in execution.order_intents
            )
            assert all(
                item.timestamp >= split.start for item in execution.risk_decisions
            )
            assert all(
                item.intent_created_at >= split.start for item in execution.orders
            )
            assert all(
                item.trade.timestamp >= split.start for item in execution.trades
            )

        benchmark, strategy = executions
        assert benchmark.signals[0].timestamp == split.start
        assert strategy.signals[0].timestamp == split.start
        assert benchmark.final_portfolio.initial_cash == fixture.settings.initial_cash
        assert strategy.final_portfolio.initial_cash == fixture.settings.initial_cash

    asyncio.run(scenario())
