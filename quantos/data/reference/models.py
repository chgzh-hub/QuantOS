"""Immutable contracts for the local Trading Calendar dataset."""

from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import Field

from quantos.core.models.base import DomainModel
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.data.quality import DataQualityReport
from quantos.data.storage.models import DataLineage, IngestionReceipt


class ReferenceSchema(StrEnum):
    """Reference dataset namespaces with independent schema versions."""

    TRADING_SESSIONS = "trading_sessions"


class ReferenceFileMetadata(DomainModel):
    """One immutable Reference Manifest file entry."""

    file_id: UUID = Field(default_factory=uuid4)
    relative_path: NonEmptyStr
    schema_name: ReferenceSchema
    schema_version: int = Field(ge=1)
    record_count: int = Field(ge=0)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: UtcDateTime = Field(default_factory=utc_now)
    source: NonEmptyStr
    ingestion_id: UUID
    lineage_id: UUID
    exchange: NonEmptyStr
    partition_year: int = Field(ge=1, le=9999)


class ReferenceManifest(DomainModel):
    """Independent atomic manifest for Reference datasets."""

    manifest_version: int = 1
    files: tuple[ReferenceFileMetadata, ...] = ()
    completed_ingestions: tuple[IngestionReceipt, ...] = ()


class CalendarWriteResult(DomainModel):
    """Explicit outcome for one strict Trading Calendar ingestion."""

    files_written: int = Field(ge=0)
    records_written: int = Field(ge=0)
    records_skipped: int = Field(ge=0)
    quality_report: DataQualityReport
    lineage: DataLineage
    file_metadata: tuple[ReferenceFileMetadata, ...] = ()


class InstrumentIngestionResult(DomainModel):
    """Strict authoritative Instrument batch result."""

    received_records: int = Field(ge=0)
    records_written: int = Field(ge=0)
    quality_report: DataQualityReport
