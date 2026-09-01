"""Append-only audit facts without persistence behavior."""

from uuid import UUID, uuid4

from pydantic import Field

from quantos.core.correlation import new_correlation_id
from quantos.core.enums import AuditAction, AuditEntityType
from quantos.core.models.base import DomainModel
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, UtcDateTime

AuditMetadataValue = str | int | bool | None
AuditMetadata = dict[str, AuditMetadataValue]


class AuditRecord(DomainModel):
    """One explicit audit statement; never a serialized domain payload."""

    audit_id: UUID = Field(default_factory=uuid4)
    correlation_id: UUID = Field(default_factory=new_correlation_id)
    entity_type: AuditEntityType
    entity_id: NonEmptyStr
    action: AuditAction
    timestamp: UtcDateTime = Field(default_factory=utc_now)
    source: NonEmptyStr
    message: NonEmptyStr
    metadata: AuditMetadata = Field(default_factory=dict)
