"""PostgreSQL integration for M4-06 chain tracing and recovery audit."""

from __future__ import annotations

import asyncio

from sqlalchemy import delete, func, select

from quantos.config import Settings
from quantos.execution.recovery import (
    ExecutionChainIntegrityChecker,
    ExecutionRecoveryAction,
    ExecutionRecoveryAuditRecord,
    ExecutionRecoveryCoordinator,
    ExecutionRecoveryLookup,
)
from quantos.persistence.models.execution_recovery import (
    ExecutionRecoveryAuditRecordORM,
)
from quantos.persistence.repositories.execution_recovery import (
    SQLAlchemyExecutionRecoveryRepository,
)
from quantos.risk.limit_synthetic import SYNTHETIC_LIMIT_NOW
from tests.integration.persistence.test_broker_fill import _clear_all, _foundation


def test_full_chain_queries_and_append_only_recovery_audit(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        values = await _foundation(test_database_settings)
        resources, _, created, _, submitted, *_ = values
        repository = SQLAlchemyExecutionRecoveryRepository(resources.session_factory)
        try:
            lookups = (
                ExecutionRecoveryLookup(authorization_id=created.link.authorization_id),
                ExecutionRecoveryLookup(
                    execution_request_id=created.link.execution_request_id
                ),
                ExecutionRecoveryLookup(
                    execution_attempt_id=created.link.execution_attempt_id
                ),
                ExecutionRecoveryLookup(order_id=created.current_order.order_id),
                ExecutionRecoveryLookup(
                    client_order_id=submitted.record.client_order_id
                ),
            )
            facts = tuple([await repository.load_facts(lookup) for lookup in lookups])
            assert all(value == facts[0] for value in facts)
            assert facts[0].broker_link_hash == submitted.broker_link.link_hash
            assert ExecutionChainIntegrityChecker().validate(facts[0]) == ()

            _, plan = ExecutionRecoveryCoordinator().inspect(
                facts=facts[0], inspected_at=SYNTHETIC_LIMIT_NOW
            )
            audit = ExecutionRecoveryAuditRecord.create(
                plan=plan,
                issue="CONSISTENT",
                action=ExecutionRecoveryAction.NO_ACTION,
                result="INSPECTED_NO_REPAIR",
                affected_identities=(
                    str(facts[0].authorization_id),
                    str(facts[0].order_id),
                ),
                timestamp=SYNTHETIC_LIMIT_NOW,
            )
            first, second = await asyncio.gather(
                repository.record_audit(audit), repository.record_audit(audit)
            )
            assert first == second == audit
            async with resources.session_factory() as session:
                count = await session.scalar(
                    select(func.count()).select_from(ExecutionRecoveryAuditRecordORM)
                )
            assert count == 1
        finally:
            async with resources.session_factory() as session:
                await session.execute(delete(ExecutionRecoveryAuditRecordORM))
                await session.commit()
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())
