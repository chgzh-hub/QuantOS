"""Strict Raw Bar normalization without guessed exchanges or timezones."""

from datetime import datetime
from decimal import Decimal, InvalidOperation

from pydantic import ValidationError

from quantos.core.enums import DataQualitySeverity, Timeframe
from quantos.core.models import Bar
from quantos.core.time import is_timezone_aware
from quantos.data.ingestion.exceptions import NormalizationError
from quantos.data.ingestion.models import (
    NormalizationIssue,
    NormalizationIssueType,
    NormalizationResult,
    RawBarRecord,
    RawNumeric,
    RawTimeframe,
    RawTimestamp,
)


class _RecordNormalizationError(NormalizationError):
    def __init__(self, issue_type: NormalizationIssueType, message: str) -> None:
        super().__init__(message)
        self.issue_type = issue_type


class BarNormalizer:
    """Convert each raw record independently and report every rejection."""

    def normalize(self, records: tuple[RawBarRecord, ...]) -> NormalizationResult:
        normalized: list[Bar] = []
        normalized_indices: list[int] = []
        rejected: list[NormalizationIssue] = []
        for index, record in enumerate(records):
            try:
                normalized.append(self._normalize_record(record))
                normalized_indices.append(index)
            except _RecordNormalizationError as error:
                rejected.append(
                    NormalizationIssue(
                        record_index=index,
                        issue_type=error.issue_type,
                        severity=DataQualitySeverity.ERROR,
                        message=str(error),
                        raw_symbol=self._safe_symbol(record.raw_symbol),
                    )
                )
        return NormalizationResult(
            normalized=tuple(normalized),
            normalized_indices=tuple(normalized_indices),
            rejected=tuple(rejected),
        )

    def _normalize_record(self, record: RawBarRecord) -> Bar:
        symbol = record.raw_symbol.strip()
        if not symbol:
            raise _RecordNormalizationError(
                NormalizationIssueType.INVALID_SYMBOL,
                "Raw symbol must not be empty.",
            )
        exchange = record.raw_exchange.strip().upper()
        if not exchange:
            raise _RecordNormalizationError(
                NormalizationIssueType.INVALID_EXCHANGE,
                "Raw exchange must not be empty.",
            )
        try:
            return Bar(
                symbol=symbol,
                exchange=exchange,
                timestamp=self._timestamp(record.raw_timestamp),
                open=self._decimal(record.raw_open),
                high=self._decimal(record.raw_high),
                low=self._decimal(record.raw_low),
                close=self._decimal(record.raw_close),
                volume=self._decimal(record.raw_volume),
                timeframe=self._timeframe(record.raw_timeframe),
            )
        except _RecordNormalizationError:
            raise
        except ValidationError as error:
            raise _RecordNormalizationError(
                NormalizationIssueType.INVALID_NUMBER,
                "Raw OHLCV values do not form a valid Bar.",
            ) from error

    @staticmethod
    def _timestamp(value: RawTimestamp) -> datetime:
        if isinstance(value, datetime):
            parsed = value
        else:
            try:
                parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            except ValueError as error:
                raise _RecordNormalizationError(
                    NormalizationIssueType.INVALID_TIMESTAMP,
                    "Raw timestamp must be a valid ISO datetime.",
                ) from error
        if not is_timezone_aware(parsed):
            raise _RecordNormalizationError(
                NormalizationIssueType.INVALID_TIMESTAMP,
                "Raw timestamp must include explicit timezone information.",
            )
        return parsed

    @staticmethod
    def _decimal(value: RawNumeric) -> Decimal:
        if isinstance(value, bool):
            raise _RecordNormalizationError(
                NormalizationIssueType.INVALID_NUMBER,
                "Raw numeric value must be Decimal, int, or numeric string.",
            )
        try:
            if isinstance(value, Decimal):
                parsed = value
            elif isinstance(value, int):
                parsed = Decimal(value)
            else:
                raw_value = value.strip()
                if not raw_value:
                    raise InvalidOperation
                parsed = Decimal(raw_value)
        except (InvalidOperation, ValueError) as error:
            raise _RecordNormalizationError(
                NormalizationIssueType.INVALID_NUMBER,
                "Raw numeric value is invalid.",
            ) from error
        if not parsed.is_finite():
            raise _RecordNormalizationError(
                NormalizationIssueType.INVALID_NUMBER,
                "Raw numeric value must be finite.",
            )
        return parsed

    @staticmethod
    def _timeframe(value: RawTimeframe) -> Timeframe:
        if isinstance(value, Timeframe):
            return value
        try:
            return Timeframe(value.strip())
        except ValueError as error:
            raise _RecordNormalizationError(
                NormalizationIssueType.INVALID_TIMEFRAME,
                "Raw timeframe is unsupported.",
            ) from error

    @staticmethod
    def _safe_symbol(value: str) -> str | None:
        normalized = value.strip()
        return normalized[:64] if normalized else None
