"""Adjusted Snapshot history and indicator integration verification."""

import asyncio
from datetime import date
from decimal import Decimal
from pathlib import Path

from quantos.backtest import BacktestContext, BacktestEngine
from quantos.core.enums import AdjustmentType, BacktestRunStatus
from quantos.core.models import Bar
from quantos.data.snapshot import InstrumentKey, SnapshotDataProvider
from tests.integration.data.test_dataset_snapshots import Fixture
from tests.integration.data.test_dataset_snapshots import bar as raw_bar
from tests.unit.backtest.helpers import (
    NoOpStrategy,
    make_config,
    make_run_input,
    make_strategy_version,
)
from tests.unit.backtest.test_engine_execution import bar
from tests.unit.data.reference_helpers import make_reference_session

KEY = InstrumentKey(symbol="TEST_A", exchange="TESTEX")


class AdjustedHistoryProbe(NoOpStrategy):
    def __init__(self) -> None:
        self.closes: tuple[Decimal, ...] = ()
        self.sma: Decimal | None = None

    async def on_bar(self, context: BacktestContext, current: Bar) -> None:
        self.closes = tuple(item.close for item in context.history.bars(KEY, 10))
        self.sma = context.indicators.sma(KEY, 2).value


def test_warmup_and_indicator_use_adjusted_snapshot_values_once(
    tmp_path: Path,
) -> None:
    fixture = Fixture(tmp_path, adjustment=AdjustmentType.FORWARD)
    second_time = raw_bar().timestamp.replace(day=6)
    second = bar(second_time, Decimal("200"))
    asyncio.run(fixture.bars.write_bars((second,), source="synthetic-snapshot"))
    asyncio.run(
        fixture.calendar.write_sessions(
            (make_reference_session(date(2026, 1, 6)),),
            source="synthetic-snapshot",
        )
    )
    snapshot = fixture.create(AdjustmentType.FORWARD)
    provider = SnapshotDataProvider(snapshot.snapshot_id, fixture.snapshots)
    version = make_strategy_version()
    config = make_config(
        adjustment=AdjustmentType.FORWARD,
        start=second_time,
    )
    strategy = AdjustedHistoryProbe()

    execution = asyncio.run(
        BacktestEngine(provider).execute(
            run_input=make_run_input(version, snapshot, config),
            snapshot=snapshot,
            strategy_version=version,
            strategy=strategy,
        )
    )

    assert execution.result.status is BacktestRunStatus.SUCCEEDED
    assert strategy.closes == (Decimal("52.5"), Decimal("120.0"))
    assert strategy.sma == Decimal("86.25")
    assert execution.result.processed_bars == 1
    assert len(execution.equity_points) == 1
