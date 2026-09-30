"""Atomic PostgreSQL repository for authorization-to-execution starts."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import cast
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.sql import Select

from quantos.db.session import session_scope
from quantos.execution.models import (
    ExecutionAttempt,
    ExecutionAuditRecord,
    ExecutionFailureCode,
    ExecutionPolicy,
    ExecutionRequest,
    ExecutionStartBundle,
    ExecutionStartResult,
    ExecutionStartStatus,
)
from quantos.persistence.models import (
    ExecutionAttemptORM,
    ExecutionAuditRecordORM,
)
from quantos.persistence.repositories.risk_authorization import (
    SQLAlchemyRiskAuthorizationBundleRepository,
)
from quantos.recovery.models import (
    RecoveryMode,
    RecoveryReadiness,
    RecoveryReadinessStatus,
)
from quantos.risk.authorization import (
    AuthorizationConsumptionState,
    AuthorizationEventType,
    ExecutionAuthorityIdentity,
    ExecutionEligibilityStatus,
    RiskAuthorizationEvent,
    check_execution_eligibility,
)
from quantos.risk.execution_handoff import (
    ExecutionAuthorizationEnvelope,
    ExecutionEnvironment,
    ExecutionHandoffError,
    ExecutionHandoffStatus,
)


class ExecutionPersistenceError(RuntimeError):
    """Machine-safe fail-closed persistence or recovery outcome."""

    def __init__(self, code: ExecutionFailureCode) -> None:
        self.code = code
        super().__init__(code.value)


class SQLAlchemyExecutionStartBundleRepository:
    """Consume authorization and create first execution facts in one transaction."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._risk = SQLAlchemyRiskAuthorizationBundleRepository(session_factory)

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self._session_factory) as session:
                yield session
        except ExecutionPersistenceError:
            raise
        except (IntegrityError, SQLAlchemyError, ValidationError, ValueError):
            raise ExecutionPersistenceError(
                ExecutionFailureCode.EXECUTION_TRANSACTION_FAILED
            ) from None

    async def start(
        self,
        *,
        request: ExecutionRequest,
        envelope: ExecutionAuthorizationEnvelope,
        policy: ExecutionPolicy,
        current_authority: ExecutionAuthorityIdentity,
        recovery_readiness: RecoveryReadiness,
        current_time: datetime,
        durable_ledger_available: bool,
    ) -> ExecutionStartBundle:
        self._validate_start_gate(
            request=request,
            envelope=envelope,
            policy=policy,
            recovery_readiness=recovery_readiness,
            durable_ledger_available=durable_ledger_available,
        )
        async with self._session() as session:
            authorization_row = await self._risk._locked_authorization(
                session, request.authorization_id
            )
            recovered = await self._risk._load(
                session, authorization_row, current_time
            )
            existing = await self._by_authorization(
                session, request.authorization_id
            )
            if existing is not None:
                return await self._replay_existing(
                    session=session,
                    row=existing,
                    request=request,
                    consumed=(
                        recovered.state.consumption_state
                        is AuthorizationConsumptionState.CONSUMED
                    ),
                )
            if (
                recovered.state.consumption_state
                is AuthorizationConsumptionState.CONSUMED
            ):
                raise ExecutionPersistenceError(
                    ExecutionFailureCode.CONSUMED_WITHOUT_EXECUTION_FACT
                )
            authorization = recovered.bundle.authorization
            if authorization.correlation_id != request.correlation_id:
                raise ExecutionPersistenceError(
                    ExecutionFailureCode.EXECUTION_IDENTITY_CONFLICT
                )
            eligibility = check_execution_eligibility(
                authorization,
                recovered.state,
                current_authority,
                current_time=current_time,
            )
            if eligibility.status is not ExecutionEligibilityStatus.ELIGIBLE:
                raise ExecutionPersistenceError(
                    _eligibility_failure(eligibility.status)
                )
            try:
                expected_envelope = ExecutionAuthorizationEnvelope.create(
                    recovered=recovered,
                    current_authority=current_authority,
                    recovery_readiness=recovery_readiness,
                    current_time=current_time,
                    durable_ledger_available=durable_ledger_available,
                )
            except ExecutionHandoffError as error:
                raise ExecutionPersistenceError(
                    _handoff_failure(error.status)
                ) from None
            if expected_envelope != envelope or not _request_matches(
                request=request, envelope=envelope, policy=policy
            ):
                raise ExecutionPersistenceError(
                    ExecutionFailureCode.EXECUTION_IDENTITY_CONFLICT
                )

            await self._before_consumption_event(session, request)
            event = RiskAuthorizationEvent.create(
                authorization_id=request.authorization_id,
                event_type=AuthorizationEventType.CONSUMED,
                event_at=current_time,
                authority="execution-foundation:simulation-start",
            )
            session.add(self._risk._event_row(event))
            await session.flush()
            await self._after_consumption_event_before_attempt(session, request)

            attempt = ExecutionAttempt.create(
                request=request, created_at=current_time
            )
            session.add(_attempt_row(request, attempt))
            await session.flush()
            await self._after_attempt_before_audit(session, request)

            audit = ExecutionAuditRecord.create(
                request=request, attempt=attempt, timestamp=current_time
            )
            session.add(_audit_row(audit))
            await session.flush()
            result = ExecutionStartResult.create(
                status=ExecutionStartStatus.STARTED,
                request=request,
                attempt_id=attempt.execution_attempt_id,
                reason="EXECUTION_ATTEMPT_STARTED",
                idempotent_replay=False,
            )
            return ExecutionStartBundle(
                attempt=attempt, audit=audit, result=result
            )

    async def get_by_attempt_id(
        self, attempt_id: UUID
    ) -> ExecutionStartBundle | None:
        async with self._session() as session:
            row = await session.get(ExecutionAttemptORM, attempt_id)
            return None if row is None else await self._load_bundle(session, row)

    async def get_by_execution_request_id(
        self, execution_request_id: UUID
    ) -> ExecutionStartBundle | None:
        statement = select(ExecutionAttemptORM).where(
            ExecutionAttemptORM.execution_request_id == execution_request_id
        )
        return await self._one(statement)

    async def get_by_authorization_id(
        self, authorization_id: UUID
    ) -> ExecutionStartBundle | None:
        statement = select(ExecutionAttemptORM).where(
            ExecutionAttemptORM.authorization_id == authorization_id
        )
        return await self._one(statement)

    async def list_by_correlation_id(
        self, correlation_id: UUID
    ) -> tuple[ExecutionStartBundle, ...]:
        statement = (
            select(ExecutionAttemptORM)
            .where(ExecutionAttemptORM.correlation_id == correlation_id)
            .order_by(
                ExecutionAttemptORM.created_at,
                ExecutionAttemptORM.execution_attempt_id,
            )
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            values = []
            for row in rows:
                values.append(await self._load_bundle(session, row))
            return tuple(values)

    async def _one(
        self, statement: Select[tuple[ExecutionAttemptORM]]
    ) -> ExecutionStartBundle | None:
        async with self._session() as session:
            row = (await session.scalars(statement)).one_or_none()
            return None if row is None else await self._load_bundle(session, row)

    async def _replay_existing(
        self,
        *,
        session: AsyncSession,
        row: ExecutionAttemptORM,
        request: ExecutionRequest,
        consumed: bool,
    ) -> ExecutionStartBundle:
        persisted_request = ExecutionRequest.model_validate(row.request_payload)
        if persisted_request != request:
            raise ExecutionPersistenceError(
                ExecutionFailureCode.EXECUTION_IDENTITY_CONFLICT
            )
        if not consumed:
            raise ExecutionPersistenceError(
                ExecutionFailureCode.EXECUTION_FACT_WITH_UNCONSUMED_AUTHORIZATION
            )
        return await self._load_bundle(session, row)

    async def _load_bundle(
        self, session: AsyncSession, row: ExecutionAttemptORM
    ) -> ExecutionStartBundle:
        audit_statement = select(ExecutionAuditRecordORM).where(
            ExecutionAuditRecordORM.execution_attempt_id
            == row.execution_attempt_id
        )
        audit_row = (await session.scalars(audit_statement)).one_or_none()
        if audit_row is None:
            raise ExecutionPersistenceError(
                ExecutionFailureCode.EXECUTION_TRANSACTION_FAILED
            )
        request = ExecutionRequest.model_validate(row.request_payload)
        attempt = ExecutionAttempt.model_validate(row.attempt_payload)
        audit = ExecutionAuditRecord.model_validate(audit_row.audit_payload)
        result = ExecutionStartResult.create(
            status=ExecutionStartStatus.ALREADY_STARTED,
            request=request,
            attempt_id=attempt.execution_attempt_id,
            reason="EXISTING_SEMANTIC_EXECUTION_ATTEMPT",
            idempotent_replay=True,
        )
        return ExecutionStartBundle(attempt=attempt, audit=audit, result=result)

    @staticmethod
    async def _by_authorization(
        session: AsyncSession, authorization_id: UUID
    ) -> ExecutionAttemptORM | None:
        statement = select(ExecutionAttemptORM).where(
            ExecutionAttemptORM.authorization_id == authorization_id
        )
        return (await session.scalars(statement)).one_or_none()

    @staticmethod
    def _validate_start_gate(
        *,
        request: ExecutionRequest,
        envelope: ExecutionAuthorizationEnvelope,
        policy: ExecutionPolicy,
        recovery_readiness: RecoveryReadiness,
        durable_ledger_available: bool,
    ) -> None:
        if not durable_ledger_available:
            raise ExecutionPersistenceError(
                ExecutionFailureCode.AUTHORIZATION_LEDGER_UNAVAILABLE
            )
        if (
            recovery_readiness.readiness is not RecoveryReadinessStatus.READY
            or recovery_readiness.mode is not RecoveryMode.NORMAL
            or not recovery_readiness.portfolio_recovered
            or not recovery_readiness.risk_ledger_recovered
        ):
            raise ExecutionPersistenceError(ExecutionFailureCode.RECOVERY_NOT_READY)
        if (
            policy.environment is not ExecutionEnvironment.SIMULATION
            or request.environment is not ExecutionEnvironment.SIMULATION
        ):
            raise ExecutionPersistenceError(
                ExecutionFailureCode.ENVIRONMENT_NOT_AUTHORIZED
            )
        if not _request_matches(
            request=request, envelope=envelope, policy=policy
        ):
            raise ExecutionPersistenceError(
                ExecutionFailureCode.EXECUTION_IDENTITY_CONFLICT
            )

    async def _before_consumption_event(
        self, session: AsyncSession, request: ExecutionRequest
    ) -> None:
        """Test seam inside the transaction before authorization consumption."""

    async def _after_consumption_event_before_attempt(
        self, session: AsyncSession, request: ExecutionRequest
    ) -> None:
        """Test seam proving consumption rolls back if attempt creation fails."""

    async def _after_attempt_before_audit(
        self, session: AsyncSession, request: ExecutionRequest
    ) -> None:
        """Test seam proving first fact rolls back if audit creation fails."""


def _request_matches(
    *,
    request: ExecutionRequest,
    envelope: ExecutionAuthorizationEnvelope,
    policy: ExecutionPolicy,
) -> bool:
    return (
        request.authorization_id == envelope.authorization_id
        and request.envelope_hash == envelope.envelope_hash
        and request.order_intent_id == envelope.order_intent_id
        and request.effective_intent_hash == envelope.effective_intent_hash
        and request.effective_intent == envelope.effective_intent
        and request.environment is policy.environment
        and request.execution_policy_hash == policy.policy_hash
    )


def _eligibility_failure(
    status: ExecutionEligibilityStatus,
) -> ExecutionFailureCode:
    if status in {
        ExecutionEligibilityStatus.AUTHORITY_MISMATCH,
        ExecutionEligibilityStatus.REEVALUATION_REQUIRED,
    }:
        return ExecutionFailureCode.AUTHORITY_MISMATCH
    if status is ExecutionEligibilityStatus.ALREADY_CONSUMED:
        return ExecutionFailureCode.AUTHORIZATION_ALREADY_CONSUMED
    return ExecutionFailureCode.AUTHORIZATION_NOT_ELIGIBLE


def _handoff_failure(status: ExecutionHandoffStatus) -> ExecutionFailureCode:
    if status is ExecutionHandoffStatus.LEDGER_UNAVAILABLE:
        return ExecutionFailureCode.AUTHORIZATION_LEDGER_UNAVAILABLE
    if status is ExecutionHandoffStatus.RECOVERY_NOT_READY:
        return ExecutionFailureCode.RECOVERY_NOT_READY
    if status is ExecutionHandoffStatus.AUTHORITY_MISMATCH:
        return ExecutionFailureCode.AUTHORITY_MISMATCH
    return ExecutionFailureCode.AUTHORIZATION_NOT_ELIGIBLE


def _attempt_row(
    request: ExecutionRequest, attempt: ExecutionAttempt
) -> ExecutionAttemptORM:
    return ExecutionAttemptORM(
        execution_attempt_id=attempt.execution_attempt_id,
        execution_request_id=request.execution_request_id,
        execution_request_hash=request.execution_request_hash,
        authorization_id=request.authorization_id,
        correlation_id=request.correlation_id,
        effective_intent_hash=request.effective_intent_hash,
        envelope_hash=request.envelope_hash,
        environment=attempt.environment.value,
        state=attempt.state.value,
        attempt_hash=attempt.attempt_hash,
        request_payload=_json_model(request),
        attempt_payload=_json_model(attempt),
        created_at=attempt.created_at,
    )


def _audit_row(audit: ExecutionAuditRecord) -> ExecutionAuditRecordORM:
    return ExecutionAuditRecordORM(
        execution_audit_id=audit.execution_audit_id,
        execution_attempt_id=audit.execution_attempt_id,
        execution_request_id=audit.execution_request_id,
        authorization_id=audit.authorization_id,
        environment=audit.environment.value,
        eligibility_result=audit.eligibility_result,
        consumption_result=audit.consumption_result,
        reason_code=audit.reason_code,
        audit_hash=audit.audit_hash,
        audit_payload=_json_model(audit),
        created_at=audit.timestamp,
    )


def _json_model(value: BaseModel) -> dict[str, object]:
    return cast(dict[str, object], json.loads(value.model_dump_json()))
