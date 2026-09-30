"""Safe broker submission and reconciliation application services."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from quantos.core.enums import OrderStatus
from quantos.execution.broker_submission import (
    BrokerAdapter,
    BrokerAdapterCallError,
    BrokerSubmissionError,
    BrokerSubmissionErrorCode,
    BrokerSubmissionPolicy,
    BrokerSubmissionRequest,
    OrderSubmissionBundle,
    SubmissionState,
)
from quantos.execution.order_lifecycle import OrderLifecycleCommand
from quantos.execution.order_service import OrderLifecycleService
from quantos.persistence.repositories.broker_submission import (
    SQLAlchemyBrokerSubmissionRepository,
)
from quantos.persistence.repositories.order_lifecycle import (
    SQLAlchemyOrderLifecycleRepository,
)


class BrokerSubmissionService:
    def __init__(
        self,
        *,
        repository: SQLAlchemyBrokerSubmissionRepository,
        order_repository: SQLAlchemyOrderLifecycleRepository,
    ) -> None:
        self._repository = repository
        self._order_repository = order_repository
        self._order_service = OrderLifecycleService(order_repository)

    async def submit(
        self,
        *,
        order_id: UUID,
        adapter: BrokerAdapter,
        policy: BrokerSubmissionPolicy,
        effective_at: datetime,
    ) -> OrderSubmissionBundle:
        existing = await self._repository.get_by_order_id(order_id)
        if existing is None:
            order = await self._order_repository.get_by_order_id(order_id)
            if order is None:
                raise BrokerSubmissionError(
                    BrokerSubmissionErrorCode.SUBMISSION_STATE_DIVERGENCE
                )
            request = BrokerSubmissionRequest.create(
                order=order,
                adapter=adapter.identity,
                policy=policy,
                created_at=effective_at,
            )
            bundle = await self._repository.prepare(
                request=request, adapter=adapter.identity, policy=policy
            )
        else:
            bundle = existing
            self._validate_existing(bundle, adapter, policy)
        if bundle.record.state in {
            SubmissionState.SUBMITTED,
            SubmissionState.REJECTED,
            SubmissionState.AMBIGUOUS,
        }:
            await self._validate_local_state(bundle)
            return bundle
        bundle, should_send = await self._repository.begin_send(
            bundle.record.submission_record_id, effective_at=effective_at
        )
        if not should_send:
            await self._validate_local_state(bundle)
            return bundle
        try:
            result = await adapter.submit_order(bundle.request)
        except BrokerAdapterCallError as error:
            return await self._repository.record_error(
                bundle.record.submission_record_id,
                error=error,
                effective_at=effective_at,
            )
        bundle = await self._repository.apply_result(
            bundle.record.submission_record_id,
            result=result,
            adapter=adapter.identity,
            effective_at=effective_at,
        )
        await self._transition_order(bundle, effective_at)
        return await self._required(order_id)

    async def _transition_order(
        self, bundle: OrderSubmissionBundle, at: datetime
    ) -> None:
        if bundle.record.state not in {
            SubmissionState.SUBMITTED,
            SubmissionState.REJECTED,
        }:
            return
        target = (
            OrderStatus.SUBMITTED
            if bundle.record.state is SubmissionState.SUBMITTED
            else OrderStatus.REJECTED
        )
        fallback_identity = (
            f"broker-submission:{bundle.record.submission_record_id}:{target.value}"
        )
        await self._order_service.transition(
            OrderLifecycleCommand.create(
                event_identity=(
                    bundle.events[-1].audit.lifecycle_event_identity
                    or fallback_identity
                ),
                order_id=bundle.record.order_id,
                execution_attempt_id=bundle.request.execution_attempt_id,
                target_status=target,
                cumulative_filled_quantity=Decimal("0"),
                effective_at=at,
                reason_code=f"BROKER_{target.value.upper()}",
            )
        )

    async def _validate_local_state(self, bundle: OrderSubmissionBundle) -> None:
        order = await self._order_repository.get_by_order_id(bundle.record.order_id)
        if order is None:
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.SUBMISSION_STATE_DIVERGENCE
            )
        expected = {
            SubmissionState.SUBMITTED: OrderStatus.SUBMITTED,
            SubmissionState.REJECTED: OrderStatus.REJECTED,
        }.get(bundle.record.state, OrderStatus.CREATED)
        if order.current_order.status is not expected:
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.SUBMISSION_STATE_DIVERGENCE
            )

    @staticmethod
    def _validate_existing(
        bundle: OrderSubmissionBundle,
        adapter: BrokerAdapter,
        policy: BrokerSubmissionPolicy,
    ) -> None:
        if bundle.request.adapter_identity_hash != adapter.identity.identity_hash:
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.ADAPTER_AUTHORITY_MISMATCH
            )
        if bundle.request.submission_policy_hash != policy.policy_hash:
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.SUBMISSION_POLICY_MISMATCH
            )

    async def _required(self, order_id: UUID) -> OrderSubmissionBundle:
        bundle = await self._repository.get_by_order_id(order_id)
        if bundle is None:
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.SUBMISSION_STATE_DIVERGENCE
            )
        await self._validate_local_state(bundle)
        return bundle


class SubmissionReconciliationService(BrokerSubmissionService):
    async def reconcile(
        self,
        *,
        order_id: UUID,
        adapter: BrokerAdapter,
        policy: BrokerSubmissionPolicy,
        effective_at: datetime,
    ) -> OrderSubmissionBundle:
        bundle = await self._required_for_reconciliation(order_id, adapter, policy)
        lookup = await adapter.get_order_status(bundle.request.client_order_id)
        bundle = await self._repository.apply_lookup(
            bundle.record.submission_record_id,
            lookup=lookup,
            adapter=adapter.identity,
            effective_at=effective_at,
        )
        await self._transition_order(bundle, effective_at)
        return await self._required(order_id)

    async def _required_for_reconciliation(
        self, order_id: UUID, adapter: BrokerAdapter, policy: BrokerSubmissionPolicy
    ) -> OrderSubmissionBundle:
        bundle = await self._repository.get_by_order_id(order_id)
        if bundle is None:
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.SUBMISSION_RECONCILIATION_REQUIRED
            )
        self._validate_existing(bundle, adapter, policy)
        if bundle.record.state is not SubmissionState.AMBIGUOUS:
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.SUBMISSION_RECONCILIATION_REQUIRED
            )
        return bundle
