"""Domain tests for audit, state history, idempotency, and correlation IDs."""

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from quantos.core.correlation import new_correlation_id
from quantos.core.enums import AuditAction, AuditEntityType, SystemStateType
from quantos.core.models import AuditRecord, IdempotencyKey, SystemStateRecord

NOW = datetime(2026, 9, 1, tzinfo=timezone.utc)


def test_correlation_ids_are_uuid_values_and_unique() -> None:
    first = new_correlation_id()
    second = new_correlation_id()

    assert first.version == 4
    assert second.version == 4
    assert first != second


def test_audit_record_accepts_explicit_correlation_and_bounded_metadata() -> None:
    correlation_id = new_correlation_id()
    local_time = datetime(
        2026, 9, 1, 8, 30, tzinfo=timezone(timedelta(hours=8))
    )

    record = AuditRecord(
        correlation_id=correlation_id,
        entity_type=AuditEntityType.ORDER,
        entity_id="order-1",
        action=AuditAction.STATE_CHANGE,
        timestamp=local_time,
        source="test-suite",
        message="state changed",
        metadata={"attempt": 1, "accepted": True, "note": None},
    )

    assert record.correlation_id == correlation_id
    assert record.timestamp == local_time.astimezone(timezone.utc)


def test_audit_metadata_rejects_nested_payloads() -> None:
    with pytest.raises(ValidationError):
        AuditRecord.model_validate(
            {
                "entity_type": AuditEntityType.SYSTEM,
                "entity_id": "quantos-api",
                "action": AuditAction.ERROR,
                "source": "test-suite",
                "message": "invalid metadata",
                "metadata": {"payload": {"nested": "not allowed"}},
            }
        )


@pytest.mark.parametrize(
    "state",
    [SystemStateType.RUNNING, SystemStateType.DEGRADED, SystemStateType.FAILED],
)
def test_system_state_record_supports_required_states(
    state: SystemStateType,
) -> None:
    correlation_id = new_correlation_id()
    record = SystemStateRecord(
        component="quantos-api",
        state=state,
        timestamp=NOW,
        correlation_id=correlation_id,
        reason="explicit test record",
    )

    assert record.state is state
    assert record.timestamp == NOW
    assert record.correlation_id == correlation_id


def test_system_state_rejects_naive_timestamp() -> None:
    with pytest.raises(ValidationError, match="timezone"):
        SystemStateRecord(
            component="database",
            state=SystemStateType.RUNNING,
            timestamp=datetime(2026, 9, 1),
        )


def test_idempotency_key_requires_ordered_aware_expiry() -> None:
    entity = IdempotencyKey(
        scope="signal-processing",
        key="claim-1",
        created_at=NOW,
        expires_at=NOW + timedelta(minutes=5),
    )

    assert entity.expires_at > entity.created_at

    with pytest.raises(ValidationError, match="later"):
        IdempotencyKey(
            scope="signal-processing",
            key="claim-2",
            created_at=NOW,
            expires_at=NOW,
        )

    with pytest.raises(ValidationError, match="timezone"):
        IdempotencyKey(
            scope="signal-processing",
            key="claim-3",
            created_at=NOW,
            expires_at=datetime(2026, 9, 2),
        )
