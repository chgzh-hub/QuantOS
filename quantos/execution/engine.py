"""Application service for deterministic execution starts."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from quantos.execution.interfaces import ExecutionStartBundleRepository
from quantos.execution.models import (
    ExecutionFailureCode,
    ExecutionPolicy,
    ExecutionRequest,
    ExecutionStartBundle,
    ExecutionStartResult,
    ExecutionStartStatus,
)
from quantos.recovery.models import (
    RecoveryMode,
    RecoveryReadiness,
    RecoveryReadinessStatus,
)
from quantos.risk.authorization import ExecutionAuthorityIdentity
from quantos.risk.execution_handoff import (
    ExecutionAuthorizationEnvelope,
    ExecutionEnvironment,
)


class ExecutionEngine:
    """Consumes only durable authorization envelopes, never Strategy output."""

    def __init__(self, repository: ExecutionStartBundleRepository) -> None:
        self._repository = repository

    async def start(
        self,
        *,
        envelope: ExecutionAuthorizationEnvelope,
        policy: ExecutionPolicy,
        correlation_id: UUID,
        current_authority: ExecutionAuthorityIdentity,
        recovery_readiness: RecoveryReadiness,
        current_time: datetime,
        durable_ledger_available: bool = True,
    ) -> ExecutionStartBundle | ExecutionStartResult:
        request = ExecutionRequest.create(
            envelope=envelope,
            policy=policy,
            correlation_id=correlation_id,
            request_timestamp=current_time,
        )
        if policy.environment is ExecutionEnvironment.DISABLED:
            return _blocked(request, ExecutionFailureCode.ENVIRONMENT_DISABLED)
        if policy.environment is not ExecutionEnvironment.SIMULATION:
            return _blocked(
                request, ExecutionFailureCode.ENVIRONMENT_NOT_AUTHORIZED
            )
        if not durable_ledger_available:
            return _blocked(
                request, ExecutionFailureCode.AUTHORIZATION_LEDGER_UNAVAILABLE
            )
        if (
            recovery_readiness.readiness is not RecoveryReadinessStatus.READY
            or recovery_readiness.mode is not RecoveryMode.NORMAL
            or not recovery_readiness.portfolio_recovered
            or not recovery_readiness.risk_ledger_recovered
        ):
            return _blocked(request, ExecutionFailureCode.RECOVERY_NOT_READY)
        return await self._repository.start(
            request=request,
            envelope=envelope,
            policy=policy,
            current_authority=current_authority,
            recovery_readiness=recovery_readiness,
            current_time=current_time,
            durable_ledger_available=durable_ledger_available,
        )


def _blocked(
    request: ExecutionRequest, code: ExecutionFailureCode
) -> ExecutionStartResult:
    return ExecutionStartResult.create(
        status=ExecutionStartStatus.BLOCKED,
        request=request,
        attempt_id=None,
        reason=code.value,
        idempotent_replay=False,
    )
