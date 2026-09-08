"""Multi-year real-market coverage, action safety, and eligibility contracts."""

from __future__ import annotations

import hashlib
from collections import Counter
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator

from quantos.core.enums import (
    AdjustmentType,
    CorporateActionAccountingMode,
    CorporateActionType,
    Timeframe,
)
from quantos.core.models import Bar, CorporateAction
from quantos.core.models.base import DomainModel
from quantos.core.time import require_timezone_aware
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.data.calendar import TradingSession
from quantos.data.real_market.models import RealDataSource
from quantos.data.snapshot import InstrumentKey
from quantos.data.snapshot.hashing import canonical_json_bytes

REAL_MARKET_RESEARCH_ELIGIBILITY_VERSION = 2


def _hash(value: object) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def compute_research_range_hash(
    *,
    instrument: InstrumentKey,
    start: datetime,
    end: datetime,
    source: RealDataSource,
    adapter_version: int,
) -> str:
    return _hash(
        {
            "adapter_version": adapter_version,
            "adjustment": AdjustmentType.NONE.value,
            "end": end.astimezone(timezone.utc).isoformat(),
            "exchange": instrument.exchange,
            "source": source.value,
            "start": start.astimezone(timezone.utc).isoformat(),
            "symbol": instrument.symbol,
            "timeframe": Timeframe.ONE_DAY.value,
        }
    )


class CorporateActionResearchSafetyStatus(StrEnum):
    SAFE_NO_ACTIONS_IN_SCOPE = "safe_no_actions_in_scope"
    ACTIONS_PRESENT_UNSUPPORTED = "actions_present_unsupported"
    ACTION_DATA_UNAVAILABLE = "action_data_unavailable"
    UNKNOWN = "unknown"


class RealMarketResearchEligibilityStatus(StrEnum):
    ELIGIBLE_FOR_PRICE_ONLY_RESEARCH = "eligible_for_price_only_research"
    ELIGIBLE_FOR_ECONOMIC_BACKTEST_RESEARCH = "eligible_for_economic_backtest_research"
    BLOCKED_CORPORATE_ACTIONS = "blocked_corporate_actions"
    BLOCKED_DATA_COVERAGE = "blocked_data_coverage"
    BLOCKED_REFERENCE_DATA = "blocked_reference_data"
    BLOCKED_UNKNOWN = "blocked_unknown"


_ECONOMIC_ELIGIBLE = (
    RealMarketResearchEligibilityStatus.ELIGIBLE_FOR_ECONOMIC_BACKTEST_RESEARCH
)


class RealMarketResearchRange(DomainModel):
    instrument: InstrumentKey
    start: UtcDateTime
    end: UtcDateTime
    timeframe: Timeframe
    adjustment: AdjustmentType
    source: RealDataSource
    adapter_version: int = Field(ge=1)
    range_hash: str = Field(pattern=r"^[0-9a-f]{64}$")

    @classmethod
    def create(
        cls,
        *,
        instrument: InstrumentKey,
        start: datetime,
        end: datetime,
        source: RealDataSource,
        adapter_version: int,
    ) -> RealMarketResearchRange:
        require_timezone_aware(start)
        require_timezone_aware(end)
        normalized_start = start.astimezone(timezone.utc)
        normalized_end = end.astimezone(timezone.utc)
        return cls(
            instrument=instrument,
            start=normalized_start,
            end=normalized_end,
            timeframe=Timeframe.ONE_DAY,
            adjustment=AdjustmentType.NONE,
            source=source,
            adapter_version=adapter_version,
            range_hash=compute_research_range_hash(
                instrument=instrument,
                start=normalized_start,
                end=normalized_end,
                source=source,
                adapter_version=adapter_version,
            ),
        )

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.start >= self.end:
            raise ValueError("Research range start must precede end")
        expected_hash = compute_research_range_hash(
            instrument=self.instrument,
            start=self.start,
            end=self.end,
            source=self.source,
            adapter_version=self.adapter_version,
        )
        if (
            self.timeframe is not Timeframe.ONE_DAY
            or self.adjustment is not AdjustmentType.NONE
            or self.range_hash != expected_hash
        ):
            raise ValueError("Research range scope or hash is inconsistent")
        return self


class YearCoverage(DomainModel):
    year: int = Field(ge=1, le=9999)
    expected_sessions: int = Field(ge=0)
    received_bars: int = Field(ge=0)
    missing_dates: tuple[date, ...] = ()
    coverage_ratio: Decimal = Field(ge=0, le=1)


class MultiYearDatasetCoverageReport(DomainModel):
    range_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    instrument: InstrumentKey
    expected_sessions: int = Field(ge=0)
    received_bars: int = Field(ge=0)
    missing_dates: tuple[date, ...] = ()
    invalid_count: int = Field(ge=0)
    duplicate_count: int = Field(ge=0)
    coverage_ratio: Decimal = Field(ge=0, le=1)
    first_bar: UtcDateTime | None = None
    last_bar: UtcDateTime | None = None
    by_year: tuple[YearCoverage, ...]
    report_hash: str = Field(pattern=r"^[0-9a-f]{64}$")

    @classmethod
    def create(
        cls,
        *,
        research_range: RealMarketResearchRange,
        sessions: tuple[TradingSession, ...],
        bars: tuple[Bar, ...],
    ) -> MultiYearDatasetCoverageReport:
        selected_sessions = tuple(
            session
            for session in sessions
            if session.exchange == research_range.instrument.exchange
            and session.session_name == "regular"
            and research_range.start <= session.close_time < research_range.end
        )
        session_by_close = {
            session.close_time: session for session in selected_sessions
        }
        expected_dates = {session.trading_date for session in selected_sessions}
        selected_bars = tuple(
            bar
            for bar in bars
            if bar.symbol == research_range.instrument.symbol
            and bar.exchange == research_range.instrument.exchange
            and research_range.start <= bar.timestamp < research_range.end
        )
        observed_dates = [
            session_by_close[bar.timestamp].trading_date
            for bar in selected_bars
            if bar.timestamp in session_by_close
        ]
        invalid = len(selected_bars) - len(observed_dates)
        counts = Counter(observed_dates)
        duplicates = sum(count - 1 for count in counts.values() if count > 1)
        unique_dates = set(observed_dates)
        missing = tuple(sorted(expected_dates - unique_dates))
        years = sorted({session.trading_date.year for session in selected_sessions})
        by_year = []
        for year in years:
            expected = {item for item in expected_dates if item.year == year}
            received = {item for item in unique_dates if item.year == year}
            year_missing = tuple(sorted(expected - received))
            by_year.append(
                YearCoverage(
                    year=year,
                    expected_sessions=len(expected),
                    received_bars=len(received),
                    missing_dates=year_missing,
                    coverage_ratio=(
                        Decimal("0")
                        if not expected
                        else Decimal(len(received)) / Decimal(len(expected))
                    ),
                )
            )
        payload = {
            "by_year": [
                {
                    "coverage_ratio": str(item.coverage_ratio),
                    "expected_sessions": item.expected_sessions,
                    "missing_dates": [
                        value.isoformat() for value in item.missing_dates
                    ],
                    "received_bars": item.received_bars,
                    "year": item.year,
                }
                for item in by_year
            ],
            "duplicate_count": duplicates,
            "expected_sessions": len(expected_dates),
            "first_bar": (
                None
                if not selected_bars
                else min(item.timestamp for item in selected_bars).isoformat()
            ),
            "instrument": research_range.instrument.model_dump(mode="json"),
            "invalid_count": invalid,
            "last_bar": (
                None
                if not selected_bars
                else max(item.timestamp for item in selected_bars).isoformat()
            ),
            "missing_dates": [item.isoformat() for item in missing],
            "range_hash": research_range.range_hash,
            "received_bars": len(selected_bars),
        }
        ratio = (
            Decimal("0")
            if not expected_dates
            else Decimal(len(unique_dates)) / Decimal(len(expected_dates))
        )
        payload["coverage_ratio"] = str(ratio)
        return cls(
            range_hash=research_range.range_hash,
            instrument=research_range.instrument,
            expected_sessions=len(expected_dates),
            received_bars=len(selected_bars),
            missing_dates=missing,
            invalid_count=invalid,
            duplicate_count=duplicates,
            coverage_ratio=ratio,
            first_bar=(
                None
                if not selected_bars
                else min(item.timestamp for item in selected_bars)
            ),
            last_bar=(
                None
                if not selected_bars
                else max(item.timestamp for item in selected_bars)
            ),
            by_year=tuple(by_year),
            report_hash=_hash(payload),
        )

    @property
    def is_complete(self) -> bool:
        return (
            self.expected_sessions > 0
            and self.received_bars == self.expected_sessions
            and not self.missing_dates
            and self.invalid_count == 0
            and self.duplicate_count == 0
            and self.coverage_ratio == Decimal("1")
        )


class CorporateActionSafetyReport(DomainModel):
    instrument: InstrumentKey
    start: UtcDateTime
    end: UtcDateTime
    status: CorporateActionResearchSafetyStatus
    dividend_count: int = Field(ge=0)
    split_count: int = Field(ge=0)
    action_types: tuple[CorporateActionType, ...]
    action_component_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    source: NonEmptyStr
    reason: NonEmptyStr
    report_hash: str = Field(pattern=r"^[0-9a-f]{64}$")

    @classmethod
    def create(
        cls,
        *,
        research_range: RealMarketResearchRange,
        actions: tuple[CorporateAction, ...],
        source: str,
        action_component_hash: str | None,
        data_available: bool = True,
    ) -> CorporateActionSafetyReport:
        selected = tuple(
            action
            for action in actions
            if action.symbol == research_range.instrument.symbol
            and action.exchange == research_range.instrument.exchange
            and research_range.start.date()
            <= action.ex_date
            < research_range.end.date()
        )
        dividends = tuple(
            item
            for item in selected
            if item.action_type is CorporateActionType.CASH_DIVIDEND
        )
        splits = tuple(
            item
            for item in selected
            if item.action_type
            in {CorporateActionType.SPLIT, CorporateActionType.REVERSE_SPLIT}
        )
        action_types = tuple(sorted({item.action_type for item in selected}, key=str))
        if not data_available:
            status = CorporateActionResearchSafetyStatus.ACTION_DATA_UNAVAILABLE
            reason = "Corporate Action data is unavailable for the complete range."
        elif selected:
            status = CorporateActionResearchSafetyStatus.ACTIONS_PRESENT_UNSUPPORTED
            reason = (
                "Detected actions are preserved, but current portfolio accounting "
                "does not model their complete economic effects."
            )
        else:
            status = CorporateActionResearchSafetyStatus.SAFE_NO_ACTIONS_IN_SCOPE
            reason = "Complete action data reports no actions in the fixed range."
        payload = {
            "action_component_hash": action_component_hash,
            "action_types": [item.value for item in action_types],
            "dividend_count": len(dividends),
            "end": research_range.end.isoformat(),
            "instrument": research_range.instrument.model_dump(mode="json"),
            "reason": reason,
            "source": source,
            "split_count": len(splits),
            "start": research_range.start.isoformat(),
            "status": status.value,
        }
        return cls(
            instrument=research_range.instrument,
            start=research_range.start,
            end=research_range.end,
            status=status,
            dividend_count=len(dividends),
            split_count=len(splits),
            action_types=action_types,
            action_component_hash=action_component_hash,
            source=source,
            reason=reason,
            report_hash=_hash(payload),
        )


class RealMarketResearchEligibilityReport(DomainModel):
    status: RealMarketResearchEligibilityStatus
    reason: NonEmptyStr
    snapshot_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    coverage_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    safety_report_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    semantics_version: int = REAL_MARKET_RESEARCH_ELIGIBILITY_VERSION
    corporate_action_accounting: CorporateActionAccountingMode = (
        CorporateActionAccountingMode.NONE
    )
    corporate_action_accounting_version: int | None = None
    action_component_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    eligibility_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class RealMarketResearchEligibilityGate:
    @staticmethod
    def evaluate(
        *,
        coverage: MultiYearDatasetCoverageReport,
        safety: CorporateActionSafetyReport,
        snapshot_hash: str,
        calendar_valid: bool,
        snapshot_valid: bool,
        adjustment: AdjustmentType,
        corporate_action_accounting: CorporateActionAccountingMode = (
            CorporateActionAccountingMode.NONE
        ),
        corporate_action_accounting_version: int | None = None,
        action_component_hash: str | None = None,
    ) -> RealMarketResearchEligibilityReport:
        supported = {
            CorporateActionType.CASH_DIVIDEND,
            CorporateActionType.SPLIT,
            CorporateActionType.REVERSE_SPLIT,
        }
        explicit = (
            corporate_action_accounting
            is CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
        )
        if not calendar_valid or not snapshot_valid:
            status = RealMarketResearchEligibilityStatus.BLOCKED_REFERENCE_DATA
            reason = "Calendar or immutable Snapshot integrity validation failed."
        elif not coverage.is_complete:
            status = RealMarketResearchEligibilityStatus.BLOCKED_DATA_COVERAGE
            reason = "Dataset coverage is incomplete or contains invalid duplicates."
        elif adjustment is not AdjustmentType.NONE:
            status = RealMarketResearchEligibilityStatus.BLOCKED_UNKNOWN
            reason = "Economic eligibility supports raw/NONE data only."
        elif (
            safety.status is CorporateActionResearchSafetyStatus.ACTION_DATA_UNAVAILABLE
        ):
            status = (
                RealMarketResearchEligibilityStatus.BLOCKED_REFERENCE_DATA
                if explicit
                else RealMarketResearchEligibilityStatus.BLOCKED_UNKNOWN
            )
            reason = safety.reason
        elif explicit and (
            corporate_action_accounting_version != 1
            or action_component_hash is None
            or safety.action_component_hash != action_component_hash
        ):
            status = RealMarketResearchEligibilityStatus.BLOCKED_REFERENCE_DATA
            reason = "Corporate Action accounting provenance is absent or inconsistent."
        elif explicit and set(safety.action_types).issubset(supported):
            status = _ECONOMIC_ELIGIBLE
            reason = (
                "Coverage, Snapshot, Calendar, and explicit raw Corporate Action "
                "accounting provenance are valid."
            )
        elif (
            safety.status
            is CorporateActionResearchSafetyStatus.ACTIONS_PRESENT_UNSUPPORTED
        ):
            status = RealMarketResearchEligibilityStatus.BLOCKED_CORPORATE_ACTIONS
            reason = safety.reason
        elif (
            safety.status
            is not CorporateActionResearchSafetyStatus.SAFE_NO_ACTIONS_IN_SCOPE
        ):
            status = RealMarketResearchEligibilityStatus.BLOCKED_UNKNOWN
            reason = safety.reason
        else:
            status = (
                RealMarketResearchEligibilityStatus.ELIGIBLE_FOR_PRICE_ONLY_RESEARCH
            )
            reason = "Coverage, reference data, action safety, and Snapshot are valid."
        payload = {
            "action_component_hash": action_component_hash,
            "corporate_action_accounting": corporate_action_accounting.value,
            "corporate_action_accounting_version": (
                corporate_action_accounting_version
            ),
            "coverage_hash": coverage.report_hash,
            "safety_report_hash": safety.report_hash,
            "semantics_version": REAL_MARKET_RESEARCH_ELIGIBILITY_VERSION,
            "snapshot_hash": snapshot_hash,
            "status": status.value,
        }
        return RealMarketResearchEligibilityReport(
            status=status,
            reason=reason,
            snapshot_hash=snapshot_hash,
            coverage_hash=coverage.report_hash,
            safety_report_hash=safety.report_hash,
            corporate_action_accounting=corporate_action_accounting,
            corporate_action_accounting_version=(corporate_action_accounting_version),
            action_component_hash=action_component_hash,
            eligibility_hash=_hash(payload),
        )


class RealMarketResearchDataset(DomainModel):
    snapshot_id: str
    snapshot_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    coverage_report: MultiYearDatasetCoverageReport
    corporate_action_safety: CorporateActionSafetyReport
    eligibility: RealMarketResearchEligibilityReport
    range_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
