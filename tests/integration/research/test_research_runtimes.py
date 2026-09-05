"""Governed synthetic timing, warmup, and adjusted-data research tests."""

import asyncio
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from quantos.core.enums import AdjustmentType, BacktestRunStatus, Side
from tests.fixtures.research import (
    memory_research_backtest_service,
    research_config,
    research_snapshot,
)


def test_benchmark_and_trend_follow_exact_next_bar_timeline(
    tmp_path: Path,
) -> None:
    fixture = research_snapshot(tmp_path)
    service, governance = memory_research_backtest_service(fixture)
    config = research_config(fixture)

    benchmark = asyncio.run(
        service.execute_strategy_version(
            strategy_version_id=governance.benchmark_version.strategy_version_id,
            dataset_snapshot_id=fixture.snapshot.snapshot_id,
            config=config,
        )
    )
    trend = asyncio.run(
        service.execute_strategy_version(
            strategy_version_id=governance.trend_version.strategy_version_id,
            dataset_snapshot_id=fixture.snapshot.snapshot_id,
            config=config,
        )
    )
    times = tuple(bar.timestamp for bar in fixture.raw_bars)

    assert benchmark.execution.result.status is BacktestRunStatus.SUCCEEDED
    assert [item.timestamp for item in benchmark.execution.signals] == [times[0]]
    assert [item.trade.timestamp for item in benchmark.execution.trades] == [times[1]]
    assert benchmark.execution.trades[0].trade.price == Decimal("102")
    assert benchmark.execution.trades[0].trade.quantity == Decimal("1")
    assert benchmark.execution.result.trades_count == 1
    assert benchmark.execution.result.open_positions_count == 1
    assert benchmark.execution.result.ending_equity == Decimal("988")
    assert benchmark.execution.result.ending_equity != Decimal("990")

    assert trend.execution.result.status is BacktestRunStatus.SUCCEEDED
    assert [item.timestamp for item in trend.execution.signals] == [
        times[2],
        times[5],
    ]
    assert [item.signal_type.value for item in trend.execution.signals] == [
        "buy",
        "sell",
    ]
    assert [item.trade.timestamp for item in trend.execution.trades] == [
        times[3],
        times[6],
    ]
    assert [item.trade.price for item in trend.execution.trades] == [
        Decimal("106"),
        Decimal("100"),
    ]
    assert [item.trade.side for item in trend.execution.trades] == [
        Side.BUY,
        Side.SELL,
    ]
    assert trend.execution.result.trades_count == 2
    assert trend.execution.result.open_positions_count == 0
    assert trend.execution.result.ending_equity == Decimal("994")
    assert all(
        signal.timestamp < trade.trade.timestamp
        for signal, trade in zip(
            trend.execution.signals,
            trend.execution.trades,
            strict=True,
        )
    )


def test_sma_warmup_is_visible_but_never_traded(
    tmp_path: Path,
) -> None:
    fixture = research_snapshot(tmp_path)
    service, governance = memory_research_backtest_service(fixture)
    first_tradable = fixture.raw_bars[2].timestamp
    config = research_config(fixture, start=first_tradable)

    trend = asyncio.run(
        service.execute_strategy_version(
            strategy_version_id=governance.trend_version.strategy_version_id,
            dataset_snapshot_id=fixture.snapshot.snapshot_id,
            config=config,
        )
    )

    assert trend.execution.result.status is BacktestRunStatus.SUCCEEDED
    assert trend.execution.result.processed_bars == 7
    assert trend.execution.signals[0].timestamp == first_tradable
    assert trend.execution.trades[0].trade.timestamp == fixture.raw_bars[3].timestamp
    assert all(item.timestamp >= first_tradable for item in trend.execution.signals)
    assert all(
        item.trade.timestamp > first_tradable for item in trend.execution.trades
    )


def test_forward_adjusted_snapshot_drives_sma_and_execution_once(
    tmp_path: Path,
) -> None:
    fixture = research_snapshot(tmp_path, adjustment=AdjustmentType.FORWARD)
    service, governance = memory_research_backtest_service(fixture)
    config = research_config(fixture)

    trend = asyncio.run(
        service.execute_strategy_version(
            strategy_version_id=governance.trend_version.strategy_version_id,
            dataset_snapshot_id=fixture.snapshot.snapshot_id,
            config=config,
        )
    )

    assert config.adjustment is AdjustmentType.FORWARD
    assert [item.trade.price for item in trend.execution.trades] == [
        Decimal("53"),
        Decimal("50"),
    ]
    assert [item.trade.timestamp for item in trend.execution.trades] == [
        fixture.raw_bars[3].timestamp,
        fixture.raw_bars[6].timestamp,
    ]
    assert trend.execution.result.ending_equity == Decimal("997")
    assert trend.execution.trades[0].trade.price * Decimal("2") == Decimal("106")
    assert trend.execution.trades[1].trade.timestamp > (
        trend.execution.signals[1].timestamp
    )
    assert fixture.snapshot.scope.end - fixture.snapshot.scope.start == timedelta(
        days=9
    )
