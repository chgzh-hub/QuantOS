"""Precise Arrow/Parquet codec tests."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pytest

from quantos.core.enums import Timeframe
from quantos.core.models import Bar
from quantos.data import UnsupportedSchemaVersionError
from quantos.data.storage import BarParquetCodec, compute_file_sha256


def precise_bar(value: Decimal, timestamp: datetime | None = None) -> Bar:
    return Bar(
        symbol="PRECISE",
        exchange="XTEST",
        timestamp=timestamp or datetime(2026, 1, 1, tzinfo=timezone.utc),
        timeframe=Timeframe.ONE_DAY,
        open=value,
        high=value,
        low=value,
        close=value,
        volume=value,
    )


def test_bar_arrow_round_trip() -> None:
    codec = BarParquetCodec()
    original = precise_bar(Decimal("0.1"))
    table = codec.bars_to_table((original,))
    assert table.schema == codec.schema
    assert codec.table_to_bars(table) == (original,)


@pytest.mark.parametrize(
    "value",
    (
        Decimal("0.1"),
        Decimal("123.456789012345678"),
        Decimal("0.000000000000000001"),
    ),
)
def test_decimal_real_parquet_round_trip(
    value: Decimal, tmp_path: Path
) -> None:
    codec = BarParquetCodec()
    path = tmp_path / "round-trip.parquet"
    pq.write_table(codec.bars_to_table((precise_bar(value),)), path)
    restored = codec.table_to_bars(pq.ParquetFile(path).read())[0]
    assert (restored.open, restored.close, restored.volume) == (value,) * 3


def test_non_utc_timezone_round_trip(tmp_path: Path) -> None:
    codec = BarParquetCodec()
    input_time = datetime(
        2026, 1, 1, 8, 30, tzinfo=timezone(timedelta(hours=8))
    )
    path = tmp_path / "timezone.parquet"
    pq.write_table(codec.bars_to_table((precise_bar(Decimal("1"), input_time),)), path)
    restored = codec.table_to_bars(pq.ParquetFile(path).read())[0]
    assert restored.timestamp == input_time.astimezone(timezone.utc)
    assert restored.timestamp.tzinfo is timezone.utc


def test_enum_and_schema_metadata_are_stable() -> None:
    codec = BarParquetCodec()
    table = codec.bars_to_table((precise_bar(Decimal("1")),))
    assert table.column("timeframe").to_pylist() == ["1d"]
    assert table.schema.metadata is not None
    assert table.schema.metadata[b"quantos_schema"] == b"bars"
    assert table.schema.metadata[b"schema_version"] == b"1"


def test_unsupported_schema_version_is_rejected() -> None:
    codec = BarParquetCodec()
    table = codec.bars_to_table((precise_bar(Decimal("1")),))
    metadata = dict(table.schema.metadata or {})
    metadata[b"schema_version"] = b"999"
    with pytest.raises(UnsupportedSchemaVersionError):
        codec.table_to_bars(table.replace_schema_metadata(metadata))


def test_content_hash_detects_change(tmp_path: Path) -> None:
    path = tmp_path / "content.bin"
    path.write_bytes(b"first")
    first = compute_file_sha256(path)
    assert compute_file_sha256(path) == first
    path.write_bytes(b"second")
    assert compute_file_sha256(path) != first
