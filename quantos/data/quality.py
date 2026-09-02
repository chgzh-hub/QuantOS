"""Pure-Python market-data quality reports without repair or forward fill."""

from collections.abc import Sequence
from datetime import datetime
from typing import Self
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from quantos.core.enums import (
    DataQualityIssueType,
    DataQualitySeverity,
    Timeframe,
)
from quantos.core.models import Bar, Instrument
from quantos.core.models.base import DomainModel
from quantos.core.time import is_timezone_aware, utc_now
from quantos.core.types import UtcDateTime
from quantos.data.calendar import TradingSession


class DataQualityIssue(DomainModel):
    """One bounded quality finding without arbitrary metadata or secrets."""

    issue_id: UUID = Field(default_factory=uuid4)
    issue_type: DataQualityIssueType
    severity: DataQualitySeverity
    symbol: str | None = None
    timestamp: UtcDateTime | None = None
    message: str = Field(min_length=1)
    field_name: str | None = None


class DataQualityReport(DomainModel):
    """Immutable summary whose validity must match its ERROR findings."""

    checked_at: UtcDateTime = Field(default_factory=utc_now)
    total_records: int = Field(ge=0)
    valid_records: int = Field(ge=0)
    issues: tuple[DataQualityIssue, ...]
    is_valid: bool

    @model_validator(mode="after")
    def validate_counts_and_status(self) -> Self:
        if self.valid_records > self.total_records:
            raise ValueError("valid_records must not exceed total_records")
        expected_validity = not any(
            issue.severity is DataQualitySeverity.ERROR for issue in self.issues
        )
        if self.is_valid is not expected_validity:
            raise ValueError("is_valid must reflect ERROR severity issues")
        return self


class BarQualityValidator:
    """Detect record and dataset issues without sorting or repairing input."""

    def validate_bars(
        self,
        bars: Sequence[Bar],
        expected_sessions: Sequence[TradingSession] | None = None,
    ) -> DataQualityReport:
        issues: list[DataQualityIssue] = []
        invalid_indices: set[int] = set()
        first_index_by_identity: dict[tuple[str, str, Timeframe, datetime], int] = {}
        previous_by_series: dict[tuple[str, str, Timeframe], Bar] = {}

        for index, bar in enumerate(bars):
            symbol = bar.symbol if bar.symbol else None
            if not bar.symbol.strip():
                invalid_indices.add(index)
                issues.append(
                    self._error(
                        DataQualityIssueType.UNKNOWN_INSTRUMENT,
                        symbol,
                        "Bar symbol must not be empty.",
                        field_name="symbol",
                    )
                )

            aware_timestamp = is_timezone_aware(bar.timestamp)
            if not aware_timestamp:
                invalid_indices.add(index)
                issues.append(
                    self._error(
                        DataQualityIssueType.INVALID_TIMESTAMP,
                        symbol,
                        "Bar timestamp must include timezone information.",
                        field_name="timestamp",
                    )
                )

            if (
                bar.open <= 0
                or bar.high <= 0
                or bar.low <= 0
                or bar.close <= 0
                or bar.high < bar.low
                or bar.open > bar.high
                or bar.close > bar.high
                or bar.open < bar.low
                or bar.close < bar.low
            ):
                invalid_indices.add(index)
                issues.append(
                    self._error(
                        DataQualityIssueType.INVALID_PRICE,
                        symbol,
                        "Bar OHLC values are invalid.",
                        timestamp=bar.timestamp if aware_timestamp else None,
                        field_name="ohlc",
                    )
                )

            if bar.volume < 0:
                invalid_indices.add(index)
                issues.append(
                    self._error(
                        DataQualityIssueType.INVALID_VOLUME,
                        symbol,
                        "Bar volume must not be negative.",
                        timestamp=bar.timestamp if aware_timestamp else None,
                        field_name="volume",
                    )
                )

            identity = (bar.symbol, bar.exchange, bar.timeframe, bar.timestamp)
            first_index = first_index_by_identity.get(identity)
            if first_index is not None:
                invalid_indices.update({first_index, index})
                issues.append(
                    self._error(
                        DataQualityIssueType.DUPLICATE_DATA,
                        symbol,
                        "Duplicate symbol, exchange, timeframe, and timestamp.",
                        timestamp=bar.timestamp if aware_timestamp else None,
                    )
                )
            else:
                first_index_by_identity[identity] = index

            series = (bar.symbol, bar.exchange, bar.timeframe)
            previous = previous_by_series.get(series)
            if (
                aware_timestamp
                and previous is not None
                and is_timezone_aware(previous.timestamp)
                and bar.timestamp <= previous.timestamp
            ):
                invalid_indices.add(index)
                issues.append(
                    self._error(
                        DataQualityIssueType.NON_MONOTONIC_TIME,
                        symbol,
                        "Bar timestamps are not strictly increasing in input order.",
                        timestamp=bar.timestamp,
                        field_name="timestamp",
                    )
                )
            previous_by_series[series] = bar

        if expected_sessions is not None:
            issues.extend(self._missing_daily_issues(bars, expected_sessions))

        return self._report(len(bars), invalid_indices, issues)

    def _missing_daily_issues(
        self,
        bars: Sequence[Bar],
        expected_sessions: Sequence[TradingSession],
    ) -> list[DataQualityIssue]:
        issues: list[DataQualityIssue] = []
        daily_series = {
            (bar.symbol, bar.exchange)
            for bar in bars
            if bar.timeframe is Timeframe.ONE_DAY
        }
        for symbol, exchange in sorted(daily_series):
            observed_dates = {
                bar.timestamp.date()
                for bar in bars
                if bar.symbol == symbol
                and bar.exchange == exchange
                and bar.timeframe is Timeframe.ONE_DAY
                and is_timezone_aware(bar.timestamp)
            }
            for session in expected_sessions:
                if (
                    session.exchange == exchange.strip().upper()
                    and session.trading_date not in observed_dates
                ):
                    issues.append(
                        self._error(
                            DataQualityIssueType.MISSING_DATA,
                            symbol,
                            "Expected daily session has no supplied Bar.",
                            timestamp=session.open_time,
                            field_name="timestamp",
                        )
                    )
        return issues

    @staticmethod
    def _error(
        issue_type: DataQualityIssueType,
        symbol: str | None,
        message: str,
        *,
        timestamp: datetime | None = None,
        field_name: str | None = None,
    ) -> DataQualityIssue:
        return DataQualityIssue(
            issue_type=issue_type,
            severity=DataQualitySeverity.ERROR,
            symbol=symbol,
            timestamp=timestamp,
            message=message,
            field_name=field_name,
        )

    @staticmethod
    def _report(
        total_records: int,
        invalid_indices: set[int],
        issues: list[DataQualityIssue],
    ) -> DataQualityReport:
        frozen_issues = tuple(issues)
        return DataQualityReport(
            total_records=total_records,
            valid_records=total_records - len(invalid_indices),
            issues=frozen_issues,
            is_valid=not any(
                issue.severity is DataQualitySeverity.ERROR for issue in frozen_issues
            ),
        )


class InstrumentQualityValidator:
    """Detect duplicate identities and defensively recheck exact sizes."""

    def validate_instruments(
        self, instruments: Sequence[Instrument]
    ) -> DataQualityReport:
        issues: list[DataQualityIssue] = []
        invalid_indices: set[int] = set()
        first_index_by_identity: dict[tuple[str, str], int] = {}
        first_by_id: dict[UUID, tuple[int, tuple[str, str]]] = {}

        for index, instrument in enumerate(instruments):
            identity = (instrument.symbol, instrument.exchange)
            first_index = first_index_by_identity.get(identity)
            if first_index is not None:
                invalid_indices.update({first_index, index})
                issues.append(
                    DataQualityIssue(
                        issue_type=DataQualityIssueType.DUPLICATE_DATA,
                        severity=DataQualitySeverity.ERROR,
                        symbol=instrument.symbol,
                        message="Duplicate instrument symbol and exchange.",
                    )
                )
            else:
                first_index_by_identity[identity] = index

            id_entry = first_by_id.get(instrument.instrument_id)
            if id_entry is not None:
                previous_index, previous_identity = id_entry
                invalid_indices.update({previous_index, index})
                message = (
                    "Instrument ID is mapped to multiple identities."
                    if previous_identity != identity
                    else "Duplicate instrument ID."
                )
                issues.append(
                    DataQualityIssue(
                        issue_type=DataQualityIssueType.DUPLICATE_DATA,
                        severity=DataQualitySeverity.ERROR,
                        symbol=instrument.symbol or None,
                        message=message,
                        field_name="instrument_id",
                    )
                )
            else:
                first_by_id[instrument.instrument_id] = (index, identity)

            if not instrument.symbol.strip() or not instrument.exchange.strip():
                invalid_indices.add(index)
                issues.append(
                    DataQualityIssue(
                        issue_type=DataQualityIssueType.UNKNOWN_INSTRUMENT,
                        severity=DataQualitySeverity.ERROR,
                        symbol=instrument.symbol or None,
                        message="Instrument symbol and exchange must not be empty.",
                        field_name="identity",
                    )
                )

            if (
                instrument.listing_date is not None
                and instrument.delisting_date is not None
                and instrument.delisting_date < instrument.listing_date
            ):
                invalid_indices.add(index)
                issues.append(
                    DataQualityIssue(
                        issue_type=DataQualityIssueType.OUT_OF_RANGE,
                        severity=DataQualitySeverity.ERROR,
                        symbol=instrument.symbol or None,
                        message="Instrument lifecycle dates are invalid.",
                        field_name="delisting_date",
                    )
                )

            for field_name, value, issue_type in (
                (
                    "lot_size",
                    instrument.lot_size,
                    DataQualityIssueType.INVALID_VOLUME,
                ),
                (
                    "tick_size",
                    instrument.tick_size,
                    DataQualityIssueType.INVALID_PRICE,
                ),
            ):
                if value <= 0:
                    invalid_indices.add(index)
                    issues.append(
                        DataQualityIssue(
                            issue_type=issue_type,
                            severity=DataQualitySeverity.ERROR,
                            symbol=instrument.symbol,
                            message=f"Instrument {field_name} must be positive.",
                            field_name=field_name,
                        )
                    )

        return BarQualityValidator._report(len(instruments), invalid_indices, issues)
