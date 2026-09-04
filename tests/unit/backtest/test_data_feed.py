"""Snapshot-only deterministic BacktestDataFeed tests."""

import asyncio
from datetime import timedelta
from pathlib import Path

import pytest

from quantos.backtest import (
    BacktestConfig,
    BacktestConfigurationError,
    BacktestDataFeed,
    BacktestDataNotAvailableError,
    BacktestEngine,
    BacktestSnapshotError,
)
from quantos.core.enums import AdjustmentType, Timeframe
from quantos.data.contracts import BarsResult, HistoricalBarsRequest
from quantos.data.providers import ParquetDataProvider
from quantos.data.reference import InstrumentReferenceService, LocalTradingCalendarStore
from quantos.data.snapshot import SnapshotDataProvider
from quantos.data.storage import LocalBarStore
from tests.unit.backtest.helpers import (
    END,
    FIRST_BAR_TIME,
    START,
    make_bar,
    make_config,
    snapshot_fixture,
)
from tests.unit.data.reference_helpers import MemoryInstrumentRepository


class OverrideBarsProvider(SnapshotDataProvider):
    """Test-only provider that exercises feed defense in depth."""

    def __init__(
        self,
        provider: SnapshotDataProvider,
        override: tuple[object, ...],
    ) -> None:
        super().__init__(provider.snapshot_id, provider._store)
        self._override = override

    async def get_bars(self, request: HistoricalBarsRequest) -> BarsResult:
        result = await super().get_bars(request)
        return result.model_copy(update={"bars": self._override})


def test_single_instrument_feed_and_left_closed_right_open(tmp_path: Path) -> None:
    fixture = snapshot_fixture(
        tmp_path,
        bars=(make_bar(timestamp=START), make_bar(timestamp=END)),
    )

    prepared = asyncio.run(
        BacktestDataFeed(fixture.provider).prepare(
            snapshot=fixture.snapshot,
            config=make_config(),
        )
    )

    assert [bar.timestamp for bar in prepared.bars] == [START]
    assert len(prepared.instruments) == 1


def test_multiple_instruments_sort_by_timestamp_exchange_symbol(
    tmp_path: Path,
) -> None:
    bars = (
        make_bar("TEST_B", FIRST_BAR_TIME),
        make_bar("TEST_A", FIRST_BAR_TIME),
        make_bar("TEST_B", FIRST_BAR_TIME + timedelta(hours=1)),
    )
    fixture = snapshot_fixture(tmp_path, bars=bars)

    prepared = asyncio.run(
        BacktestDataFeed(fixture.provider).prepare(
            snapshot=fixture.snapshot,
            config=make_config(),
        )
    )

    assert [(bar.timestamp, bar.exchange, bar.symbol) for bar in prepared.bars] == [
        (FIRST_BAR_TIME, "TESTEX", "TEST_A"),
        (FIRST_BAR_TIME, "TESTEX", "TEST_B"),
        (FIRST_BAR_TIME + timedelta(hours=1), "TESTEX", "TEST_B"),
    ]


@pytest.mark.parametrize(
    "config",
    [
        make_config(timeframe=Timeframe.ONE_HOUR),
        make_config(adjustment=AdjustmentType.FORWARD),
        make_config(start=START - timedelta(seconds=1)),
        make_config(end=END + timedelta(seconds=1)),
    ],
)
def test_config_must_stay_inside_snapshot_scope(
    tmp_path: Path, config: BacktestConfig
) -> None:
    fixture = snapshot_fixture(tmp_path)

    with pytest.raises(BacktestConfigurationError):
        asyncio.run(
            BacktestDataFeed(fixture.provider).prepare(
                snapshot=fixture.snapshot,
                config=config,
            )
        )


def test_empty_subrange_fails_instead_of_succeeding(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    empty_config = make_config(
        start=START + timedelta(hours=10),
        end=START + timedelta(hours=11),
    )

    with pytest.raises(BacktestDataNotAvailableError, match="No Bars"):
        asyncio.run(
            BacktestDataFeed(fixture.provider).prepare(
                snapshot=fixture.snapshot,
                config=empty_config,
            )
        )


def test_duplicate_bar_fails_closed(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    duplicated = (fixture.bars[0], fixture.bars[0])
    provider = OverrideBarsProvider(fixture.provider, duplicated)

    with pytest.raises(BacktestSnapshotError, match="Duplicate"):
        asyncio.run(
            BacktestDataFeed(provider).prepare(
                snapshot=fixture.snapshot,
                config=make_config(),
            )
        )


def test_current_parquet_provider_is_rejected(tmp_path: Path) -> None:
    current_provider = ParquetDataProvider(
        LocalBarStore(tmp_path),
        LocalTradingCalendarStore(tmp_path),
        InstrumentReferenceService(MemoryInstrumentRepository()),
    )

    with pytest.raises(BacktestSnapshotError, match="SnapshotDataProvider"):
        BacktestDataFeed(current_provider)
    with pytest.raises(BacktestSnapshotError, match="SnapshotDataProvider"):
        BacktestEngine(current_provider)
