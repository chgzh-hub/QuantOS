"""M1-11 target-percent execution through metrics and artifact persistence."""

import asyncio
import json
from collections.abc import Sequence
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from quantos.backtest import (
    BacktestArtifactMetadata,
    BacktestArtifactStore,
    BacktestMetrics,
    BacktestPersistenceUnitOfWork,
    BacktestResultService,
    PersistedBacktestRun,
)
from quantos.backtest.engine import BacktestEngine
from quantos.backtest.performance_models import BacktestArtifactType
from quantos.core.enums import BacktestRunStatus, PositionSizingMode
from quantos.strategy.research import (
    FullyInvestedBuyAndHoldBenchmark,
    FullyInvestedBuyAndHoldParameters,
)
from tests.unit.backtest.helpers import (
    make_config,
    make_run_input,
    make_strategy_version,
    snapshot_fixture,
)
from tests.unit.backtest.test_target_percent_engine import bars


class RecordingUnitOfWork(BacktestPersistenceUnitOfWork):
    """Record research metadata without touching PostgreSQL."""

    def __init__(self) -> None:
        self.run: PersistedBacktestRun | None = None
        self.metrics: BacktestMetrics | None = None
        self.artifacts: tuple[BacktestArtifactMetadata, ...] = ()

    async def persist_success(
        self,
        run: PersistedBacktestRun,
        metrics: BacktestMetrics,
        artifacts: Sequence[BacktestArtifactMetadata],
    ) -> None:
        self.run = run
        self.metrics = metrics
        self.artifacts = tuple(artifacts)

    async def persist_failed(self, run: PersistedBacktestRun) -> None:
        raise AssertionError(f"unexpected failed run: {run.run_id}")


def test_target_percent_flows_through_metrics_and_artifact_persistence(
    tmp_path: Path,
) -> None:
    market_bars = bars(("100", "101", "102"))
    end = market_bars[-1].timestamp + timedelta(days=1)
    fixture = snapshot_fixture(
        tmp_path / "data",
        bars=market_bars,
        start=market_bars[0].timestamp - timedelta(hours=1),
        end=end,
        lot_size=Decimal("1"),
    )
    version = make_strategy_version()
    config = make_config(
        start=market_bars[0].timestamp - timedelta(hours=1),
        end=end,
        initial_cash=Decimal("10000"),
        base_currency="USD",
        position_sizing_mode=PositionSizingMode.TARGET_PERCENT,
        position_sizing_version=1,
    )
    run_input = make_run_input(version, fixture.snapshot, config)
    execution = asyncio.run(
        BacktestEngine(fixture.provider).execute(
            run_input=run_input,
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=FullyInvestedBuyAndHoldBenchmark(
                FullyInvestedBuyAndHoldParameters()
            ),
        )
    )

    unit_of_work = RecordingUnitOfWork()
    artifact_store = BacktestArtifactStore(tmp_path / "artifacts")
    receipt = asyncio.run(
        BacktestResultService(
            artifacts=artifact_store,
            unit_of_work=unit_of_work,
        ).persist(
            execution=execution,
            run_input=run_input,
            strategy_version=version,
        )
    )
    summary = next(
        item
        for item in unit_of_work.artifacts
        if item.artifact_type is BacktestArtifactType.RESULT_SUMMARY
    )
    document = json.loads(
        artifact_store.validate(summary).read_text(encoding="utf-8")
    )

    assert execution.result.status is BacktestRunStatus.SUCCEEDED
    assert execution.trades[0].trade.quantity == Decimal("99")
    assert receipt.result_hash == execution.result.result_hash
    assert unit_of_work.run is not None
    assert unit_of_work.metrics is not None
    assert unit_of_work.metrics.trades_count == 1
    assert unit_of_work.metrics.turnover == Decimal("0.996611183095783913")
    assert len(unit_of_work.artifacts) == 2
    assert summary.schema_version == 4
    assert document["position_sizing"]["semantics_version"] == 1
    assert len(document["position_sizing"]["decisions"]) == 1
