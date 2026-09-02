"""Immutable input, issue, policy, and result contracts for Bar ingestion."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Self
from uuid import UUID, uuid4

from pydantic import Field, field_validator, model_validator

from quantos.core.enums import DataQualitySeverity, Timeframe
from quantos.core.models import Bar
from quantos.core.models.base import DomainModel
from quantos.core.types import NonEmptyStr, UtcDateTime

RawNumeric = Decimal | int | str
RawTimestamp = datetime | str
RawTimeframe = Timeframe | str


class IngestionPolicy(StrEnum):
    """Batch behavior when normalization or quality rejects records."""

    STRICT = "strict"
    ALLOW_PARTIAL = "allow_partial"


class IngestionStatus(StrEnum):
    """Stable ingestion lifecycle states; final results never remain running."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    FAILED = "failed"


class NormalizationIssueType(StrEnum):
    """Bounded failure taxonomy without storing complete source records."""

    INVALID_SYMBOL = "invalid_symbol"
    INVALID_EXCHANGE = "invalid_exchange"
    INVALID_TIMESTAMP = "invalid_timestamp"
    INVALID_NUMBER = "invalid_number"
    INVALID_TIMEFRAME = "invalid_timeframe"
    SOURCE_MISMATCH = "source_mismatch"
    OUT_OF_RANGE = "out_of_range"
    WRONG_EXCHANGE = "wrong_exchange"
    WRONG_TIMEFRAME = "wrong_timeframe"
    UNEXPECTED_SYMBOL = "unexpected_symbol"
    DATA_QUALITY = "data_quality"
    ADAPTER_ERROR = "adapter_error"
    STORAGE_ERROR = "storage_error"


class RawBarRecord(DomainModel):
    """Explicit raw intermediate record; this is not a QuantOS domain Bar."""

    raw_symbol: str
    raw_exchange: str
    raw_timestamp: RawTimestamp
    raw_open: RawNumeric
    raw_high: RawNumeric
    raw_low: RawNumeric
    raw_close: RawNumeric
    raw_volume: RawNumeric
    raw_timeframe: RawTimeframe
    source: str

    @field_validator(
        "raw_open",
        "raw_high",
        "raw_low",
        "raw_close",
        "raw_volume",
        mode="before",
    )
    @classmethod
    def reject_implicit_numeric_types(cls, value: object) -> object:
        if isinstance(value, bool) or not isinstance(value, (Decimal, int, str)):
            raise ValueError(
                "raw numeric values must be Decimal, int, or numeric strings"
            )
        return value


class NormalizationIssue(DomainModel):
    """One safe rejection reason without the complete raw source payload."""

    record_index: int | None = Field(default=None, ge=0)
    issue_type: NormalizationIssueType
    severity: DataQualitySeverity
    message: str = Field(min_length=1)
    raw_symbol: str | None = None


class NormalizationResult(DomainModel):
    """Batch normalization output separated from ingestion policy decisions."""

    normalized: tuple[Bar, ...] = ()
    normalized_indices: tuple[int, ...] = ()
    rejected: tuple[NormalizationIssue, ...] = ()
    warnings: tuple[NormalizationIssue, ...] = ()

    @model_validator(mode="after")
    def validate_index_mapping(self) -> Self:
        if len(self.normalized) != len(self.normalized_indices):
            raise ValueError("normalized_indices must map every normalized Bar")
        return self


class IngestionRequest(DomainModel):
    """One explicit left-closed, right-open ingestion batch request."""

    ingestion_id: UUID = Field(default_factory=uuid4)
    source: NonEmptyStr
    exchange: NonEmptyStr
    timeframe: Timeframe
    start: UtcDateTime
    end: UtcDateTime
    policy: IngestionPolicy = IngestionPolicy.STRICT
    requested_symbols: tuple[NonEmptyStr, ...] = ()

    @field_validator("exchange")
    @classmethod
    def normalize_exchange(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("requested_symbols")
    @classmethod
    def normalize_symbols(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(dict.fromkeys(symbol.strip() for symbol in value))

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.start >= self.end:
            raise ValueError("start must be earlier than end")
        return self


class IngestionResult(DomainModel):
    """Complete immutable terminal batch outcome rather than a boolean."""

    ingestion_id: UUID
    status: IngestionStatus
    source: NonEmptyStr
    received_records: int = Field(ge=0)
    normalized_records: int = Field(ge=0)
    rejected_records: int = Field(ge=0)
    written_records: int = Field(ge=0)
    skipped_records: int = Field(ge=0)
    files_written: int = Field(ge=0)
    started_at: UtcDateTime
    finished_at: UtcDateTime
    issues: tuple[NormalizationIssue, ...] = ()

    @model_validator(mode="after")
    def validate_terminal_result(self) -> Self:
        if self.status in {IngestionStatus.PENDING, IngestionStatus.RUNNING}:
            raise ValueError("IngestionResult must have a terminal status")
        if self.finished_at < self.started_at:
            raise ValueError("finished_at must not be earlier than started_at")
        return self
