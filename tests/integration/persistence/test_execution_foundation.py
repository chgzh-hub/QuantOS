"""PostgreSQL integration tests for M4-01 atomic execution starts."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from quantos.config import Settings
from quantos.db import create_database_resources
from quantos.execution.models import (
    ExecutionFailureCode,
    ExecutionPolicy,
    ExecutionRequest,
    ExecutionStartBundle,
    ExecutionStartStatus,
)
from quantos.persistence.models import (
    ExecutionAttemptORM,
    ExecutionAuditRecordORM,
    RiskAuditRecordORM,
    RiskAuthorizationEventORM,
    RiskAuthorizationORM,
    RiskEvaluationORM,
)
from quantos.persistence.repositories.execution import (
    ExecutionPersistenceError,
    SQLAlchemyExecutionStartBundleRepository,
)
from quantos.persistence.repositories.risk_authorization import (
    SQLAlchemyRiskAuthorizationBundleRepository,
)
from quantos.recovery.models import RecoveryReadiness
from quantos.risk.authorization import (
    AuthorizationConsumptionState,
    AuthorizationRevocationReason,
)
from quantos.risk.authorization_synthetic import synthetic_authorization_bundle
from quantos.risk.execution_handoff import (
    ExecutionAuthorizationEnvelope,
    ExecutionEnvironment,
)
from quantos.risk.limit_synthetic import SYNTHETIC_LIMIT_NOW


async def _clear(session_factory: object) -> None:
    typed_factory = session_factory
    async with typed_factory() as session:  # type: ignore[operator]
        for model in (
            ExecutionAuditRecordORM,
            ExecutionAttemptORM,
            RiskAuthorizationEventORM,
            RiskAuthorizationORM,
            RiskAuditRecordORM,
            RiskEvaluationORM,
        ):
            await session.execute(delete(model))
        await session.commit()


async def _counts(session_factory: object) -> tuple[int, int, int]:
    typed_factory = session_factory
    async with typed_factory() as session:  # type: ignore[operator]
        values = []
        for model in (
            RiskAuthorizationEventORM,
            ExecutionAttemptORM,
            ExecutionAuditRecordORM,
        ):
            count = await session.scalar(select(func.count()).select_from(model))
            values.append(int(count or 0))
        return values[0], values[1], values[2]


def _readiness() -> RecoveryReadiness:
    return RecoveryReadiness.create(
        postgres_available=True,
        redis_available=True,
        portfolio_recovered=True,
        risk_ledger_recovered=True,
        reconciliation_consistent=True,
        evaluated_at=SYNTHETIC_LIMIT_NOW,
    )


def _policy() -> ExecutionPolicy:
    return ExecutionPolicy.create_testing(
        version="1.0.0",
        environment=ExecutionEnvironment.SIMULATION,
        created_at=SYNTHETIC_LIMIT_NOW,
    )


def _envelope(bundle: object) -> ExecutionAuthorizationEnvelope:
    from quantos.risk.authorization import (
        RecoveredRiskAuthorizationBundle,
        RiskAuthorizationBundle,
        derive_authorization_state,
    )

    typed = RiskAuthorizationBundle.model_validate(bundle)
    recovered = RecoveredRiskAuthorizationBundle(
        bundle=typed,
        events=(),
        state=derive_authorization_state(
            typed.authorization, (), current_time=SYNTHETIC_LIMIT_NOW
        ),
    )
    return ExecutionAuthorizationEnvelope.create(
        recovered=recovered,
        current_authority=typed.authorization.authority_identity,
        recovery_readiness=_readiness(),
        current_time=SYNTHETIC_LIMIT_NOW,
    )


def _request(bundle: object, *, seconds: int = 1) -> ExecutionRequest:
    from quantos.risk.authorization import RiskAuthorizationBundle

    typed = RiskAuthorizationBundle.model_validate(bundle)
    return ExecutionRequest.create(
        envelope=_envelope(typed),
        policy=_policy(),
        correlation_id=typed.authorization.correlation_id,
        request_timestamp=SYNTHETIC_LIMIT_NOW + timedelta(seconds=seconds),
    )


async def _start(
    repository: SQLAlchemyExecutionStartBundleRepository,
    bundle: object,
    *,
    request: ExecutionRequest | None = None,
    current_authority: object | None = None,
) -> ExecutionStartBundle:
    from quantos.risk.authorization import (
        ExecutionAuthorityIdentity,
        RiskAuthorizationBundle,
    )

    typed = RiskAuthorizationBundle.model_validate(bundle)
    authority = (
        typed.authorization.authority_identity
        if current_authority is None
        else ExecutionAuthorityIdentity.model_validate(current_authority)
    )
    return await repository.start(
        request=request or _request(typed),
        envelope=_envelope(typed),
        policy=_policy(),
        current_authority=authority,
        recovery_readiness=_readiness(),
        current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
        durable_ledger_available=True,
    )


class _FailBeforeConsumption(SQLAlchemyExecutionStartBundleRepository):
    async def _before_consumption_event(
        self, session: AsyncSession, request: ExecutionRequest
    ) -> None:
        raise RuntimeError("synthetic pre-consumption failure")


class _FailAfterConsumption(SQLAlchemyExecutionStartBundleRepository):
    async def _after_consumption_event_before_attempt(
        self, session: AsyncSession, request: ExecutionRequest
    ) -> None:
        raise RuntimeError("synthetic mid-transaction failure")


class _FailAfterAttempt(SQLAlchemyExecutionStartBundleRepository):
    async def _after_attempt_before_audit(
        self, session: AsyncSession, request: ExecutionRequest
    ) -> None:
        raise RuntimeError("synthetic audit-boundary failure")


def test_atomic_start_exact_retry_ack_loss_restart_and_queries(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            bundle = synthetic_authorization_bundle("pass")
            risk = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            await risk.persist_bundle(bundle)
            request = _request(bundle)
            repository = SQLAlchemyExecutionStartBundleRepository(
                resources.session_factory
            )
            started = await _start(repository, bundle, request=request)
            assert started.result.status is ExecutionStartStatus.STARTED
            assert await _counts(resources.session_factory) == (1, 1, 1)

            restarted = SQLAlchemyExecutionStartBundleRepository(
                resources.session_factory
            )
            replay = await _start(restarted, bundle, request=request)
            assert replay.result.status is ExecutionStartStatus.ALREADY_STARTED
            assert replay.result.idempotent_replay
            assert replay.attempt == started.attempt
            assert await _counts(resources.session_factory) == (1, 1, 1)
            assert (
                await restarted.get_by_attempt_id(
                    started.attempt.execution_attempt_id
                )
            ) is not None
            assert (
                await restarted.get_by_execution_request_id(
                    request.execution_request_id
                )
            ) is not None
            assert (
                await restarted.get_by_authorization_id(
                    bundle.authorization.authorization_id
                )
            ) is not None
            correlated = await restarted.list_by_correlation_id(
                bundle.authorization.correlation_id
            )
            assert len(correlated) == 1
            recovered = await risk.get_by_authorization_id(
                bundle.authorization.authorization_id,
                current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=2),
            )
            assert recovered is not None
            assert recovered.state.consumption_state is (
                AuthorizationConsumptionState.CONSUMED
            )
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_concurrent_start_has_one_attempt_and_one_consumption(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            bundle = synthetic_authorization_bundle("pass")
            risk = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            await risk.persist_bundle(bundle)
            repository = SQLAlchemyExecutionStartBundleRepository(
                resources.session_factory
            )
            request = _request(bundle)
            results = await asyncio.gather(
                _start(repository, bundle, request=request),
                _start(repository, bundle, request=request),
            )
            assert sorted(item.result.status.value for item in results) == [
                ExecutionStartStatus.ALREADY_STARTED.value,
                ExecutionStartStatus.STARTED.value,
            ]
            assert results[0].attempt == results[1].attempt
            assert await _counts(resources.session_factory) == (1, 1, 1)
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "repository_type",
    [_FailBeforeConsumption, _FailAfterConsumption, _FailAfterAttempt],
)
def test_pre_and_mid_transaction_failure_roll_back_every_fact(
    test_database_settings: Settings,
    repository_type: type[SQLAlchemyExecutionStartBundleRepository],
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            bundle = synthetic_authorization_bundle("pass")
            risk = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            await risk.persist_bundle(bundle)
            repository = repository_type(resources.session_factory)
            with pytest.raises(RuntimeError, match="synthetic"):
                await _start(repository, bundle)
            assert await _counts(resources.session_factory) == (0, 0, 0)
            recovered = await risk.get_by_authorization_id(
                bundle.authorization.authorization_id,
                current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=2),
            )
            assert recovered is not None
            assert recovered.state.consumption_state is (
                AuthorizationConsumptionState.AVAILABLE
            )
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_consumed_without_fact_and_identity_conflict_fail_closed(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            bundle = synthetic_authorization_bundle("pass")
            risk = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            await risk.persist_bundle(bundle)
            await risk.consume(
                bundle.authorization.authorization_id,
                consumed_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
                authority="execution:orphan-synthetic",
            )
            repository = SQLAlchemyExecutionStartBundleRepository(
                resources.session_factory
            )
            with pytest.raises(ExecutionPersistenceError) as orphan:
                await _start(repository, bundle)
            assert orphan.value.code is (
                ExecutionFailureCode.CONSUMED_WITHOUT_EXECUTION_FACT
            )
            assert await _counts(resources.session_factory) == (1, 0, 0)

            await _clear(resources.session_factory)
            await risk.persist_bundle(bundle)
            first = _request(bundle, seconds=1)
            await _start(repository, bundle, request=first)
            conflicting = _request(bundle, seconds=2)
            with pytest.raises(ExecutionPersistenceError) as conflict:
                await _start(repository, bundle, request=conflicting)
            assert conflict.value.code is (
                ExecutionFailureCode.EXECUTION_IDENTITY_CONFLICT
            )
            assert await _counts(resources.session_factory) == (1, 1, 1)
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_authority_changes_revocation_and_modified_intent_are_safe(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            repository = SQLAlchemyExecutionStartBundleRepository(
                resources.session_factory
            )
            risk = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            await _clear(resources.session_factory)
            passed = synthetic_authorization_bundle("pass")
            await risk.persist_bundle(passed)
            changed = passed.authorization.authority_identity.model_copy(
                update={"accounting_state_hash": "f" * 64}
            )
            with pytest.raises(ExecutionPersistenceError) as mismatch:
                await _start(repository, passed, current_authority=changed)
            assert mismatch.value.code is ExecutionFailureCode.AUTHORITY_MISMATCH
            assert await _counts(resources.session_factory) == (0, 0, 0)

            await risk.revoke(
                passed.authorization.authorization_id,
                reason=AuthorizationRevocationReason.POLICY_CHANGED,
                revoked_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
                authority="governance:synthetic",
            )
            with pytest.raises(ExecutionPersistenceError) as revoked:
                await _start(repository, passed)
            assert revoked.value.code is (
                ExecutionFailureCode.AUTHORIZATION_NOT_ELIGIBLE
            )
            assert await _counts(resources.session_factory) == (1, 0, 0)

            await _clear(resources.session_factory)
            modified = synthetic_authorization_bundle("modify")
            await risk.persist_bundle(modified)
            started = await _start(repository, modified)
            assert (
                started.attempt.effective_intent_hash
                == modified.authorization.effective_intent_hash
            )
            assert (
                started.attempt.effective_intent_hash
                != modified.authorization.original_intent_hash
            )
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_execution_fact_without_consumption_is_detected(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            bundle = synthetic_authorization_bundle("pass")
            risk = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            await risk.persist_bundle(bundle)
            repository = SQLAlchemyExecutionStartBundleRepository(
                resources.session_factory
            )
            request = _request(bundle)
            await _start(repository, bundle, request=request)
            async with resources.session_factory() as session:
                await session.execute(delete(RiskAuthorizationEventORM))
                await session.commit()
            with pytest.raises(ExecutionPersistenceError) as anomaly:
                await _start(repository, bundle, request=request)
            assert anomaly.value.code is (
                ExecutionFailureCode.EXECUTION_FACT_WITH_UNCONSUMED_AUTHORIZATION
            )
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())
