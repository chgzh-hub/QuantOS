"""Real Parquet writes, partitions, idempotency, and conflicts."""

import asyncio
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from quantos.core.enums import Timeframe
from quantos.core.models import Bar
from quantos.data import DataConflictError, DataValidationError
from quantos.data.storage import BarWriteResult, LocalBarStore
from tests.unit.data.factories import BASE_TIME, make_bar


def run_write(
    store: LocalBarStore, bars: tuple[Bar, ...]
) -> BarWriteResult:
    return asyncio.run(store.write_bars(bars, source="synthetic-test-data"))


def at(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, tzinfo=timezone.utc)


def test_single_month_write_creates_real_parquet_and_manifest(
    tmp_path: Path,
) -> None:
    store = LocalBarStore(tmp_path)
    result = run_write(
        store,
        (make_bar(), make_bar(timestamp=BASE_TIME + timedelta(days=1))),
    )
    files = asyncio.run(store.list_files())

    assert result.files_written == 1
    assert result.records_written == 2
    assert len(files) == 1
    assert (tmp_path / files[0].relative_path).is_file()
    assert (tmp_path / "manifest.json").is_file()


@pytest.mark.parametrize(
    ("first", "second", "expected_years"),
    (
        (at(2026, 1, 31), at(2026, 2, 1), (2026, 2026)),
        (at(2025, 12, 31), at(2026, 1, 1), (2025, 2026)),
    ),
)
def test_cross_partition_write_splits_files(
    tmp_path: Path,
    first: datetime,
    second: datetime,
    expected_years: tuple[int, int],
) -> None:
    store = LocalBarStore(tmp_path)
    result = run_write(store, (make_bar(timestamp=first), make_bar(timestamp=second)))

    assert result.files_written == 2
    assert tuple(item.partition_year for item in result.file_metadata) == expected_years
    assert len({item.partition_month for item in result.file_metadata}) == 2
    assert len({item.ingestion_id for item in result.file_metadata}) == 1
    assert result.file_metadata[0].ingestion_id == result.lineage.ingestion_id


def test_partition_layout_has_no_symbol_directory(tmp_path: Path) -> None:
    result = run_write(LocalBarStore(tmp_path), (make_bar(),))
    path = result.file_metadata[0].relative_path

    assert "exchange=XTEST/timeframe=1d/year=2026/month=01" in path
    assert "symbol=" not in path


def test_same_batch_second_write_is_idempotent(tmp_path: Path) -> None:
    store = LocalBarStore(tmp_path)
    bars = (make_bar(), make_bar(timestamp=BASE_TIME + timedelta(days=1)))

    first = run_write(store, bars)
    second = run_write(store, bars)

    assert (first.records_written, second.records_written) == (2, 0)
    assert second.records_skipped == 2
    assert len(asyncio.run(store.list_files())) == 1


def test_conflicting_identity_is_rejected_without_overwrite(tmp_path: Path) -> None:
    store = LocalBarStore(tmp_path)
    original = make_bar(close=Decimal("10.5"))
    run_write(store, (original,))

    with pytest.raises(DataConflictError):
        run_write(store, (make_bar(close=Decimal("10.6")),))
    assert asyncio.run(store.list_files())[0].record_count == 1


def test_quality_error_prevents_any_file_write(tmp_path: Path) -> None:
    store = LocalBarStore(tmp_path)
    duplicate = make_bar()

    with pytest.raises(DataValidationError):
        run_write(store, (duplicate, duplicate))
    assert not (tmp_path / "manifest.json").exists()
    assert not tuple(tmp_path.rglob("*.parquet"))


def test_mixed_exchange_or_timeframe_write_is_rejected(tmp_path: Path) -> None:
    store = LocalBarStore(tmp_path)
    with pytest.raises(DataValidationError):
        run_write(store, (make_bar(), make_bar(exchange="OTHER")))
    with pytest.raises(DataValidationError):
        run_write(
            store,
            (make_bar(), make_bar(timeframe=Timeframe.ONE_HOUR)),
        )


def test_manifest_uses_relative_paths_and_contains_no_secret(tmp_path: Path) -> None:
    store = LocalBarStore(tmp_path)
    run_write(store, (make_bar(),))
    document = json.loads((tmp_path / "manifest.json").read_text())
    entry = document["files"][0]

    assert not Path(entry["relative_path"]).is_absolute()
    assert str(tmp_path) not in (tmp_path / "manifest.json").read_text()
    assert "password" not in document


def test_empty_write_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(DataValidationError):
        run_write(LocalBarStore(tmp_path), ())
