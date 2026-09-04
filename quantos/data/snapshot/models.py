"""Immutable contracts for reproducible Dataset Snapshots."""

from enum import StrEnum
from pathlib import PurePosixPath
from typing import Self
from uuid import UUID, uuid4

from pydantic import AliasChoices, Field, field_validator, model_validator

from quantos.core.enums import AdjustmentType, Timeframe
from quantos.core.models.base import DomainModel
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.data.contracts import normalize_exchange

DATASET_SNAPSHOT_SCHEMA_VERSION = 1
INSTRUMENT_SNAPSHOT_SCHEMA_VERSION = 1


class DatasetComponentType(StrEnum):
    """Small explicit set of data facts that a snapshot may pin."""

    BAR_FILE = "bar_file"
    TRADING_CALENDAR_FILE = "trading_calendar_file"
    CORPORATE_ACTION_FILE = "corporate_action_file"
    ADJUSTMENT_FACTOR_FILE = "adjustment_factor_file"
    INSTRUMENT_MASTER = "instrument_master"


class SnapshotValidationIssueType(StrEnum):
    """Stable fail-closed validation findings."""

    FILE_MISSING = "file_missing"
    HASH_MISMATCH = "hash_mismatch"
    SCHEMA_MISMATCH = "schema_mismatch"
    RECORD_COUNT_MISMATCH = "record_count_mismatch"
    INSTRUMENT_FINGERPRINT_MISMATCH = "instrument_fingerprint_mismatch"
    SNAPSHOT_HASH_MISMATCH = "snapshot_hash_mismatch"
    SCOPE_MISMATCH = "scope_mismatch"
    UNSAFE_PATH = "unsafe_path"
    INVALID_SNAPSHOT = "invalid_snapshot"


class InstrumentKey(DomainModel):
    """Unambiguous Instrument identity without exchange guessing."""

    symbol: NonEmptyStr
    exchange: str

    @field_validator("exchange")
    @classmethod
    def normalize_key_exchange(cls, value: str) -> str:
        return normalize_exchange(value)


class DatasetSnapshotRequest(DomainModel):
    """Explicit bounded scope for one immutable dataset view."""

    name: NonEmptyStr
    description: str | None = None
    created_by: NonEmptyStr
    instruments: tuple[InstrumentKey, ...] = Field(min_length=1)
    start: UtcDateTime
    end: UtcDateTime
    timeframe: Timeframe
    adjustment: AdjustmentType = AdjustmentType.NONE

    @model_validator(mode="after")
    def validate_scope(self) -> Self:
        if self.start >= self.end:
            raise ValueError("start must be earlier than end")
        identities = {(item.symbol, item.exchange) for item in self.instruments}
        if len(identities) != len(self.instruments):
            raise ValueError("instruments must not contain duplicate identities")
        return self


class DatasetComponent(DomainModel):
    """One content-addressed physical input pinned by a snapshot."""

    component_type: DatasetComponentType
    source: NonEmptyStr
    relative_path: NonEmptyStr
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_name: NonEmptyStr = Field(
        validation_alias=AliasChoices("schema_name", "schema"),
        serialization_alias="schema",
    )
    schema_version: int = Field(ge=1)
    record_count: int = Field(ge=0)
    exchange: str | None = None
    timeframe: Timeframe | None = None
    year: int | None = Field(default=None, ge=1, le=9999)
    adjustment_type: AdjustmentType | None = None
    ingestion_id: UUID | None = None
    lineage_id: UUID | None = None

    @field_validator("relative_path")
    @classmethod
    def validate_relative_path(cls, value: str) -> str:
        path = PurePosixPath(value)
        if path.is_absolute() or ".." in path.parts or "." in path.parts:
            raise ValueError("component path must be a safe relative path")
        return path.as_posix()

    @field_validator("exchange")
    @classmethod
    def normalize_component_exchange(cls, value: str | None) -> str | None:
        return None if value is None else normalize_exchange(value)

    @model_validator(mode="after")
    def validate_component_namespace(self) -> Self:
        if self.component_type is DatasetComponentType.BAR_FILE:
            if self.exchange is None or self.timeframe is None or self.year is None:
                raise ValueError("Bar component requires exchange, timeframe, and year")
        if self.component_type is DatasetComponentType.ADJUSTMENT_FACTOR_FILE:
            if self.adjustment_type not in {
                AdjustmentType.FORWARD,
                AdjustmentType.BACKWARD,
            }:
                raise ValueError("Factor component requires an adjustment direction")
        elif self.adjustment_type is not None:
            raise ValueError("Only Factor components declare adjustment_type")
        return self


class InstrumentMasterFingerprint(DomainModel):
    """Content identity of the frozen Domain Instrument collection."""

    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    record_count: int = Field(ge=1)
    generated_at: UtcDateTime = Field(default_factory=utc_now)


class DatasetSnapshot(DomainModel):
    """Immutable snapshot instance; no update operation exists."""

    snapshot_id: UUID = Field(default_factory=uuid4)
    name: NonEmptyStr
    description: str | None = None
    created_at: UtcDateTime = Field(default_factory=utc_now)
    created_by: NonEmptyStr
    scope: DatasetSnapshotRequest
    components: tuple[DatasetComponent, ...] = Field(min_length=1)
    instrument_fingerprint: InstrumentMasterFingerprint
    snapshot_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_version: int = DATASET_SNAPSHOT_SCHEMA_VERSION


class SnapshotValidationIssue(DomainModel):
    """Non-secret validation issue without file contents."""

    issue_type: SnapshotValidationIssueType
    component_type: DatasetComponentType | None = None
    relative_path: str | None = None
    message: NonEmptyStr


class SnapshotValidationReport(DomainModel):
    """Result of a non-repairing snapshot integrity check."""

    valid: bool
    checked_at: UtcDateTime = Field(default_factory=utc_now)
    issues: tuple[SnapshotValidationIssue, ...] = ()


class DatasetProvenance(DomainModel):
    """Minimal future Research Run link to its exact dataset inputs."""

    snapshot_id: UUID
    snapshot_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: UtcDateTime
    source_components: tuple[DatasetComponent, ...]
    instrument_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
