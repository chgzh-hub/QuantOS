"""Dataset-level Instrument and Trading Calendar quality tests."""

from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

from quantos.core.enums import DataQualityIssueType
from quantos.data.calendar import TradingSession
from quantos.data.quality import InstrumentQualityValidator
from quantos.data.reference import TradingCalendarQualityValidator
from tests.unit.data.reference_helpers import (
    make_reference_instrument,
    make_reference_session,
)


def issue_types(report: object) -> set[DataQualityIssueType]:
    return {issue.issue_type for issue in report.issues}  # type: ignore[attr-defined]


def test_instrument_quality_detects_duplicate_identity_and_uuid_rebinding() -> None:
    shared_id = uuid4()
    first = make_reference_instrument(instrument_id=shared_id)
    duplicate_identity = make_reference_instrument()
    rebound_id = make_reference_instrument(symbol="TEST_B", instrument_id=shared_id)

    report = InstrumentQualityValidator().validate_instruments(
        (first, duplicate_identity, rebound_id)
    )

    assert not report.is_valid
    assert DataQualityIssueType.DUPLICATE_DATA in issue_types(report)


def test_instrument_quality_defensively_detects_invalid_lifecycle_and_sizes() -> None:
    invalid = make_reference_instrument().model_copy(
        update={
            "listing_date": date(2026, 2, 1),
            "delisting_date": date(2026, 1, 1),
            "lot_size": Decimal("0"),
            "tick_size": Decimal("0"),
        }
    )

    report = InstrumentQualityValidator().validate_instruments((invalid,))

    assert not report.is_valid
    assert DataQualityIssueType.OUT_OF_RANGE in issue_types(report)
    assert DataQualityIssueType.INVALID_VOLUME in issue_types(report)
    assert DataQualityIssueType.INVALID_PRICE in issue_types(report)


def test_calendar_quality_detects_duplicate_and_uuid_rebinding() -> None:
    shared_id = uuid4()
    first = make_reference_session(session_id=shared_id)
    duplicate = first.model_copy()
    rebound = make_reference_session(
        trading_date=date(2026, 1, 6), session_id=shared_id
    )

    report = TradingCalendarQualityValidator().validate_sessions(
        (first, duplicate, rebound)
    )

    assert not report.is_valid
    assert DataQualityIssueType.DUPLICATE_DATA in issue_types(report)


def test_calendar_quality_detects_named_conflict_and_overlap() -> None:
    regular = make_reference_session(close_hour=12)
    conflicting_name = make_reference_session(open_hour=10, close_hour=11)
    afternoon = make_reference_session(
        session_name="afternoon", open_hour=11, close_hour=15
    )

    report = TradingCalendarQualityValidator().validate_sessions(
        (regular, conflicting_name, afternoon)
    )

    assert not report.is_valid
    assert DataQualityIssueType.DUPLICATE_DATA in issue_types(report)
    assert DataQualityIssueType.OVERLAPPING_SESSION in issue_types(report)


def test_adjacent_multi_sessions_are_valid() -> None:
    morning = make_reference_session(session_name="morning", open_hour=9, close_hour=12)
    afternoon = make_reference_session(
        session_name="afternoon", open_hour=12, close_hour=15
    )

    report = TradingCalendarQualityValidator().validate_sessions(
        (morning, afternoon), expected_exchange="testex"
    )

    assert report.is_valid


def test_calendar_quality_defensively_rejects_naive_or_reversed_times() -> None:
    invalid = TradingSession.model_construct(
        session_id=uuid4(),
        session_name="regular",
        exchange="TESTEX",
        trading_date=date(2026, 1, 5),
        open_time=datetime(2026, 1, 5, 15),
        close_time=datetime(2026, 1, 5, 9),
    )

    report = TradingCalendarQualityValidator().validate_sessions((invalid,))

    assert not report.is_valid
    assert DataQualityIssueType.INVALID_TIMESTAMP in issue_types(report)


def test_calendar_quality_does_not_compare_utc_date_to_trading_date() -> None:
    session = make_reference_session(open_hour=0, close_hour=1)

    report = TradingCalendarQualityValidator().validate_sessions((session,))

    assert session.open_time.date() == date(2026, 1, 4)
    assert report.is_valid
