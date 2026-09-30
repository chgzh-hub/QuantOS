"""Side-effect-free M4 execution boundaries; no adapter implementation exists."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol
from uuid import UUID

from quantos.core.models import Order
from quantos.execution.models import (
    ExecutionAttempt,
    ExecutionAuditRecord,
    ExecutionPolicy,
    ExecutionRequest,
    ExecutionStartBundle,
)
from quantos.recovery.models import RecoveryReadiness
from quantos.risk.authorization import ExecutionAuthorityIdentity
from quantos.risk.execution_handoff import ExecutionAuthorizationEnvelope


class ExecutionStartBundleRepository(Protocol):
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
    ) -> ExecutionStartBundle: ...

    async def get_by_attempt_id(
        self, attempt_id: UUID
    ) -> ExecutionStartBundle | None: ...

    async def get_by_execution_request_id(
        self, execution_request_id: UUID
    ) -> ExecutionStartBundle | None: ...

    async def get_by_authorization_id(
        self, authorization_id: UUID
    ) -> ExecutionStartBundle | None: ...

    async def list_by_correlation_id(
        self, correlation_id: UUID
    ) -> tuple[ExecutionStartBundle, ...]: ...


class OrderFactory(Protocol):
    """Future pure conversion from an authorized request to the core Order."""

    def create_order(
        self, *, request: ExecutionRequest, policy: ExecutionPolicy
    ) -> Order: ...


class BrokerAdapter(Protocol):
    """Future broker-neutral boundary; M4-01 supplies no implementation."""

    async def submit_order(self, order: Order) -> str: ...

    async def cancel_order(self, broker_order_id: str) -> None: ...

    async def get_order_status(self, broker_order_id: str) -> str: ...


class DisabledOrderFactory:
    """Explicitly proves that M4-01 cannot create a production Order."""

    def create_order(
        self, *, request: ExecutionRequest, policy: ExecutionPolicy
    ) -> Order:
        del request, policy
        raise RuntimeError("ORDER_FACTORY_NOT_ENABLED")


class ExecutionReadRepository(Protocol):
    async def get_attempt(self, attempt_id: UUID) -> ExecutionAttempt | None: ...

    async def get_audit(self, attempt_id: UUID) -> ExecutionAuditRecord | None: ...
