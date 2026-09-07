"""Multi-year ARCX Calendar, coverage, action safety, and eligibility tests."""

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.core.enums import AdjustmentType, CorporateActionType, Timeframe
from quantos.core.models import Bar, CorporateAction
from quantos.data.real_market import (
    CorporateActionResearchSafetyStatus,
    CorporateActionSafetyReport,
    MultiYearDatasetCoverageReport,
    RealMarketResearchEligibilityGate,
    RealMarketResearchEligibilityReport,
    RealMarketResearchEligibilityStatus,
)
from quantos.data.real_market.arcx_calendar_2022_2024 import (
    ARCX_EARLY_CLOSE_DATES,
    ARCX_EXPECTED_SESSIONS_BY_YEAR,
    ARCX_HOLIDAYS_BY_YEAR,
    arcx_session_dates_by_year,
    multi_year_arcx_sessions,
)
from quantos.data.real_market.tiingo_scope import TIINGO_RESEARCH_RANGE

INSTRUMENT_ID = UUID("00000000-0000-0000-0000-000000001601")


def bars_for_sessions() -> tuple[Bar, ...]:
    return tuple(
        Bar(
            symbol="SPY",
            exchange="ARCX",
            timestamp=session.close_time.astimezone(timezone.utc),
            open=Decimal("400"),
            high=Decimal("401"),
            low=Decimal("399"),
            close=Decimal("400.5"),
            volume=Decimal("1000000"),
            timeframe=Timeframe.ONE_DAY,
        )
        for session in multi_year_arcx_sessions()
    )


def action(
    action_type: CorporateActionType,
    ex_date: date,
) -> CorporateAction:
    values: dict[str, object] = {
        "instrument_id": INSTRUMENT_ID,
        "symbol": "SPY",
        "exchange": "ARCX",
        "action_type": action_type,
        "ex_date": ex_date,
        "source": "fixture:tiingo:eod:v1",
        "created_at": datetime(2022, 1, 1, tzinfo=timezone.utc),
    }
    if action_type is CorporateActionType.CASH_DIVIDEND:
        values.update(cash_amount=Decimal("1.25"), currency="USD")
    else:
        values.update(ratio_numerator=Decimal("2"), ratio_denominator=Decimal("1"))
    return CorporateAction.model_validate(values)


def complete_coverage() -> MultiYearDatasetCoverageReport:
    return MultiYearDatasetCoverageReport.create(
        research_range=TIINGO_RESEARCH_RANGE,
        sessions=multi_year_arcx_sessions(),
        bars=bars_for_sessions(),
    )


def safety(
    actions: tuple[CorporateAction, ...] = (),
    *,
    available: bool = True,
) -> CorporateActionSafetyReport:
    return CorporateActionSafetyReport.create(
        research_range=TIINGO_RESEARCH_RANGE,
        actions=actions,
        source="tiingo:eod:v1",
        action_component_hash="a" * 64 if available else None,
        data_available=available,
    )


def eligibility(
    report: CorporateActionSafetyReport,
    *,
    coverage: MultiYearDatasetCoverageReport | None = None,
    calendar_valid: bool = True,
    snapshot_valid: bool = True,
) -> RealMarketResearchEligibilityReport:
    return RealMarketResearchEligibilityGate.evaluate(
        coverage=coverage or complete_coverage(),
        safety=report,
        snapshot_hash="b" * 64,
        calendar_valid=calendar_valid,
        snapshot_valid=snapshot_valid,
        adjustment=AdjustmentType.NONE,
    )


def test_calendar_has_explicit_complete_years_and_boundaries() -> None:
    dates = arcx_session_dates_by_year()
    assert {year: len(values) for year, values in dates.items()} == (
        ARCX_EXPECTED_SESSIONS_BY_YEAR
    )
    assert dates[2022][0] == date(2022, 1, 3)
    assert dates[2024][-1] == date(2024, 12, 31)
    assert len(multi_year_arcx_sessions()) == 753


def test_calendar_excludes_published_holidays() -> None:
    dates = {
        value for values in arcx_session_dates_by_year().values() for value in values
    }
    holidays = {value for values in ARCX_HOLIDAYS_BY_YEAR.values() for value in values}
    assert dates.isdisjoint(holidays)
    assert date(2022, 6, 20) not in dates
    assert date(2023, 7, 4) not in dates
    assert date(2024, 3, 29) not in dates


def test_calendar_preserves_dst_and_published_early_closes() -> None:
    by_date = {session.trading_date: session for session in multi_year_arcx_sessions()}
    assert by_date[date(2022, 1, 3)].close_time.astimezone(timezone.utc).hour == 21
    assert by_date[date(2022, 7, 5)].close_time.astimezone(timezone.utc).hour == 20
    assert len(ARCX_EARLY_CLOSE_DATES) == 6
    assert by_date[date(2022, 11, 25)].close_time.hour == 18
    assert by_date[date(2023, 7, 3)].close_time.astimezone(timezone.utc).hour == 17
    assert by_date[date(2024, 11, 29)].close_time.astimezone(timezone.utc).hour == 18


def test_range_is_frozen_and_hash_is_deterministic() -> None:
    assert TIINGO_RESEARCH_RANGE.range_hash == (
        "f9cfc50b963754cca06c86dd9fbf8b4d425b8b17141f0e859b049624e0cb5e1d"
    )
    with pytest.raises(ValidationError, match="frozen"):
        TIINGO_RESEARCH_RANGE.range_hash = "a" * 64


def test_complete_coverage_has_deterministic_yearly_summary() -> None:
    first = complete_coverage()
    second = complete_coverage()
    assert first.is_complete
    assert first.expected_sessions == first.received_bars == 753
    assert first.coverage_ratio == Decimal("1")
    assert tuple(
        (item.year, item.expected_sessions, item.received_bars)
        for item in first.by_year
    ) == ((2022, 251, 251), (2023, 250, 250), (2024, 252, 252))
    assert first.report_hash == second.report_hash


def test_coverage_reports_one_missing_session_without_filling() -> None:
    report = MultiYearDatasetCoverageReport.create(
        research_range=TIINGO_RESEARCH_RANGE,
        sessions=multi_year_arcx_sessions(),
        bars=bars_for_sessions()[:-1],
    )
    assert not report.is_complete
    assert report.missing_dates == (date(2024, 12, 31),)
    assert report.by_year[-1].received_bars == 251


def test_coverage_detects_duplicate_bar() -> None:
    bars = bars_for_sessions()
    report = MultiYearDatasetCoverageReport.create(
        research_range=TIINGO_RESEARCH_RANGE,
        sessions=multi_year_arcx_sessions(),
        bars=bars + (bars[0],),
    )
    assert report.duplicate_count == 1
    assert not report.is_complete


def test_action_safety_no_action_dividend_split_both_and_unavailable() -> None:
    no_action = safety()
    dividend = safety((action(CorporateActionType.CASH_DIVIDEND, date(2022, 3, 18)),))
    split = safety((action(CorporateActionType.SPLIT, date(2023, 6, 16)),))
    both = safety(
        (
            action(CorporateActionType.CASH_DIVIDEND, date(2022, 3, 18)),
            action(CorporateActionType.SPLIT, date(2023, 6, 16)),
        )
    )
    unavailable = safety(available=False)

    assert (
        no_action.status is CorporateActionResearchSafetyStatus.SAFE_NO_ACTIONS_IN_SCOPE
    )
    assert dividend.dividend_count == 1
    assert split.split_count == 1
    assert (
        both.status is CorporateActionResearchSafetyStatus.ACTIONS_PRESENT_UNSUPPORTED
    )
    assert (
        unavailable.status
        is CorporateActionResearchSafetyStatus.ACTION_DATA_UNAVAILABLE
    )
    assert safety().report_hash == no_action.report_hash


def test_eligibility_complete_missing_actions_reference_and_tamper() -> None:
    eligible = eligibility(safety())
    dividend = eligibility(
        safety((action(CorporateActionType.CASH_DIVIDEND, date(2022, 3, 18)),))
    )
    split = eligibility(safety((action(CorporateActionType.SPLIT, date(2023, 6, 16)),)))
    unavailable = eligibility(safety(available=False))
    incomplete = MultiYearDatasetCoverageReport.create(
        research_range=TIINGO_RESEARCH_RANGE,
        sessions=multi_year_arcx_sessions(),
        bars=bars_for_sessions()[:-1],
    )

    assert (
        eligible.status
        is RealMarketResearchEligibilityStatus.ELIGIBLE_FOR_PRICE_ONLY_RESEARCH
    )
    assert (
        dividend.status is RealMarketResearchEligibilityStatus.BLOCKED_CORPORATE_ACTIONS
    )
    assert split.status is RealMarketResearchEligibilityStatus.BLOCKED_CORPORATE_ACTIONS
    assert unavailable.status is RealMarketResearchEligibilityStatus.BLOCKED_UNKNOWN
    assert (
        eligibility(safety(), coverage=incomplete).status
        is RealMarketResearchEligibilityStatus.BLOCKED_DATA_COVERAGE
    )
    assert (
        eligibility(safety(), calendar_valid=False).status
        is RealMarketResearchEligibilityStatus.BLOCKED_REFERENCE_DATA
    )
    assert (
        eligibility(safety(), snapshot_valid=False).status
        is RealMarketResearchEligibilityStatus.BLOCKED_REFERENCE_DATA
    )
