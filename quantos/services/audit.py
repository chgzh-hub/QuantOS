"""Explicit audit recording with bounded metadata redaction."""

from datetime import datetime
from uuid import UUID

from quantos.core.correlation import new_correlation_id
from quantos.core.enums import AuditAction, AuditEntityType
from quantos.core.models import AuditRecord
from quantos.core.models.audit import AuditMetadata
from quantos.core.time import utc_now
from quantos.persistence.repositories import AuditRepository

REDACTED = "[REDACTED]"
SENSITIVE_METADATA_KEYS = frozenset(
    {"password", "token", "secret", "api_key", "private_key"}
)


def redact_audit_metadata(metadata: AuditMetadata | None) -> AuditMetadata:
    """Redact known sensitive keys without scanning arbitrary message text."""
    if metadata is None:
        return {}
    return {
        key: (
            REDACTED
            if key.strip().casefold().replace("-", "_") in SENSITIVE_METADATA_KEYS
            else value
        )
        for key, value in metadata.items()
    }


class AuditService:
    """Create explicit, sanitized audit facts through an append-only repository."""

    def __init__(self, repository: AuditRepository) -> None:
        self._repository = repository

    async def record(
        self,
        *,
        entity_type: AuditEntityType,
        entity_id: UUID | str,
        action: AuditAction,
        source: str,
        message: str,
        metadata: AuditMetadata | None = None,
        correlation_id: UUID | None = None,
        timestamp: datetime | None = None,
    ) -> AuditRecord:
        """Build and append one audit record without serializing an entity."""
        record = AuditRecord(
            correlation_id=correlation_id or new_correlation_id(),
            entity_type=entity_type,
            entity_id=str(entity_id),
            action=action,
            timestamp=timestamp or utc_now(),
            source=source,
            message=message,
            metadata=redact_audit_metadata(metadata),
        )
        return await self._repository.append(record)
