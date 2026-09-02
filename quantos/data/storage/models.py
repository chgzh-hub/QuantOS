"""Immutable metadata and result contracts for the local Bar store."""

from uuid import UUID, uuid4

from pydantic import Field

from quantos.core.enums import Timeframe
from quantos.core.models.base import DomainModel
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.data.quality import DataQualityReport


class DataLineage(DomainModel):
    """Minimal provenance shared by every file from one ingestion operation."""

    lineage_id: UUID = Field(default_factory=uuid4)
    source: NonEmptyStr
    ingestion_id: UUID = Field(default_factory=uuid4)
    created_at: UtcDateTime = Field(default_factory=utc_now)
    schema_version: int = Field(ge=1)
    parent_hash: str | None = None


class BarFileMetadata(DomainModel):
    """Auditable manifest entry for one immutable Parquet file."""

    file_id: UUID = Field(default_factory=uuid4)
    relative_path: NonEmptyStr
    schema_version: int = Field(ge=1)
    exchange: NonEmptyStr
    timeframe: Timeframe
    partition_year: int = Field(ge=1, le=9999)
    partition_month: int = Field(ge=1, le=12)
    start_timestamp: UtcDateTime
    end_timestamp: UtcDateTime
    record_count: int = Field(gt=0)
    created_at: UtcDateTime = Field(default_factory=utc_now)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    source: NonEmptyStr
    lineage_id: UUID
    ingestion_id: UUID


class BarWriteResult(DomainModel):
    """Explicit outcome of an append-only, quality-gated write."""

    files_written: int = Field(ge=0)
    records_written: int = Field(ge=0)
    records_skipped: int = Field(ge=0)
    quality_report: DataQualityReport
    lineage: DataLineage
    file_metadata: tuple[BarFileMetadata, ...] = ()


class StoreValidationResult(DomainModel):
    """Non-repairing integrity report for the complete local store."""

    is_valid: bool
    files_checked: int = Field(ge=0)
    records_checked: int = Field(ge=0)
    issues: tuple[str, ...] = ()


class IngestionReceipt(DomainModel):
    """Manifest-level completion marker distinct from Bar idempotency."""

    ingestion_id: UUID
    source: NonEmptyStr
    completed_at: UtcDateTime = Field(default_factory=utc_now)
    records_written: int = Field(ge=0)
    records_skipped: int = Field(ge=0)


class ManifestDocument(DomainModel):
    """Versioned JSON document written atomically by the single writer."""

    manifest_version: int = 1
    files: tuple[BarFileMetadata, ...] = ()
    completed_ingestions: tuple[IngestionReceipt, ...] = ()
