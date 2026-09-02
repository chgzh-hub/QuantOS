"""Fail-safe manifest, schema-version, and partition corruption tests."""

import asyncio
from datetime import timedelta
from pathlib import Path

import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pytest

from quantos.core.enums import Timeframe
from quantos.data import HistoricalBarsRequest, UnsupportedSchemaVersionError
from quantos.data.storage import LocalBarStore, compute_file_sha256
from quantos.data.storage.models import ManifestDocument
from tests.unit.data.factories import BASE_TIME, make_bar


def seeded(root: Path) -> LocalBarStore:
    store = LocalBarStore(root)
    asyncio.run(
        store.write_bars((make_bar(),), source="synthetic-test-data")
    )
    return store


def save_manifest(root: Path, manifest: ManifestDocument) -> None:
    (root / "manifest.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )


def test_partition_content_mismatch_is_detected(tmp_path: Path) -> None:
    store = seeded(tmp_path)
    entry = asyncio.run(store.list_files())[0]
    changed = entry.model_copy(update={"partition_month": 2})
    save_manifest(tmp_path, ManifestDocument(files=(changed,)))

    report = asyncio.run(store.validate_store())
    assert report.is_valid is False
    assert any("mismatch" in issue.lower() for issue in report.issues)


def test_record_count_mismatch_is_detected(tmp_path: Path) -> None:
    store = seeded(tmp_path)
    entry = asyncio.run(store.list_files())[0]
    changed = entry.model_copy(update={"record_count": 2})
    save_manifest(tmp_path, ManifestDocument(files=(changed,)))

    report = asyncio.run(store.validate_store())
    assert report.is_valid is False
    assert any("record count mismatch" in issue.lower() for issue in report.issues)


def test_parquet_metadata_schema_version_999_is_rejected(tmp_path: Path) -> None:
    store = seeded(tmp_path)
    entry = asyncio.run(store.list_files())[0]
    path = tmp_path / entry.relative_path
    table = pq.ParquetFile(path).read()
    metadata = dict(table.schema.metadata or {})
    metadata[b"schema_version"] = b"999"
    pq.write_table(table.replace_schema_metadata(metadata), path)
    changed = entry.model_copy(update={"content_hash": compute_file_sha256(path)})
    save_manifest(tmp_path, ManifestDocument(files=(changed,)))
    request = HistoricalBarsRequest(
        symbols=("AAA",),
        start=BASE_TIME - timedelta(days=1),
        end=BASE_TIME + timedelta(days=1),
        timeframe=Timeframe.ONE_DAY,
    )

    with pytest.raises(UnsupportedSchemaVersionError):
        asyncio.run(store.read_bars(request))


def test_invalid_manifest_json_is_reported(tmp_path: Path) -> None:
    store = seeded(tmp_path)
    (tmp_path / "manifest.json").write_text("{not-json", encoding="utf-8")

    report = asyncio.run(store.validate_store())
    assert report.is_valid is False
    assert any("manifest json is invalid" in issue.lower() for issue in report.issues)
