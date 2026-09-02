"""End-to-end synthetic Raw-to-Parquet ingestion using real DuckDB reads."""

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from quantos.core.enums import DataSourceType, Timeframe
from quantos.data import HistoricalBarsRequest
from quantos.data.adapters import DataSourceAdapter, MemoryBarAdapter
from quantos.data.contracts import DataSourceInfo
from quantos.data.exceptions import DuplicateIngestionError
from quantos.data.ingestion import (
    IngestionPolicy,
    IngestionRequest,
    IngestionResult,
    IngestionService,
    IngestionStatus,
    NormalizationIssueType,
    RawBarRecord,
)
from quantos.data.storage import LocalBarStore
from tests.unit.data.ingestion_factories import (
    INGESTION_TIME,
    SYNTHETIC_SOURCE,
    TEST_EXCHANGE,
    make_ingestion_request,
    make_raw_bar,
)


class UnfilteredAdapter(DataSourceAdapter):
    """Deliberately violates fetch filtering to test service defenses."""

    def __init__(
        self,
        records: tuple[RawBarRecord, ...] = (),
        error: Exception | None = None,
    ) -> None:
        self._records = records
        self._error = error

    @property
    def adapter_name(self) -> str:
        return "unfiltered-test-adapter"

    @property
    def source_info(self) -> DataSourceInfo:
        return DataSourceInfo(
            provider_name=self.adapter_name,
            source_type=DataSourceType.MEMORY,
            version="1.0.0",
        )

    async def fetch_bars(self, request: IngestionRequest) -> tuple[RawBarRecord, ...]:
        del request
        if self._error is not None:
            raise self._error
        return self._records


def run_ingestion(
    root: Path,
    records: tuple[RawBarRecord, ...],
    request: IngestionRequest | None = None,
) -> tuple[LocalBarStore, IngestionResult]:
    store = LocalBarStore(root)
    result = asyncio.run(
        IngestionService(adapter=MemoryBarAdapter(records), store=store).ingest(
            request or make_ingestion_request()
        )
    )
    return store, result


def test_success_writes_real_parquet_manifest_and_duckdb_read(tmp_path: Path) -> None:
    records = (
        make_raw_bar(),
        make_raw_bar(
            symbol="TEST_B",
            timestamp=INGESTION_TIME + timedelta(days=1),
            close="10.40",
        ),
    )
    request = make_ingestion_request()
    store, result = run_ingestion(tmp_path, records, request)

    assert not isinstance(result, bool)
    assert result.status is IngestionStatus.SUCCEEDED
    assert result.written_records == 2
    read = asyncio.run(
        store.read_bars(
            HistoricalBarsRequest(
                symbols=("TEST_A", "TEST_B"),
                exchange=TEST_EXCHANGE,
                start=request.start,
                end=request.end,
                timeframe=Timeframe.ONE_DAY,
            )
        )
    )
    assert tuple(bar.symbol for bar in read) == ("TEST_A", "TEST_B")
    assert len(tuple(tmp_path.rglob("*.parquet"))) == 1


@pytest.mark.parametrize(
    ("first", "second"),
    (
        (
            datetime(2026, 3, 31, tzinfo=timezone.utc),
            datetime(2026, 4, 1, tzinfo=timezone.utc),
        ),
        (
            datetime(2025, 12, 31, tzinfo=timezone.utc),
            datetime(2026, 1, 1, tzinfo=timezone.utc),
        ),
    ),
)
def test_cross_month_and_cross_year_ingestion_commits_all_partitions(
    tmp_path: Path,
    first: datetime,
    second: datetime,
) -> None:
    request = IngestionRequest(
        source=SYNTHETIC_SOURCE,
        exchange=TEST_EXCHANGE,
        timeframe=Timeframe.ONE_DAY,
        start=first - timedelta(days=1),
        end=second + timedelta(days=1),
        requested_symbols=("TEST_A",),
    )
    store, result = run_ingestion(
        tmp_path,
        (
            make_raw_bar(timestamp=first),
            make_raw_bar(timestamp=second, close="10.40"),
        ),
        request,
    )

    assert result.status is IngestionStatus.SUCCEEDED
    assert result.files_written == 2
    assert len(asyncio.run(store.list_files())) == 2


def test_strict_normalization_error_commits_nothing(tmp_path: Path) -> None:
    _, result = run_ingestion(
        tmp_path,
        (make_raw_bar(), make_raw_bar(symbol="")),
    )

    assert result.status is IngestionStatus.FAILED
    assert result.written_records == 0
    assert result.rejected_records == 1
    assert not tuple(tmp_path.rglob("*.parquet"))
    assert not (tmp_path / "manifest.json").exists()


def test_partial_mode_writes_only_valid_records(tmp_path: Path) -> None:
    request = make_ingestion_request(policy=IngestionPolicy.ALLOW_PARTIAL)
    store, result = run_ingestion(
        tmp_path,
        (make_raw_bar(), make_raw_bar(symbol="")),
        request,
    )

    assert result.status is IngestionStatus.PARTIAL
    assert result.written_records == 1
    assert result.rejected_records == 1
    assert len(asyncio.run(store.list_files())) == 1


def test_duplicate_ingestion_id_raises_even_for_same_data(tmp_path: Path) -> None:
    request = make_ingestion_request()
    store = LocalBarStore(tmp_path)
    service = IngestionService(adapter=MemoryBarAdapter((make_raw_bar(),)), store=store)
    asyncio.run(service.ingest(request))

    with pytest.raises(DuplicateIngestionError):
        asyncio.run(service.ingest(request))


def test_same_data_with_new_ingestion_id_succeeds_as_skipped(tmp_path: Path) -> None:
    store = LocalBarStore(tmp_path)
    first = asyncio.run(
        IngestionService(
            adapter=MemoryBarAdapter((make_raw_bar(),)), store=store
        ).ingest(make_ingestion_request())
    )
    second = asyncio.run(
        IngestionService(
            adapter=MemoryBarAdapter((make_raw_bar(),)), store=store
        ).ingest(make_ingestion_request())
    )

    assert first.written_records == 1
    assert second.status is IngestionStatus.SUCCEEDED
    assert second.written_records == 0
    assert second.skipped_records == 1


def test_ingestion_id_reaches_result_manifest_and_lineage(tmp_path: Path) -> None:
    request = make_ingestion_request()
    store, result = run_ingestion(tmp_path, (make_raw_bar(),), request)
    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    file_entry = manifest["files"][0]
    receipt = manifest["completed_ingestions"][0]

    assert result.ingestion_id == request.ingestion_id
    assert file_entry["ingestion_id"] == str(request.ingestion_id)
    assert receipt["ingestion_id"] == str(request.ingestion_id)
    assert asyncio.run(store.list_files())[0].ingestion_id == request.ingestion_id

    assert file_entry["source"] == request.source
    assert receipt["source"] == request.source


def test_zero_data_succeeds_and_completion_is_duplicate_protected(
    tmp_path: Path,
) -> None:
    request = make_ingestion_request()
    store = LocalBarStore(tmp_path)
    service = IngestionService(adapter=MemoryBarAdapter(()), store=store)

    result = asyncio.run(service.ingest(request))

    assert result.status is IngestionStatus.SUCCEEDED
    assert result.received_records == result.written_records == 0
    assert json.loads((tmp_path / "manifest.json").read_text())["files"] == []
    with pytest.raises(DuplicateIngestionError):
        asyncio.run(service.ingest(request))


def test_adapter_error_returns_failed_without_leaking_message(tmp_path: Path) -> None:
    secret_message = "token=must-not-leak"
    service = IngestionService(
        adapter=UnfilteredAdapter(error=RuntimeError(secret_message)),
        store=LocalBarStore(tmp_path),
    )

    result = asyncio.run(service.ingest(make_ingestion_request()))

    assert result.status is IngestionStatus.FAILED
    assert result.issues[0].issue_type is NormalizationIssueType.ADAPTER_ERROR
    assert secret_message not in result.issues[0].message
    assert not tuple(tmp_path.rglob("*.parquet"))


@pytest.mark.parametrize(
    ("record", "issue_type"),
    (
        (
            make_raw_bar(timestamp=INGESTION_TIME - timedelta(days=2)),
            NormalizationIssueType.OUT_OF_RANGE,
        ),
        (make_raw_bar(exchange="OTHER"), NormalizationIssueType.WRONG_EXCHANGE),
        (
            make_raw_bar(timeframe=Timeframe.ONE_MINUTE),
            NormalizationIssueType.WRONG_TIMEFRAME,
        ),
        (make_raw_bar(symbol="EXTRA"), NormalizationIssueType.UNEXPECTED_SYMBOL),
        (
            make_raw_bar(source="other-source"),
            NormalizationIssueType.SOURCE_MISMATCH,
        ),
    ),
)
def test_service_defensively_rejects_adapter_contract_violations(
    tmp_path: Path,
    record: RawBarRecord,
    issue_type: NormalizationIssueType,
) -> None:
    result = asyncio.run(
        IngestionService(
            adapter=UnfilteredAdapter((record,)), store=LocalBarStore(tmp_path)
        ).ingest(make_ingestion_request())
    )

    assert result.status is IngestionStatus.FAILED
    assert result.issues[0].issue_type is issue_type
    assert not tuple(tmp_path.rglob("*.parquet"))


def test_quality_gate_rejects_duplicate_batch_in_strict_mode(tmp_path: Path) -> None:
    duplicate = make_raw_bar()
    result = asyncio.run(
        IngestionService(
            adapter=UnfilteredAdapter((duplicate, duplicate)),
            store=LocalBarStore(tmp_path),
        ).ingest(make_ingestion_request())
    )

    assert result.status is IngestionStatus.FAILED
    assert result.issues[0].issue_type is NormalizationIssueType.DATA_QUALITY
    assert not tuple(tmp_path.rglob("*.parquet"))


def test_partial_quality_gate_rejects_duplicate_and_writes_one(tmp_path: Path) -> None:
    duplicate = make_raw_bar()
    result = asyncio.run(
        IngestionService(
            adapter=UnfilteredAdapter((duplicate, duplicate)),
            store=LocalBarStore(tmp_path),
        ).ingest(make_ingestion_request(policy=IngestionPolicy.ALLOW_PARTIAL))
    )

    assert result.status is IngestionStatus.PARTIAL
    assert result.written_records == 1
    assert result.rejected_records == 1


def test_storage_conflict_is_fatal_and_preserves_existing_data(tmp_path: Path) -> None:
    store = LocalBarStore(tmp_path)
    asyncio.run(
        IngestionService(
            adapter=MemoryBarAdapter((make_raw_bar(close="10.30"),)), store=store
        ).ingest(make_ingestion_request())
    )
    result = asyncio.run(
        IngestionService(
            adapter=MemoryBarAdapter((make_raw_bar(close="10.40"),)), store=store
        ).ingest(make_ingestion_request())
    )

    assert result.status is IngestionStatus.FAILED
    assert result.issues[-1].issue_type is NormalizationIssueType.STORAGE_ERROR
    assert len(asyncio.run(store.list_files())) == 1
