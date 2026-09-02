"""Strict and precise conversion from Raw Bar records to domain Bars."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from quantos.core.enums import Timeframe
from quantos.data.ingestion import NormalizationIssueType, RawBarRecord
from quantos.data.normalization import BarNormalizer
from tests.unit.data.ingestion_factories import INGESTION_TIME, make_raw_bar


def test_normalizes_mixed_explicit_raw_formats() -> None:
    raw = make_raw_bar(
        symbol="  TEST_A  ",
        exchange=" testex ",
        timestamp="2026-03-01T08:00:00+08:00",
        open_price=Decimal("10.10"),
        high=11,
        low="9.90",
        close="10.300",
        volume=1000,
        timeframe="1d",
    )

    result = BarNormalizer().normalize((raw,))
    bar = result.normalized[0]

    assert result.rejected == ()
    assert bar.symbol == "TEST_A"
    assert bar.exchange == "TESTEX"
    assert bar.timestamp == datetime(2026, 3, 1, tzinfo=timezone.utc)
    assert bar.close == Decimal("10.300")
    assert bar.timeframe is Timeframe.ONE_DAY


def test_numeric_string_converts_directly_without_float_precision_loss() -> None:
    exact = "10.1234567890123456789012345678"
    result = BarNormalizer().normalize(
        (
            make_raw_bar(
                open_price=exact,
                high="11.9999999999999999999999999999",
                low="9.0000000000000000000000000001",
                close=exact,
            ),
        )
    )

    assert result.normalized[0].open == Decimal(exact)
    assert result.normalized[0].close == Decimal(exact)


@pytest.mark.parametrize("value", (True, False, 10.5))
def test_raw_model_rejects_bool_and_float_numeric_coercion(
    value: bool | float,
) -> None:
    payload = make_raw_bar().model_dump()
    payload["raw_open"] = value

    with pytest.raises(ValidationError):
        RawBarRecord.model_validate(payload)


@pytest.mark.parametrize(
    ("timestamp", "issue_type"),
    (
        (INGESTION_TIME.replace(tzinfo=None), NormalizationIssueType.INVALID_TIMESTAMP),
        ("2026-03-01T00:00:00", NormalizationIssueType.INVALID_TIMESTAMP),
        ("not-a-time", NormalizationIssueType.INVALID_TIMESTAMP),
    ),
)
def test_rejects_naive_or_invalid_timestamp(
    timestamp: datetime | str,
    issue_type: NormalizationIssueType,
) -> None:
    result = BarNormalizer().normalize((make_raw_bar(timestamp=timestamp),))

    assert result.normalized == ()
    assert result.rejected[0].issue_type is issue_type


@pytest.mark.parametrize(
    ("field", "value", "issue_type"),
    (
        ("raw_symbol", "   ", NormalizationIssueType.INVALID_SYMBOL),
        ("raw_exchange", "", NormalizationIssueType.INVALID_EXCHANGE),
        ("raw_open", "", NormalizationIssueType.INVALID_NUMBER),
        ("raw_open", "not-number", NormalizationIssueType.INVALID_NUMBER),
        ("raw_open", "NaN", NormalizationIssueType.INVALID_NUMBER),
        ("raw_timeframe", "5m", NormalizationIssueType.INVALID_TIMEFRAME),
    ),
)
def test_rejects_invalid_raw_fields(
    field: str,
    value: str,
    issue_type: NormalizationIssueType,
) -> None:
    record = make_raw_bar().model_copy(update={field: value})

    result = BarNormalizer().normalize((record,))

    assert result.normalized == ()
    assert result.rejected[0].issue_type is issue_type
    assert "not-number" not in result.rejected[0].message


def test_rejects_invalid_ohlc_without_exposing_full_record() -> None:
    raw = make_raw_bar(high="9", low="10", close="9.5")

    result = BarNormalizer().normalize((raw,))

    assert result.normalized == ()
    assert result.rejected[0].issue_type is NormalizationIssueType.INVALID_NUMBER
    assert "synthetic-test-data" not in result.rejected[0].message


def test_batch_maps_normalized_records_to_original_indices() -> None:
    records = (
        make_raw_bar(symbol=""),
        make_raw_bar(symbol="TEST_A"),
        make_raw_bar(symbol="TEST_B", timestamp=INGESTION_TIME + timedelta(days=1)),
    )

    result = BarNormalizer().normalize(records)

    assert result.normalized_indices == (1, 2)
    assert result.rejected[0].record_index == 0
