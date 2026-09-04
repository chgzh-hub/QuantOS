"""Real Parquet, manifest, query, integrity, and atomic Calendar tests."""

import asyncio
import json
import os
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pytest

from quantos.data.exceptions import (
    DataValidationError,
    DuplicateIngestionError,
    UnsupportedSchemaVersionError,
)
from quantos.data.reference import (
    CalendarWriteResult,
    LocalTradingCalendarStore,
    ReferenceDataConflictError,
    ReferenceDataCorruptionError,
    ReferenceDataStorageError,
    ReferenceFileMetadata,
)
from quantos.data.reference.codec import TradingSessionParquetCodec
from quantos.data.storage.store import compute_file_sha256
from tests.unit.data.reference_helpers import make_reference_session


def write(
    store: LocalTradingCalendarStore,
    sessions: tuple[Any, ...],
    *,
    source: str = "synthetic-calendar",
    ingestion_id: Any = None,
) -> CalendarWriteResult:
    return asyncio.run(
        store.write_sessions(sessions, source=source, ingestion_id=ingestion_id)
    )


def test_real_parquet_write_read_manifest_and_validation(tmp_path: Path) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    session = make_reference_session()

    result = write(store, (session,), source="synthetic source with spaces")
    restored = asyncio.run(store.get_sessions(" testex ", session.trading_date))
    validation = asyncio.run(store.validate_store())
    entry = result.file_metadata[0]
    parquet_path = store.root / entry.relative_path

    assert restored == (session,)
    assert parquet_path.read_bytes()[:4] == b"PAR1"
    assert entry.source == "synthetic source with spaces"
    assert "synthetic source with spaces" not in entry.relative_path
    assert entry.content_hash
    assert validation.is_valid
    assert validation.files_checked == 1
    assert validation.records_checked == 1


def test_calendar_query_is_inclusive_sorted_and_exchange_scoped(
    tmp_path: Path,
) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    sessions = (
        make_reference_session(date(2026, 1, 7)),
        make_reference_session(date(2026, 1, 5)),
        make_reference_session(date(2026, 1, 6)),
    )
    write(store, sessions)
    other_store = LocalTradingCalendarStore(tmp_path)

    selected = asyncio.run(
        other_store.get_calendar("TESTEX", date(2026, 1, 5), date(2026, 1, 6))
    )
    empty = asyncio.run(store.get_calendar("OTHER", date(2026, 1, 5), date(2026, 1, 7)))

    assert tuple(item.trading_date for item in selected) == (
        date(2026, 1, 5),
        date(2026, 1, 6),
    )
    assert empty == ()


def test_multi_session_day_is_supported_and_deterministic(tmp_path: Path) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    afternoon = make_reference_session(
        session_name="afternoon", open_hour=13, close_hour=15
    )
    morning = make_reference_session(session_name="morning", open_hour=9, close_hour=12)
    write(store, (afternoon, morning))

    first = asyncio.run(store.get_sessions("TESTEX", date(2026, 1, 5)))
    second = asyncio.run(store.get_sessions("TESTEX", date(2026, 1, 5)))

    assert first == second
    assert tuple(item.session_name for item in first) == ("morning", "afternoon")


def test_store_never_generates_weekdays_or_holidays(tmp_path: Path) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    write(store, (make_reference_session(date(2026, 1, 5)),))

    absent_weekday = asyncio.run(store.get_sessions("TESTEX", date(2026, 1, 6)))

    assert absent_weekday == ()
    assert not asyncio.run(store.is_trading_day("TESTEX", date(2026, 1, 6)))


def test_trading_day_navigation_uses_only_explicit_dates(tmp_path: Path) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    write(
        store,
        (
            make_reference_session(date(2026, 1, 5)),
            make_reference_session(date(2026, 1, 9)),
        ),
    )

    assert asyncio.run(store.is_trading_day("TESTEX", date(2026, 1, 5)))
    assert asyncio.run(store.next_trading_day("TESTEX", date(2026, 1, 5))) == date(
        2026, 1, 9
    )
    assert asyncio.run(store.previous_trading_day("TESTEX", date(2026, 1, 9))) == date(
        2026, 1, 5
    )
    assert asyncio.run(store.next_trading_day("TESTEX", date(2026, 1, 9))) is None
    assert asyncio.run(store.previous_trading_day("TESTEX", date(2026, 1, 5))) is None


def test_cross_year_write_creates_one_version_file_per_partition(
    tmp_path: Path,
) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    result = write(
        store,
        (
            make_reference_session(date(2025, 12, 31)),
            make_reference_session(date(2026, 1, 2)),
        ),
    )

    assert result.files_written == 2
    assert {item.partition_year for item in result.file_metadata} == {2025, 2026}
    assert all(
        "/sessions-" in item.relative_path and item.relative_path.endswith(".parquet")
        for item in result.file_metadata
    )


def test_identical_fact_is_skipped_but_ingestion_id_is_completed(
    tmp_path: Path,
) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    session = make_reference_session()
    write(store, (session,), ingestion_id=uuid4())

    result = write(store, (session,), ingestion_id=uuid4())
    manifest = json.loads((store.root / "manifest.json").read_text())

    assert result.records_written == 0
    assert result.records_skipped == 1
    assert result.files_written == 0
    assert len(manifest["completed_ingestions"]) == 2


def test_completed_ingestion_id_cannot_be_reused(tmp_path: Path) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    ingestion_id = uuid4()
    session = make_reference_session()
    write(store, (session,), ingestion_id=ingestion_id)

    with pytest.raises(DuplicateIngestionError):
        write(store, (session,), ingestion_id=ingestion_id)


def test_uuid_named_session_and_fact_conflicts_are_rejected(tmp_path: Path) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    original = make_reference_session()
    write(store, (original,))

    with pytest.raises(ReferenceDataConflictError):
        write(
            store,
            (
                original.model_copy(
                    update={"close_time": original.close_time - timedelta(hours=1)}
                ),
            ),
        )
    with pytest.raises(ReferenceDataConflictError):
        write(
            store,
            (make_reference_session(session_id=uuid4()),),
        )


def test_new_overlapping_session_fails_merged_quality_gate(tmp_path: Path) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    write(store, (make_reference_session(close_hour=12),))

    with pytest.raises(DataValidationError):
        write(
            store,
            (
                make_reference_session(
                    session_name="overlap", open_hour=11, close_hour=15
                ),
            ),
        )


def test_second_partition_write_failure_leaves_no_visible_partial_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    original = store._write_partition
    calls = 0

    def fail_second(**kwargs: Any) -> ReferenceFileMetadata:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise ReferenceDataStorageError("injected partition failure")
        return original(**kwargs)

    monkeypatch.setattr(store, "_write_partition", fail_second)
    with pytest.raises(ReferenceDataStorageError):
        write(
            store,
            (
                make_reference_session(date(2025, 12, 31)),
                make_reference_session(date(2026, 1, 2)),
            ),
        )

    assert not (store.root / "manifest.json").exists()
    assert list(store.root.rglob("*.parquet")) == []


def test_manifest_failure_restores_old_partition_and_next_write_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    old = make_reference_session(date(2026, 1, 5))
    new = make_reference_session(date(2026, 1, 6))
    write(store, (old,))
    original = store._write_manifest_atomic

    def fail_manifest(_: Any) -> None:
        raise ReferenceDataStorageError("injected manifest failure")

    monkeypatch.setattr(store, "_write_manifest_atomic", fail_manifest)
    with pytest.raises(ReferenceDataStorageError):
        write(store, (new,))
    assert asyncio.run(
        store.get_calendar("TESTEX", date(2026, 1, 1), date(2026, 1, 31))
    ) == (old,)

    monkeypatch.setattr(store, "_write_manifest_atomic", original)
    assert write(store, (new,)).records_written == 1
    assert asyncio.run(
        store.get_calendar("TESTEX", date(2026, 1, 1), date(2026, 1, 31))
    ) == (old, new)


def test_incomplete_rollback_is_explicit_and_preserves_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    write(store, (make_reference_session(date(2026, 1, 5)),))
    ingestion_id = uuid4()
    real_replace = os.replace

    def fail_moves_from_staging_to_formal(
        source: str | Path, destination: str | Path
    ) -> None:
        source_path = Path(source)
        destination_path = Path(destination)
        from_staging = ".staging" in source_path.parts
        to_formal = ".staging" not in destination_path.parts
        if from_staging and to_formal:
            raise OSError("injected incomplete rollback")
        real_replace(source, destination)

    monkeypatch.setattr(
        "quantos.data.reference.store.os.replace",
        fail_moves_from_staging_to_formal,
    )
    with pytest.raises(ReferenceDataStorageError):
        write(
            store,
            (make_reference_session(date(2026, 1, 6)),),
            ingestion_id=ingestion_id,
        )

    staging = store.root / ".staging" / str(ingestion_id)
    assert not staging.exists()
    assert len(tuple(store.root.rglob("*.parquet"))) == 1


def _manifest(store: LocalTradingCalendarStore) -> tuple[Path, dict[str, Any]]:
    path = store.root / "manifest.json"
    return path, json.loads(path.read_text(encoding="utf-8"))


def _replace_partition_facts(
    store: LocalTradingCalendarStore, sessions: tuple[Any, ...]
) -> None:
    manifest_path, manifest = _manifest(store)
    entry = manifest["files"][0]
    parquet_path = store.root / entry["relative_path"]
    metadata = pq.ParquetFile(parquet_path).schema_arrow.metadata
    table = TradingSessionParquetCodec().sessions_to_table(sessions)
    pq.write_table(table.replace_schema_metadata(metadata), parquet_path)
    entry["record_count"] = len(sessions)
    entry["content_hash"] = compute_file_sha256(parquet_path)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")


def _replace_partition_metadata(
    store: LocalTradingCalendarStore, key: bytes, value: bytes
) -> None:
    manifest_path, manifest = _manifest(store)
    entry = manifest["files"][0]
    parquet_path = store.root / entry["relative_path"]
    table = pq.ParquetFile(parquet_path).read()
    metadata = dict(table.schema.metadata or {})
    metadata[key] = value
    pq.write_table(table.replace_schema_metadata(metadata), parquet_path)
    entry["content_hash"] = compute_file_sha256(parquet_path)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")


def test_validate_store_detects_hash_mismatch(tmp_path: Path) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    result = write(store, (make_reference_session(),))
    path = store.root / result.file_metadata[0].relative_path
    path.write_bytes(path.read_bytes() + b"tamper")

    validation = asyncio.run(store.validate_store())

    assert not validation.is_valid
    assert "hash mismatch" in validation.issues[0].lower()


def test_validate_store_detects_missing_file(tmp_path: Path) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    result = write(store, (make_reference_session(),))
    (store.root / result.file_metadata[0].relative_path).unlink()

    validation = asyncio.run(store.validate_store())

    assert not validation.is_valid
    assert "missing or unsafe" in validation.issues[0].lower()


def test_validate_store_detects_manifest_record_count_mismatch(tmp_path: Path) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    write(store, (make_reference_session(),))
    path, manifest = _manifest(store)
    manifest["files"][0]["record_count"] = 2
    path.write_text(json.dumps(manifest), encoding="utf-8")

    validation = asyncio.run(store.validate_store())

    assert not validation.is_valid
    assert "record count mismatch" in validation.issues[0].lower()


def test_unknown_schema_version_raises_explicit_error(tmp_path: Path) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    write(store, (make_reference_session(),))
    path, manifest = _manifest(store)
    manifest["files"][0]["schema_version"] = 999
    path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(UnsupportedSchemaVersionError):
        asyncio.run(store.get_sessions("TESTEX", date(2026, 1, 5)))


def test_validate_store_detects_duplicate_session_facts(tmp_path: Path) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    session = make_reference_session()
    write(store, (session,))
    _replace_partition_facts(store, (session, session))

    validation = asyncio.run(store.validate_store())

    assert not validation.is_valid
    assert "duplicate" in validation.issues[0].lower()


def test_validate_store_detects_overlapping_sessions(tmp_path: Path) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    original = make_reference_session(close_hour=12)
    write(store, (original,))
    overlap = make_reference_session(
        session_name="overlap", open_hour=11, close_hour=15
    )
    _replace_partition_facts(store, (original, overlap))

    validation = asyncio.run(store.validate_store())

    assert not validation.is_valid
    assert "overlapping" in validation.issues[0].lower()


def test_validate_store_detects_parquet_schema_metadata_mismatch(
    tmp_path: Path,
) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    write(store, (make_reference_session(),))
    _replace_partition_metadata(store, b"quantos_schema", b"wrong")

    validation = asyncio.run(store.validate_store())

    assert not validation.is_valid
    assert "metadata mismatch" in validation.issues[0].lower()


def test_validate_store_detects_invalid_manifest_json(tmp_path: Path) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    write(store, (make_reference_session(),))
    (store.root / "manifest.json").write_text("{not-json", encoding="utf-8")

    validation = asyncio.run(store.validate_store())

    assert not validation.is_valid
    assert "manifest json is invalid" in validation.issues[0].lower()


def test_manifest_path_escape_is_rejected(tmp_path: Path) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    write(store, (make_reference_session(),))
    path, manifest = _manifest(store)
    manifest["files"][0]["relative_path"] = "../../outside.parquet"
    path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ReferenceDataCorruptionError):
        asyncio.run(store.get_sessions("TESTEX", date(2026, 1, 5)))


def test_symbolic_link_reference_root_is_rejected(tmp_path: Path) -> None:
    datahub = tmp_path / "datahub"
    target = tmp_path / "outside"
    datahub.mkdir()
    target.mkdir()
    (datahub / "reference").symlink_to(target, target_is_directory=True)
    store = LocalTradingCalendarStore(datahub)

    with pytest.raises(ReferenceDataCorruptionError):
        write(store, (make_reference_session(),))


def test_invalid_or_empty_calendar_inputs_are_rejected(tmp_path: Path) -> None:
    store = LocalTradingCalendarStore(tmp_path)
    with pytest.raises(DataValidationError):
        write(store, ())
    with pytest.raises(DataValidationError):
        write(store, (make_reference_session(),), source="  ")
    with pytest.raises(DataValidationError):
        asyncio.run(store.get_calendar("TESTEX", date(2026, 2, 1), date(2026, 1, 1)))
