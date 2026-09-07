"""Real DuckDB reads and fail-safe local-store validation tests."""

import asyncio
from datetime import timedelta
from pathlib import Path

from quantos.core.enums import Timeframe
from quantos.data import HistoricalBarsRequest
from quantos.data.storage import LocalBarStore
from tests.unit.data.factories import BASE_TIME, make_bar


def seed_store(root: Path) -> LocalBarStore:
    store = LocalBarStore(root)
    bars = (
        make_bar(symbol="BBB", timestamp=BASE_TIME),
        make_bar(symbol="AAA", timestamp=BASE_TIME),
        make_bar(symbol="AAA", timestamp=BASE_TIME + timedelta(days=1)),
        make_bar(symbol="AAA", timestamp=BASE_TIME + timedelta(days=2)),
    )
    asyncio.run(store.write_bars(bars, source="synthetic-test-data"))
    return store


def request(
    *, symbols: tuple[str, ...] = ("AAA", "BBB"), limit: int | None = None
) -> HistoricalBarsRequest:
    return HistoricalBarsRequest(
        symbols=symbols,
        exchange="XTEST",
        start=BASE_TIME,
        end=BASE_TIME + timedelta(days=2),
        timeframe=Timeframe.ONE_DAY,
        limit=limit,
    )


def test_duckdb_query_filters_left_closed_right_open(tmp_path: Path) -> None:
    bars = asyncio.run(seed_store(tmp_path).read_bars(request()))
    assert [(bar.symbol, bar.timestamp) for bar in bars] == [
        ("AAA", BASE_TIME),
        ("AAA", BASE_TIME + timedelta(days=1)),
        ("BBB", BASE_TIME),
    ]


def test_symbol_filter_empty_result_and_deterministic_order(tmp_path: Path) -> None:
    store = seed_store(tmp_path)
    aaa = asyncio.run(store.read_bars(request(symbols=("AAA",))))
    missing = asyncio.run(store.read_bars(request(symbols=("MISSING",))))
    repeated = asyncio.run(store.read_bars(request(symbols=("AAA",))))

    assert tuple(bar.symbol for bar in aaa) == ("AAA", "AAA")
    assert missing == ()
    assert repeated == aaa


def test_limit_applies_to_entire_result(tmp_path: Path) -> None:
    bars = asyncio.run(seed_store(tmp_path).read_bars(request(limit=2)))
    assert len(bars) == 2
    assert tuple(bar.symbol for bar in bars) == ("AAA", "AAA")


def test_parameter_binding_handles_malicious_symbol(tmp_path: Path) -> None:
    store = seed_store(tmp_path)
    malicious = "AAA'; DROP TABLE bars; --"
    first = asyncio.run(store.read_bars(request(symbols=(malicious,))))
    second = asyncio.run(store.read_bars(request(symbols=("AAA",))))

    assert first == ()
    assert len(second) == 2


def test_validate_store_success(tmp_path: Path) -> None:
    report = asyncio.run(seed_store(tmp_path).validate_store())
    assert report.is_valid is True
    assert report.files_checked == 1
    assert report.records_checked == 4


def test_validate_store_detects_modified_file_bytes(tmp_path: Path) -> None:
    store = seed_store(tmp_path)
    entry = asyncio.run(store.list_files())[0]
    path = tmp_path / entry.relative_path
    path.write_bytes(path.read_bytes() + b"changed")

    report = asyncio.run(store.validate_store())
    assert report.is_valid is False
    assert any("hash mismatch" in issue.lower() for issue in report.issues)


def test_validate_store_detects_missing_file(tmp_path: Path) -> None:
    store = seed_store(tmp_path)
    entry = asyncio.run(store.list_files())[0]
    (tmp_path / entry.relative_path).unlink()

    report = asyncio.run(store.validate_store())
    assert report.is_valid is False
    assert any("missing" in issue.lower() for issue in report.issues)


def test_validate_store_requires_manifest(tmp_path: Path) -> None:
    report = asyncio.run(LocalBarStore(tmp_path).validate_store())
    assert report.is_valid is False
    assert report.issues == ("manifest is missing",)


def test_tmp_path_store_does_not_pollute_project_parquet_directory(
    tmp_path: Path,
) -> None:
    actual_root = Path("data/parquet")
    before = tuple(
        sorted(path.relative_to(actual_root) for path in actual_root.rglob("*"))
    )

    seed_store(tmp_path)

    after = tuple(
        sorted(path.relative_to(actual_root) for path in actual_root.rglob("*"))
    )
    assert after == before
    assert (tmp_path / "manifest.json").is_file()
    assert tuple(tmp_path.rglob("*.parquet"))
