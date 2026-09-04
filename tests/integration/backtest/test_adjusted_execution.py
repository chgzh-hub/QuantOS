"""Adjusted frozen Snapshot execution uses provider prices exactly once."""

import asyncio
from datetime import date
from decimal import Decimal
from pathlib import Path

from quantos.backtest import BacktestEngine
from quantos.core.enums import AdjustmentType
from quantos.data.snapshot import SnapshotDataProvider
from tests.integration.data.test_dataset_snapshots import Fixture
from tests.integration.data.test_dataset_snapshots import bar as raw_bar
from tests.unit.backtest.helpers import (
    make_config,
    make_run_input,
    make_strategy_version,
)
from tests.unit.backtest.test_engine_execution import BuyFirstBar, bar
from tests.unit.data.reference_helpers import make_reference_session


def test_engine_fills_at_adjusted_snapshot_close_without_reapplying_factor(
    tmp_path: Path,
) -> None:
    fixture = Fixture(tmp_path, adjustment=AdjustmentType.FORWARD)
    second = bar(raw_bar().timestamp.replace(day=6), Decimal("200"))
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
    config = make_config(adjustment=AdjustmentType.FORWARD)

    execution = asyncio.run(
        BacktestEngine(provider).execute(
            run_input=make_run_input(version, snapshot, config),
            snapshot=snapshot,
            strategy_version=version,
            strategy=BuyFirstBar(version),
        )
    )

    assert execution.trades[0].trade.price == Decimal("120.0")
    assert execution.trades[0].trade.price != second.close
