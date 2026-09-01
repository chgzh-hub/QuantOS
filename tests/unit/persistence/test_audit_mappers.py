"""Round-trip tests for M0-09 audit and idempotency mappers."""

from datetime import datetime, timedelta, timezone

from quantos.core.correlation import new_correlation_id
from quantos.core.enums import AuditAction, AuditEntityType, SystemStateType
from quantos.core.models import AuditRecord, IdempotencyKey, SystemStateRecord
from quantos.persistence.mappers import (
    audit_record_to_domain,
    audit_record_to_orm,
    idempotency_key_to_domain,
    idempotency_key_to_orm,
    system_state_record_to_domain,
    system_state_record_to_orm,
)

NOW = datetime(2026, 9, 1, tzinfo=timezone.utc)


def test_audit_record_mapper_round_trip() -> None:
    entity = AuditRecord(
        correlation_id=new_correlation_id(),
        entity_type=AuditEntityType.ORDER_INTENT,
        entity_id="intent-1",
        action=AuditAction.CREATE,
        timestamp=NOW,
        source="test-suite",
        message="created",
        metadata={"attempt": 1, "safe": True, "note": None},
    )

    assert audit_record_to_domain(audit_record_to_orm(entity)) == entity


def test_system_state_record_mapper_round_trip() -> None:
    entity = SystemStateRecord(
        component="database",
        state=SystemStateType.DEGRADED,
        timestamp=NOW,
        correlation_id=new_correlation_id(),
        reason="maintenance",
    )

    assert system_state_record_to_domain(system_state_record_to_orm(entity)) == entity


def test_idempotency_key_mapper_round_trip() -> None:
    entity = IdempotencyKey(
        scope="external-request",
        key="request-1",
        created_at=NOW,
        expires_at=NOW + timedelta(minutes=5),
        correlation_id=new_correlation_id(),
    )

    assert idempotency_key_to_domain(idempotency_key_to_orm(entity)) == entity
