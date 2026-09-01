"""Real PostgreSQL tests for audit, state history, and atomic idempotency."""

import asyncio
import json
from datetime import timedelta
from uuid import uuid4

from quantos.config import Settings
from quantos.core.correlation import new_correlation_id
from quantos.core.enums import AuditAction, AuditEntityType, SystemStateType
from quantos.core.models import AuditRecord, SystemStateRecord
from quantos.core.time import utc_now
from quantos.db import create_database_resources
from quantos.persistence.repositories import (
    AuditRepository,
    SQLAlchemyAuditRepository,
    SQLAlchemyIdempotencyRepository,
    SQLAlchemySystemStateRepository,
)
from quantos.services import AuditService, IdempotencyService, SystemStateService


def test_audit_repository_is_append_only_and_queries_records(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemyAuditRepository(resources.session_factory)
        correlation_id = new_correlation_id()
        entity_id = f"entity-{uuid4().hex}"
        first_time = utc_now() + timedelta(days=1)
        first = AuditRecord(
            correlation_id=correlation_id,
            entity_type=AuditEntityType.ORDER,
            entity_id=entity_id,
            action=AuditAction.CREATE,
            timestamp=first_time,
            source="integration-test",
            message="created",
            metadata={"attempt": 1},
        )
        second = first.model_copy(
            update={
                "audit_id": uuid4(),
                "action": AuditAction.STATE_CHANGE,
                "timestamp": first_time + timedelta(seconds=1),
                "message": "accepted",
            }
        )
        try:
            await repository.append(first)
            await repository.append(second)
            assert await repository.get_by_id(first.audit_id) == first
            assert await repository.get_by_id(uuid4()) is None
            assert await repository.list_by_correlation_id(correlation_id) == [
                first,
                second,
            ]
            assert await repository.list_by_entity(
                AuditEntityType.ORDER, entity_id
            ) == [first, second]
            assert (await repository.list_recent(limit=1))[0] == second
            assert not hasattr(AuditRepository, "update")
            assert not hasattr(AuditRepository, "delete")
            assert not hasattr(repository, "update")
            assert not hasattr(repository, "delete")
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_system_state_repository_and_service_preserve_history(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemySystemStateRepository(resources.session_factory)
        service = SystemStateService(repository)
        component = f"component-{uuid4().hex}"
        correlation_id = new_correlation_id()
        start = utc_now()
        records = [
            SystemStateRecord(
                component=component,
                state=state,
                timestamp=start + timedelta(seconds=index),
                correlation_id=correlation_id,
                reason=f"state-{index}",
            )
            for index, state in enumerate(
                (
                    SystemStateType.RUNNING,
                    SystemStateType.DEGRADED,
                    SystemStateType.FAILED,
                )
            )
        ]
        try:
            for record in records:
                await service.append(record)
            assert await repository.list_for_component(component) == records
            assert await repository.latest_for_component(component) == records[-1]
            assert await service.latest(component) == records[-1]
            assert records[-1].timestamp.tzinfo is not None
            assert records[-1].correlation_id == correlation_id
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_idempotency_repository_semantics_and_expiry_cleanup(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemyIdempotencyRepository(resources.session_factory)
        service = IdempotencyService(repository)
        scope = f"scope-{uuid4().hex}"
        key = f"key-{uuid4().hex}"
        correlation_id = new_correlation_id()
        now = utc_now()
        try:
            first = await service.acquire(
                scope=scope,
                key=key,
                expires_at=now + timedelta(minutes=2),
                correlation_id=correlation_id,
            )
            duplicate = await service.acquire(
                scope=scope,
                key=key,
                expires_at=now + timedelta(minutes=2),
            )
            other_scope = await service.acquire(
                scope=f"{scope}-other",
                key=key,
                expires_at=now + timedelta(minutes=2),
            )
            other_key = await service.acquire(
                scope=scope,
                key=f"{key}-other",
                expires_at=now + timedelta(minutes=3),
            )

            assert first.acquired is True
            assert duplicate.acquired is False
            assert duplicate.existing_correlation_id == correlation_id
            assert other_scope.acquired is True
            assert other_key.acquired is True
            assert await service.exists(scope, key) is True
            stored = await repository.get(scope, key)
            assert stored is not None
            assert stored.correlation_id == correlation_id

            deleted = await service.cleanup_expired(
                now + timedelta(minutes=2, seconds=30)
            )
            assert deleted == 2
            assert await service.exists(scope, key) is False
            assert await service.exists(scope, f"{key}-other") is True
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_ten_concurrent_idempotency_acquires_have_one_winner(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemyIdempotencyRepository(resources.session_factory)
        scope = f"concurrent-{uuid4().hex}"
        key = f"key-{uuid4().hex}"
        correlation_ids = [new_correlation_id() for _ in range(10)]
        expires_at = utc_now() + timedelta(minutes=5)
        try:
            results = await asyncio.gather(
                *(
                    repository.acquire(scope, key, expires_at, correlation_id)
                    for correlation_id in correlation_ids
                )
            )
            winners = [
                correlation_id
                for correlation_id, result in zip(correlation_ids, results, strict=True)
                if result.acquired
            ]
            assert len(winners) == 1
            assert sum(result.acquired for result in results) == 1
            assert all(
                result.existing_correlation_id == winners[0]
                for result in results
                if not result.acquired
            )
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_audit_service_redacts_sensitive_metadata_before_database(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemyAuditRepository(resources.session_factory)
        service = AuditService(repository)
        raw_values = {
            "password": "password-value",
            "token": "token-value",
            "secret": "secret-value",
            "api_key": "api-key-value",
            "private_key": "private-key-value",
        }
        try:
            record = await service.record(
                entity_type=AuditEntityType.SYSTEM,
                entity_id="quantos-api",
                action=AuditAction.STATE_CHANGE,
                source="integration-test",
                message="safe explicit message",
                metadata={**raw_values, "safe": "visible"},
            )
            restored = await repository.get_by_id(record.audit_id)
            assert restored is not None
            serialized = json.dumps(restored.metadata)
            assert all(value not in serialized for value in raw_values.values())
            assert all(
                restored.metadata[key] == "[REDACTED]" for key in raw_values
            )
            assert restored.metadata["safe"] == "visible"
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())
