"""Unit tests for M0-09 service-level safety behavior."""

import asyncio
from datetime import datetime, timedelta, timezone
from typing import cast
from unittest.mock import AsyncMock, MagicMock

import pytest

from quantos.core.enums import AuditAction, AuditEntityType
from quantos.core.models import AuditRecord
from quantos.persistence.repositories import AuditRepository, IdempotencyRepository
from quantos.services import AuditService, IdempotencyService, redact_audit_metadata

NOW = datetime(2026, 9, 1, tzinfo=timezone.utc)


def test_redact_audit_metadata_covers_required_sensitive_keys() -> None:
    sanitized = redact_audit_metadata(
        {
            "password": "password-value",
            "token": "token-value",
            "secret": "secret-value",
            "api_key": "api-key-value",
            "private_key": "private-key-value",
            "safe": "visible",
        }
    )

    assert sanitized == {
        "password": "[REDACTED]",
        "token": "[REDACTED]",
        "secret": "[REDACTED]",
        "api_key": "[REDACTED]",
        "private_key": "[REDACTED]",
        "safe": "visible",
    }


def test_audit_service_builds_explicit_record_without_payload_serialization() -> None:
    repository_mock = MagicMock()
    repository_mock.append = AsyncMock(side_effect=lambda record: record)
    service = AuditService(cast(AuditRepository, repository_mock))

    record = asyncio.run(
        service.record(
            entity_type=AuditEntityType.SYSTEM,
            entity_id="quantos-api",
            action=AuditAction.STATE_CHANGE,
            source="test-suite",
            message="running",
            metadata={"token": "raw-value", "safe": 1},
            timestamp=NOW,
        )
    )

    assert isinstance(record, AuditRecord)
    assert record.metadata == {"token": "[REDACTED]", "safe": 1}
    repository_mock.append.assert_awaited_once_with(record)


def test_idempotency_service_rejects_obvious_credentials_before_repository() -> None:
    repository_mock = MagicMock()
    repository_mock.acquire = AsyncMock()
    service = IdempotencyService(cast(IdempotencyRepository, repository_mock))

    with pytest.raises(ValueError, match="credential"):
        asyncio.run(
            service.acquire(
                scope="external-request",
                key="Authorization: Bearer unsafe-value",
                expires_at=NOW + timedelta(minutes=5),
            )
        )

    repository_mock.acquire.assert_not_awaited()
