"""Immutable contracts for the local Trading Calendar dataset."""

from enum import StrEnum
from typing import Self
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from quantos.core.enums import AdjustmentType
from quantos.core.models.base import DomainModel
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.data.quality import DataQualityReport
from quantos.data.storage.models import DataLineage, IngestionReceipt

REFERENCE_MANIFEST_SCHEMA_VERSION = 2


class ReferenceSchema(StrEnum):
    """Reference dataset namespaces with independent schema versions."""

    TRADING_SESSIONS = "trading_sessions"
    CORPORATE_ACTIONS = "corporate_actions"
    ADJUSTMENT_FACTORS = "adjustment_factors"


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
    adjustment_type: AdjustmentType | None = None

    @model_validator(mode="after")
    def validate_adjustment_namespace(self) -> Self:
        if self.schema_name is ReferenceSchema.ADJUSTMENT_FACTORS:
            if self.adjustment_type not in {
                AdjustmentType.FORWARD,
                AdjustmentType.BACKWARD,
            }:
                raise ValueError("Adjustment Factor metadata requires a direction.")
        elif self.adjustment_type is not None:
            raise ValueError("Only Adjustment Factor metadata may declare a direction.")
        return self


class ReferenceManifest(DomainModel):
    """Independent atomic manifest for Reference datasets."""

    manifest_version: int = REFERENCE_MANIFEST_SCHEMA_VERSION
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


class ReferenceWriteResult(DomainModel):
    """Explicit strict result shared by Action and Factor datasets."""

    files_written: int = Field(ge=0)
    records_written: int = Field(ge=0)
    records_skipped: int = Field(ge=0)
    quality_report: DataQualityReport
    lineage: DataLineage
    file_metadata: tuple[ReferenceFileMetadata, ...] = ()
