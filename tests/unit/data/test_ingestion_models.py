"""Immutable ingestion request, result, and raw-record contracts."""

from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError

from quantos.data.ingestion import (
    IngestionPolicy,
    IngestionRequest,
    IngestionResult,
    IngestionStatus,
)
from tests.unit.data.ingestion_factories import (
    INGESTION_TIME,
    SYNTHETIC_SOURCE,
    make_ingestion_request,
    make_raw_bar,
)


def test_request_defaults_to_strict_and_normalizes_exchange() -> None:
    request = make_ingestion_request()
    payload = request.model_dump()
    payload["exchange"] = " testex "
    normalized = IngestionRequest.model_validate(payload)

    assert request.policy is IngestionPolicy.STRICT
    assert normalized.exchange == "TESTEX"


@pytest.mark.parametrize(
    ("start", "end"),
    (
        (datetime(2026, 1, 1), INGESTION_TIME),
        (INGESTION_TIME, datetime(2026, 4, 1)),
        (INGESTION_TIME, INGESTION_TIME),
    ),
)
def test_request_rejects_naive_or_invalid_range(start: datetime, end: datetime) -> None:
    payload = make_ingestion_request().model_dump()
    payload.update({"start": start, "end": end})

    with pytest.raises(ValidationError):
        IngestionRequest.model_validate(payload)


def test_raw_record_and_request_are_frozen() -> None:
    raw = make_raw_bar()
    request = make_ingestion_request()

    with pytest.raises(ValidationError):
        raw.raw_symbol = "CHANGED"
    with pytest.raises(ValidationError):
        request.source = "changed"


def test_terminal_result_rejects_running_status() -> None:
    request = make_ingestion_request()
    with pytest.raises(ValidationError):
        IngestionResult(
            ingestion_id=request.ingestion_id,
            status=IngestionStatus.RUNNING,
            source=SYNTHETIC_SOURCE,
            received_records=0,
            normalized_records=0,
            rejected_records=0,
            written_records=0,
            skipped_records=0,
            files_written=0,
            started_at=INGESTION_TIME,
            finished_at=INGESTION_TIME + timedelta(seconds=1),
        )
