"""Fault injection and filesystem isolation for atomic staged ingestion."""

import asyncio
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from pytest import MonkeyPatch

from quantos.core.enums import Timeframe
from quantos.core.models import Bar
from quantos.data import DataValidationError
from quantos.data.exceptions import StagingCommitError
from quantos.data.storage import BarFileMetadata, DataLineage, LocalBarStore
from tests.unit.data.factories import make_bar
from tests.unit.data.ingestion_factories import INGESTION_TIME


def cross_month_bars() -> tuple[Bar, ...]:
    return (
        make_bar(timestamp=datetime(2026, 1, 31, tzinfo=timezone.utc)),
        make_bar(timestamp=datetime(2026, 2, 1, tzinfo=timezone.utc)),
    )


def assert_no_commit(root: Path) -> None:
    assert not (root / "manifest.json").exists()
    assert not tuple(root.rglob("*.parquet"))
    assert not (root / ".staging").exists()


def test_second_partition_failure_leaves_no_partial_ingestion(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    store = LocalBarStore(tmp_path)
    original = LocalBarStore._write_partition
    calls = 0

    def fail_second_partition(
        current_store: LocalBarStore,
        *,
        group: list[Bar],
        exchange: str,
        timeframe: Timeframe,
        year: int,
        month: int,
        part_index: int,
        source: str,
        lineage: DataLineage,
        output_root: Path,
    ) -> BarFileMetadata:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("synthetic partition failure")
        return original(
            current_store,
            group=group,
            exchange=exchange,
            timeframe=timeframe,
            year=year,
            month=month,
            part_index=part_index,
            source=source,
            lineage=lineage,
            output_root=output_root,
        )

    monkeypatch.setattr(LocalBarStore, "_write_partition", fail_second_partition)

    with pytest.raises(StagingCommitError):
        asyncio.run(
            store.write_bars(
                cross_month_bars(),
                source="synthetic-test-data",
                ingestion_id=uuid4(),
            )
        )
    assert_no_commit(tmp_path)


def test_manifest_failure_rolls_back_already_moved_files(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    store = LocalBarStore(tmp_path)

    def fail_manifest(*args: object, **kwargs: object) -> None:
        del args, kwargs
        raise OSError("synthetic manifest replace failure")

    monkeypatch.setattr(store, "_write_manifest_atomic", fail_manifest)

    with pytest.raises(StagingCommitError):
        asyncio.run(
            store.write_bars(
                (make_bar(),),
                source="synthetic-test-data",
                ingestion_id=uuid4(),
            )
        )
    assert_no_commit(tmp_path)

    monkeypatch.undo()
    recovered = asyncio.run(
        store.write_bars(
            (make_bar(),),
            source="synthetic-test-data",
            ingestion_id=uuid4(),
        )
    )
    assert recovered.records_written == 1


def test_stale_cleanup_removes_only_old_uuid_directories(tmp_path: Path) -> None:
    store = LocalBarStore(tmp_path)
    staging = tmp_path / ".staging"
    old_id = uuid4()
    recent_id = uuid4()
    old = staging / str(old_id)
    recent = staging / str(recent_id)
    unrelated = staging / "do-not-delete"
    old.mkdir(parents=True)
    recent.mkdir()
    unrelated.mkdir()
    old_time = (INGESTION_TIME - timedelta(days=10)).timestamp()
    recent_time = (INGESTION_TIME + timedelta(days=1)).timestamp()
    os.utime(old, (old_time, old_time))
    os.utime(recent, (recent_time, recent_time))

    removed = asyncio.run(store.cleanup_stale_staging(older_than=INGESTION_TIME))

    assert removed == (old_id,)
    assert not old.exists()
    assert recent.is_dir()
    assert unrelated.is_dir()


def test_stale_cleanup_rejects_naive_cutoff(tmp_path: Path) -> None:
    with pytest.raises(DataValidationError):
        asyncio.run(
            LocalBarStore(tmp_path).cleanup_stale_staging(
                older_than=INGESTION_TIME.replace(tzinfo=None)
            )
        )


def test_staging_symlink_cannot_escape_datahub_root(tmp_path: Path) -> None:
    root = tmp_path / "hub"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / ".staging").symlink_to(outside, target_is_directory=True)
    marker = outside / "keep.txt"
    marker.write_text("keep", encoding="utf-8")

    with pytest.raises(StagingCommitError):
        asyncio.run(
            LocalBarStore(root).write_bars(
                (make_bar(),),
                source="synthetic-test-data",
                ingestion_id=uuid4(),
            )
        )
    assert marker.read_text(encoding="utf-8") == "keep"
    assert not tuple(outside.rglob("*.parquet"))


def test_cleanup_ignores_uuid_symlink_and_non_uuid_content(tmp_path: Path) -> None:
    staging = tmp_path / ".staging"
    target = tmp_path / "protected"
    target.mkdir()
    marker = target / "keep.txt"
    marker.write_text("keep", encoding="utf-8")
    link_id = uuid4()
    staging.mkdir()
    (staging / str(link_id)).symlink_to(target, target_is_directory=True)
    (staging / "ordinary-file").write_text("keep", encoding="utf-8")

    removed = asyncio.run(
        LocalBarStore(tmp_path).cleanup_stale_staging(
            older_than=datetime.now(timezone.utc) + timedelta(days=1)
        )
    )

    assert removed == ()
    assert marker.is_file()
    assert (staging / str(link_id)).is_symlink()
    assert (staging / "ordinary-file").is_file()


def test_malicious_symbol_never_becomes_a_path_component(tmp_path: Path) -> None:
    symbol = "../../escape-symbol"
    result = asyncio.run(
        LocalBarStore(tmp_path).write_bars(
            (make_bar(symbol=symbol),),
            source="synthetic-test-data",
            ingestion_id=uuid4(),
        )
    )

    assert result.records_written == 1
    assert all(
        symbol not in entry.relative_path and ".." not in entry.relative_path
        for entry in result.file_metadata
    )


def test_malicious_source_never_becomes_a_path_component(tmp_path: Path) -> None:
    source = "../../outside/source"
    result = asyncio.run(
        LocalBarStore(tmp_path).write_bars(
            (make_bar(),), source=source, ingestion_id=uuid4()
        )
    )

    assert result.records_written == 1
    assert all(source not in entry.relative_path for entry in result.file_metadata)
    assert not (tmp_path.parent / "outside").exists()


def test_safe_path_rejects_absolute_and_traversal_paths(tmp_path: Path) -> None:
    with pytest.raises(StagingCommitError):
        LocalBarStore._safe_path_under(tmp_path, Path("/absolute"))
    with pytest.raises(StagingCommitError):
        LocalBarStore._safe_path_under(tmp_path, Path("../escape"))


def test_duplicate_receipt_is_store_level_not_only_service_level(
    tmp_path: Path,
) -> None:
    store = LocalBarStore(tmp_path)
    ingestion_id = UUID("00000000-0000-4000-8000-000000000013")
    asyncio.run(
        store.write_bars(
            (make_bar(),),
            source="synthetic-test-data",
            ingestion_id=ingestion_id,
        )
    )

    from quantos.data.exceptions import DuplicateIngestionError

    with pytest.raises(DuplicateIngestionError):
        asyncio.run(
            store.write_bars(
                (make_bar(),),
                source="synthetic-test-data",
                ingestion_id=ingestion_id,
            )
        )
