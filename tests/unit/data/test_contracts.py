"""Validation, serialization, and immutability tests for data contracts."""

import inspect
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from quantos.core.enums import (
    AdjustmentType,
    DataQualityIssueType,
    DataQualitySeverity,
    DataSourceType,
    Timeframe,
)
from quantos.data import (
    BarsResult,
    DataProvider,
    DataQualityIssue,
    DataQualityReport,
    DataSourceInfo,
    HistoricalBarsRequest,
    LatestTickRequest,
    TradingCalendarRequest,
    TradingSession,
)
from tests.unit.data.factories import (
    BASE_TIME,
    make_bar,
    make_instrument,
    make_session,
    make_tick,
)


def test_historical_bars_request_validates_and_normalizes_input() -> None:
    local_start = datetime(2026, 1, 5, 8, tzinfo=timezone(timedelta(hours=8)))
    request = HistoricalBarsRequest(
        symbols=(" AAA ", "BBB"),
        exchange=" xtest ",
        start=local_start,
        end=local_start + timedelta(days=1),
        timeframe=Timeframe.ONE_DAY,
        adjustment=AdjustmentType.FORWARD,
        limit=10,
    )

    assert request.symbols == ("AAA", "BBB")
    assert request.exchange == "XTEST"
    assert request.start == BASE_TIME
    assert request.start.tzinfo is timezone.utc

    invalid_inputs: tuple[dict[str, object], ...] = (
        {"symbols": ()},
        {"symbols": (" ",)},
        {"start": datetime(2026, 1, 5), "end": datetime(2026, 1, 6)},
        {"start": BASE_TIME, "end": BASE_TIME},
        {"limit": 0},
    )
    defaults: dict[str, object] = {
        "symbols": ("AAA",),
        "start": BASE_TIME,
        "end": BASE_TIME + timedelta(days=1),
        "timeframe": Timeframe.ONE_DAY,
    }
    for overrides in invalid_inputs:
        with pytest.raises(ValidationError):
            HistoricalBarsRequest.model_validate({**defaults, **overrides})


def test_latest_tick_request_rejects_empty_symbols() -> None:
    with pytest.raises(ValidationError):
        LatestTickRequest(symbols=())
    with pytest.raises(ValidationError):
        LatestTickRequest(symbols=(" ",))


def test_standard_domain_objects_normalize_explicit_exchange_only() -> None:
    instrument = make_instrument(exchange=" xtest ")
    bar = make_bar(exchange=" xtest ")
    tick = make_tick(exchange=" xtest ")

    assert instrument.exchange == "XTEST"
    assert bar.exchange == "XTEST"
    assert tick.exchange == "XTEST"
    assert instrument.symbol == "AAA"


def test_trading_session_and_calendar_validate_explicit_ranges() -> None:
    session = make_session(date(2026, 1, 5), exchange=" xtest ")
    request = TradingCalendarRequest(
        exchange=" xtest ",
        start=date(2026, 1, 5),
        end=date(2026, 1, 5),
    )

    assert session.exchange == "XTEST"
    assert session.open_time.tzinfo is timezone.utc
    assert session.open_time < session.close_time
    assert request.exchange == "XTEST"

    with pytest.raises(ValidationError, match="open_time"):
        TradingSession(
            exchange="XTEST",
            trading_date=date(2026, 1, 5),
            open_time=BASE_TIME,
            close_time=BASE_TIME,
        )
    with pytest.raises(ValidationError, match="timezone"):
        TradingSession(
            exchange="XTEST",
            trading_date=date(2026, 1, 5),
            open_time=datetime(2026, 1, 5, 9),
            close_time=datetime(2026, 1, 5, 10),
        )
    with pytest.raises(ValidationError, match="start"):
        TradingCalendarRequest(
            exchange="XTEST",
            start=date(2026, 1, 6),
            end=date(2026, 1, 5),
        )


def test_required_contracts_round_trip_through_json_without_semantic_loss() -> None:
    source = DataSourceInfo(
        provider_name="memory",
        source_type=DataSourceType.MEMORY,
        version="1.0.0",
    )
    request = HistoricalBarsRequest(
        symbols=("AAA",),
        start=BASE_TIME,
        end=BASE_TIME + timedelta(days=1),
        timeframe=Timeframe.ONE_DAY,
    )
    bar = make_bar(close=Decimal("10.5000"))
    bars_result = BarsResult(
        bars=(bar,),
        source=source,
        requested_at=BASE_TIME,
        received_at=BASE_TIME + timedelta(seconds=1),
    )
    session = make_session(date(2026, 1, 5))
    issue = DataQualityIssue(
        issue_type=DataQualityIssueType.INVALID_PRICE,
        severity=DataQualitySeverity.ERROR,
        symbol="AAA",
        timestamp=BASE_TIME,
        message="Invalid price test.",
        field_name="close",
    )
    report = DataQualityReport(
        checked_at=BASE_TIME,
        total_records=1,
        valid_records=0,
        issues=(issue,),
        is_valid=False,
    )

    assert (
        HistoricalBarsRequest.model_validate_json(request.model_dump_json()) == request
    )
    restored_bars = BarsResult.model_validate_json(bars_result.model_dump_json())
    assert restored_bars == bars_result
    assert restored_bars.bars[0].close == Decimal("10.5000")
    assert TradingSession.model_validate_json(session.model_dump_json()) == session
    assert DataQualityIssue.model_validate_json(issue.model_dump_json()) == issue
    assert DataQualityReport.model_validate_json(report.model_dump_json()) == report
    assert DataSourceInfo.model_validate_json(source.model_dump_json()) == source
    assert issue.issue_id.version == 4


def test_request_result_and_quality_report_are_frozen() -> None:
    request = HistoricalBarsRequest(
        symbols=("AAA",),
        start=BASE_TIME,
        end=BASE_TIME + timedelta(days=1),
        timeframe=Timeframe.ONE_DAY,
    )
    source = DataSourceInfo(
        provider_name="memory",
        source_type=DataSourceType.MEMORY,
        version="1.0.0",
    )
    result = BarsResult(
        bars=(make_bar(),),
        source=source,
        requested_at=BASE_TIME,
        received_at=BASE_TIME,
    )
    report = DataQualityReport(
        checked_at=BASE_TIME,
        total_records=1,
        valid_records=1,
        issues=(),
        is_valid=True,
    )

    for model, field_name, value in (
        (request, "limit", 5),
        (result, "bars", ()),
        (report, "valid_records", 0),
    ):
        with pytest.raises(ValidationError, match="frozen"):
            setattr(model, field_name, value)


def test_data_provider_required_methods_are_async() -> None:
    assert inspect.iscoroutinefunction(DataProvider.get_bars)
    assert inspect.iscoroutinefunction(DataProvider.get_latest_ticks)
    assert inspect.iscoroutinefunction(DataProvider.get_trading_calendar)
    assert inspect.iscoroutinefunction(DataProvider.get_instrument)
