"""Dataset-level tests for Bar and Instrument quality validation."""

from datetime import date, datetime, timedelta
from decimal import Decimal

from quantos.core.enums import DataQualityIssueType, Timeframe
from quantos.core.models import Bar, Instrument
from quantos.data import BarQualityValidator, InstrumentQualityValidator
from tests.unit.data.factories import (
    BASE_TIME,
    make_bar,
    make_instrument,
    make_session,
)


def issue_types(report_issues: tuple[object, ...]) -> set[object]:
    return {getattr(issue, "issue_type") for issue in report_issues}


def test_normal_bars_have_no_errors_and_counts_are_correct() -> None:
    bars = (
        make_bar(timestamp=BASE_TIME),
        make_bar(timestamp=BASE_TIME + timedelta(days=1)),
    )

    report = BarQualityValidator().validate_bars(bars)

    assert report.total_records == 2
    assert report.valid_records == 2
    assert report.issues == ()
    assert report.is_valid is True
    assert report.checked_at.tzinfo is not None


def test_duplicate_bar_marks_both_duplicate_records_invalid() -> None:
    bar = make_bar()

    report = BarQualityValidator().validate_bars((bar, bar))

    assert DataQualityIssueType.DUPLICATE_DATA in issue_types(report.issues)
    assert report.total_records == 2
    assert report.valid_records == 0
    assert report.is_valid is False


def test_non_monotonic_time_is_detected_in_original_input_order() -> None:
    bars = (
        make_bar(timestamp=BASE_TIME + timedelta(days=1)),
        make_bar(timestamp=BASE_TIME),
    )

    report = BarQualityValidator().validate_bars(bars)

    assert DataQualityIssueType.NON_MONOTONIC_TIME in issue_types(report.issues)
    assert report.valid_records == 1


def test_multiple_symbols_and_timeframes_are_independent_series() -> None:
    bars = (
        make_bar(symbol="AAA", timeframe=Timeframe.ONE_DAY),
        make_bar(symbol="BBB", timeframe=Timeframe.ONE_DAY),
        make_bar(symbol="AAA", timeframe=Timeframe.ONE_HOUR),
    )

    report = BarQualityValidator().validate_bars(bars)

    assert report.is_valid is True
    assert report.valid_records == 3


def test_missing_daily_data_requires_explicit_expected_sessions() -> None:
    bar = make_bar(timestamp=BASE_TIME)
    sessions = (
        make_session(date(2026, 1, 5)),
        make_session(date(2026, 1, 6)),
    )

    without_expectation = BarQualityValidator().validate_bars((bar,))
    with_expectation = BarQualityValidator().validate_bars(
        (bar,), expected_sessions=sessions
    )

    assert DataQualityIssueType.MISSING_DATA not in issue_types(
        without_expectation.issues
    )
    assert DataQualityIssueType.MISSING_DATA in issue_types(with_expectation.issues)
    assert without_expectation.is_valid is True
    assert with_expectation.is_valid is False
    assert with_expectation.valid_records == 1


def test_defensive_bar_checks_report_timestamp_price_volume_and_symbol() -> None:
    invalid = Bar.model_construct(
        symbol="",
        exchange="XTEST",
        timestamp=datetime(2026, 1, 5),
        open=Decimal("-1"),
        high=Decimal("1"),
        low=Decimal("2"),
        close=Decimal("3"),
        volume=Decimal("-1"),
        timeframe=Timeframe.ONE_DAY,
    )

    report = BarQualityValidator().validate_bars((invalid,))

    assert issue_types(report.issues) >= {
        DataQualityIssueType.UNKNOWN_INSTRUMENT,
        DataQualityIssueType.INVALID_TIMESTAMP,
        DataQualityIssueType.INVALID_PRICE,
        DataQualityIssueType.INVALID_VOLUME,
    }
    assert report.total_records == 1
    assert report.valid_records == 0


def test_instrument_quality_detects_duplicates_and_invalid_sizes() -> None:
    first = make_instrument()
    duplicate = first.model_copy(update={"instrument_id": first.instrument_id})
    invalid = Instrument.model_construct(
        **{
            **make_instrument("BBB").model_dump(),
            "lot_size": Decimal("0"),
            "tick_size": Decimal("-0.01"),
        }
    )

    report = InstrumentQualityValidator().validate_instruments(
        (first, duplicate, invalid)
    )

    assert issue_types(report.issues) >= {
        DataQualityIssueType.DUPLICATE_DATA,
        DataQualityIssueType.INVALID_VOLUME,
        DataQualityIssueType.INVALID_PRICE,
    }
    assert report.total_records == 3
    assert report.valid_records == 0
    assert report.is_valid is False
