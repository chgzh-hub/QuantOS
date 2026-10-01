"""Application services for safe cancellation and fact-first reconciliation."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from quantos.core.enums import OrderStatus
from quantos.execution.broker_cancellation import (
    BrokerCancellationAdapter,
    BrokerCancelPolicy,
    BrokerCancelRequest,
    CancelAdapterCallError,
    CancelErrorCode,
    CancelProcessingError,
    CancelState,
    ExecutionReconciliationIntegrityChecker,
    OrderCancelBundle,
    ReconciliationAction,
)
from quantos.execution.order_lifecycle import OrderLifecycleCommand
from quantos.execution.order_service import OrderLifecycleService
from quantos.persistence.repositories.broker_cancellation import (
    SQLAlchemyBrokerCancellationRepository,
)
from quantos.persistence.repositories.broker_submission import (
    SQLAlchemyBrokerSubmissionRepository,
)
from quantos.persistence.repositories.order_lifecycle import (
    SQLAlchemyOrderLifecycleRepository,
)

TERMINAL = frozenset({OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.REJECTED})
BROKER_CANCELLABLE = frozenset(
    {
        OrderStatus.SUBMITTED,
        OrderStatus.ACCEPTED,
        OrderStatus.PARTIALLY_FILLED,
    }
)


class OrderCancellationService:
    def __init__(
        self,
        *,
        repository: SQLAlchemyBrokerCancellationRepository,
        order_repository: SQLAlchemyOrderLifecycleRepository,
        submission_repository: SQLAlchemyBrokerSubmissionRepository,
    ) -> None:
        self._repository = repository
        self._orders = order_repository
        self._submissions = submission_repository
        self._lifecycle = OrderLifecycleService(order_repository)
        self._integrity = ExecutionReconciliationIntegrityChecker()

    async def cancel(
        self,
        *,
        order_id: UUID,
        adapter: BrokerCancellationAdapter,
        policy: BrokerCancelPolicy,
        effective_at: datetime,
    ) -> OrderCancelBundle:
        existing = await self._repository.get_by_order_id(order_id)
        if existing is not None:
            self._validate_authority(existing, adapter, policy)
            if existing.record.state in {
                CancelState.CANCELLED,
                CancelState.REJECTED,
                CancelState.AMBIGUOUS,
                CancelState.NOT_NEEDED,
            }:
                await self._repair_lifecycle(existing, effective_at)
                return await self._required(order_id)
            bundle = existing
        else:
            order = await self._orders.get_by_order_id(order_id)
            if order is None:
                raise CancelProcessingError(CancelErrorCode.CANCEL_NOT_ALLOWED)
            if order.current_order.status in TERMINAL:
                raise CancelProcessingError(CancelErrorCode.CANCEL_ALREADY_FINAL)
            submission = await self._submissions.get_by_order_id(order_id)
            if order.current_order.status is OrderStatus.CREATED:
                if submission is not None:
                    raise CancelProcessingError(CancelErrorCode.CANCEL_STATE_DIVERGENCE)
                broker_submission = None
            elif order.current_order.status in BROKER_CANCELLABLE:
                if submission is None or submission.broker_link is None:
                    raise CancelProcessingError(
                        CancelErrorCode.CANCEL_RECONCILIATION_REQUIRED
                    )
                broker_submission = submission
            else:
                raise CancelProcessingError(CancelErrorCode.CANCEL_NOT_ALLOWED)
            request = BrokerCancelRequest.create(
                order_id=order_id,
                execution_attempt_id=order.link.execution_attempt_id,
                execution_request_id=order.link.execution_request_id,
                authorization_id=order.link.authorization_id,
                adapter=adapter.identity,
                policy=policy,
                created_at=effective_at,
                submission=broker_submission,
            )
            bundle = await self._repository.prepare(
                request=request, adapter=adapter.identity, policy=policy
            )
            if request.local_only:
                await self._repair_lifecycle(bundle, effective_at)
                return await self._required(order_id)
        bundle, should_send = await self._repository.begin_send(
            bundle.record.cancel_record_id, at=effective_at
        )
        if not should_send:
            return bundle
        try:
            result = await adapter.cancel_order(bundle.request)
        except CancelAdapterCallError as error:
            return await self._repository.record_error(
                bundle.record.cancel_record_id, error=error, at=effective_at
            )
        bundle = await self._repository.apply_result(
            bundle.record.cancel_record_id, result=result, at=effective_at
        )
        await self._repair_lifecycle(bundle, effective_at)
        return await self._required(order_id)

    async def _repair_lifecycle(self, bundle: OrderCancelBundle, at: datetime) -> None:
        if bundle.record.state not in {CancelState.CANCELLED, CancelState.NOT_NEEDED}:
            return
        order = await self._orders.get_by_order_id(bundle.record.order_id)
        if order is None:
            raise CancelProcessingError(CancelErrorCode.CANCEL_STATE_DIVERGENCE)
        if order.current_order.status is OrderStatus.CANCELLED:
            return
        if order.current_order.status in {OrderStatus.FILLED, OrderStatus.REJECTED}:
            raise CancelProcessingError(CancelErrorCode.BROKER_LOCAL_ORDER_DIVERGENCE)
        identity = (
            f"local-cancel:{bundle.record.cancel_record_id}"
            if bundle.record.state is CancelState.NOT_NEEDED
            else f"broker-cancel:{bundle.record.cancel_record_id}"
        )
        await self._lifecycle.transition(
            OrderLifecycleCommand.create(
                event_identity=identity,
                order_id=bundle.record.order_id,
                execution_attempt_id=bundle.request.execution_attempt_id,
                target_status=OrderStatus.CANCELLED,
                cumulative_filled_quantity=order.current_order.filled_quantity,
                effective_at=bundle.record.cancel_effective_at or at,
                reason_code="LOCAL_CANCELLED"
                if bundle.record.state is CancelState.NOT_NEEDED
                else "BROKER_CANCEL_CONFIRMED",
            )
        )

    @staticmethod
    def _validate_authority(
        bundle: OrderCancelBundle,
        adapter: BrokerCancellationAdapter,
        policy: BrokerCancelPolicy,
    ) -> None:
        if (
            bundle.request.adapter_identity_hash != adapter.identity.identity_hash
            or bundle.request.cancel_policy_hash != policy.cancel_policy_hash
        ):
            raise CancelProcessingError(CancelErrorCode.CANCEL_IDENTITY_CONFLICT)

    async def _required(self, order_id: UUID) -> OrderCancelBundle:
        bundle = await self._repository.get_by_order_id(order_id)
        if bundle is None:
            raise CancelProcessingError(CancelErrorCode.CANCEL_STATE_DIVERGENCE)
        order = await self._orders.get_by_order_id(order_id)
        if order is None:
            raise CancelProcessingError(CancelErrorCode.CANCEL_STATE_DIVERGENCE)
        submission = await self._submissions.get_by_order_id(order_id)
        self._integrity.validate_cross_layer(
            bundle,
            submission=submission,
            local_status=order.current_order.status,
            local_filled_quantity=order.current_order.filled_quantity,
        )
        return bundle


class CancelReconciliationService(OrderCancellationService):
    async def reconcile(
        self,
        *,
        order_id: UUID,
        adapter: BrokerCancellationAdapter,
        policy: BrokerCancelPolicy,
    ) -> OrderCancelBundle:
        bundle = await self._required(order_id)
        self._validate_authority(bundle, adapter, policy)
        if bundle.record.state is not CancelState.AMBIGUOUS:
            raise CancelProcessingError(CancelErrorCode.CANCEL_RECONCILIATION_REQUIRED)
        order = await self._orders.get_by_order_id(order_id)
        if order is None:
            raise CancelProcessingError(CancelErrorCode.CANCEL_STATE_DIVERGENCE)
        report = await adapter.get_broker_order_status(bundle.request)
        bundle, comparison = await self._repository.apply_reconciliation(
            bundle.record.cancel_record_id,
            report=report,
            local_status=order.current_order.status,
            local_filled=order.current_order.filled_quantity,
        )
        if comparison.required_action is ReconciliationAction.APPLY_CANCEL_TRANSITION:
            await self._repair_lifecycle(bundle, report.observed_at)
        return await self._required(order_id)


class BrokerOrderReconciliationService(CancelReconciliationService):
    """Explicit broker/local order-status reconciliation facade."""
