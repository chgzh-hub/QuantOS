"""PostgreSQL integration for durable cancellation and reconciliation."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from decimal import Decimal
from typing import cast

from quantos.config import Settings
from quantos.core.enums import OrderStatus
from quantos.db import create_database_resources
from quantos.execution.broker_cancellation import (
    BrokerCancelPolicy,
    BrokerOrderState,
    CancelState,
    OrderCancelBundle,
    ReconciliationAction,
)
from quantos.execution.broker_submission import (
    BrokerSubmissionPolicy,
    OrderSubmissionBundle,
)
from quantos.execution.cancellation_service import (
    CancelReconciliationService,
    OrderCancellationService,
)
from quantos.execution.fake_cancellation_broker import (
    FakeBrokerCancellationAdapter,
    FakeCancelMode,
)
from quantos.execution.fill_service import FillIngestionService
from quantos.execution.order_lifecycle import OrderLifecycleCommand
from quantos.execution.order_service import OrderLifecycleService
from quantos.execution.submission_service import BrokerSubmissionService
from quantos.persistence.repositories.broker_cancellation import (
    SQLAlchemyBrokerCancellationRepository,
)
from quantos.persistence.repositories.broker_fill import SQLAlchemyFillTradeRepository
from quantos.persistence.repositories.broker_submission import (
    SQLAlchemyBrokerSubmissionRepository,
)
from quantos.persistence.repositories.order_lifecycle import (
    SQLAlchemyOrderLifecycleRepository,
)
from quantos.risk.limit_synthetic import SYNTHETIC_LIMIT_NOW
from tests.integration.persistence.test_broker_fill import (
    _clear_all,
    _fill,
    _foundation,
)
from tests.integration.persistence.test_order_lifecycle import _create, _setup


def _services(resources, mode: FakeCancelMode, seconds: int = 10):  # type: ignore[no-untyped-def]
    orders = SQLAlchemyOrderLifecycleRepository(resources.session_factory)
    repository = SQLAlchemyBrokerCancellationRepository(resources.session_factory)
    submissions = SQLAlchemyBrokerSubmissionRepository(resources.session_factory)
    adapter = FakeBrokerCancellationAdapter(
        mode=mode, clock=SYNTHETIC_LIMIT_NOW + timedelta(seconds=seconds)
    )
    policy = BrokerCancelPolicy.create_testing(
        version="1.0.0", adapter=adapter.identity, created_at=SYNTHETIC_LIMIT_NOW
    )
    service = OrderCancellationService(
        repository=repository,
        order_repository=orders,
        submission_repository=submissions,
    )
    reconciliation = CancelReconciliationService(
        repository=repository,
        order_repository=orders,
        submission_repository=submissions,
    )
    return orders, repository, adapter, policy, service, reconciliation


def test_local_created_cancel_is_durable_and_never_calls_broker(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        await _clear_all(resources.session_factory)
        try:
            values = await _setup(resources.session_factory)
            orders = SQLAlchemyOrderLifecycleRepository(resources.session_factory)
            created = await _create(orders, values)
            _, repository, adapter, policy, service, _ = _services(
                resources, FakeCancelMode.CANCEL_ACCEPT
            )
            result = await service.cancel(
                order_id=created.current_order.order_id,
                adapter=adapter,
                policy=policy,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=3),
            )
            current = await orders.get_by_order_id(created.current_order.order_id)
            recovered = await repository.get_by_order_id(created.current_order.order_id)
            assert result.record.state is CancelState.NOT_NEEDED
            assert (
                current is not None
                and current.current_order.status is OrderStatus.CANCELLED
            )
            assert recovered == result and adapter.cancel_calls == 0
        finally:
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_broker_accept_reject_and_exact_retry_semantics(
    test_database_settings: Settings,
) -> None:
    async def accepted() -> None:
        values = await _foundation(test_database_settings)
        resources, orders, created, *_ = values
        try:
            _, _, adapter, policy, service, _ = _services(
                resources, FakeCancelMode.CANCEL_ACCEPT
            )
            await OrderLifecycleService(orders).transition(
                OrderLifecycleCommand.create(
                    event_identity="synthetic-broker-accepted-before-cancel",
                    order_id=created.current_order.order_id,
                    execution_attempt_id=created.link.execution_attempt_id,
                    target_status=OrderStatus.ACCEPTED,
                    cumulative_filled_quantity=Decimal("0"),
                    effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=3),
                    reason_code="SYNTHETIC_BROKER_ACCEPTED",
                )
            )
            first = await service.cancel(
                order_id=created.current_order.order_id,
                adapter=adapter,
                policy=policy,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=10),
            )
            repeat = await service.cancel(
                order_id=created.current_order.order_id,
                adapter=adapter,
                policy=policy,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=11),
            )
            current = await orders.get_by_order_id(created.current_order.order_id)
            assert (
                first.record.state is CancelState.CANCELLED
                and repeat.record.state is CancelState.CANCELLED
            )
            assert adapter.cancel_calls == 1
            assert (
                current is not None
                and current.current_order.status is OrderStatus.CANCELLED
            )
        finally:
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    async def rejected() -> None:
        values = await _foundation(test_database_settings)
        resources, orders, created, *_ = values
        try:
            _, _, adapter, policy, service, _ = _services(
                resources, FakeCancelMode.CANCEL_REJECT
            )
            result = await service.cancel(
                order_id=created.current_order.order_id,
                adapter=adapter,
                policy=policy,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=10),
            )
            current = await orders.get_by_order_id(created.current_order.order_id)
            assert result.record.state is CancelState.REJECTED
            assert (
                current is not None
                and current.current_order.status is OrderStatus.SUBMITTED
            )
            assert adapter.cancel_calls == 1
        finally:
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(accepted())
    asyncio.run(rejected())


def test_ack_loss_is_ambiguous_and_reconciles_without_second_cancel(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        values = await _foundation(test_database_settings)
        resources, orders, created, *_ = values
        try:
            _, repository, adapter, policy, service, reconciliation = _services(
                resources, FakeCancelMode.CANCEL_ACCEPT_THEN_ACK_LOSS
            )
            ambiguous = await service.cancel(
                order_id=created.current_order.order_id,
                adapter=adapter,
                policy=policy,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=10),
            )
            retry = await service.cancel(
                order_id=created.current_order.order_id,
                adapter=adapter,
                policy=policy,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=11),
            )
            resolved = await reconciliation.reconcile(
                order_id=created.current_order.order_id, adapter=adapter, policy=policy
            )
            current = await orders.get_by_order_id(created.current_order.order_id)
            recovered = await repository.get_by_order_id(created.current_order.order_id)
            assert (
                ambiguous.record.state is CancelState.AMBIGUOUS
                and retry.record.state is CancelState.AMBIGUOUS
            )
            assert (
                resolved.record.state is CancelState.CANCELLED and recovered == resolved
            )
            assert (
                resolved.reconciliations[-1].required_action
                is ReconciliationAction.APPLY_CANCEL_TRANSITION
            )
            assert adapter.cancel_calls == 1 and adapter.status_lookup_calls == 1
            assert (
                current is not None
                and current.current_order.status is OrderStatus.CANCELLED
            )
        finally:
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_partial_fill_is_preserved_then_cancelled_and_missing_fills_are_not_fabricated(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        values = await _foundation(test_database_settings)
        (
            resources,
            orders,
            created,
            fill_broker,
            submitted,
            identity,
            fill_policy,
            accounting_policy,
            state,
            instrument,
        ) = values
        try:
            part = created.current_order.quantity / Decimal("4")
            fill = _fill(
                fill_broker,
                submitted,
                created,
                name="before-cancel",
                quantity=part,
                seconds=3,
                sequence=1,
            )
            processed = await FillIngestionService(
                SQLAlchemyFillTradeRepository(resources.session_factory)
            ).ingest(
                fill=fill,
                fill_policy=fill_policy,
                identity_policy=identity,
                prior_state=state,
                instrument=instrument,
                accounting_policy=accounting_policy,
            )
            _, _, adapter, policy, service, _ = _services(
                resources, FakeCancelMode.CANCEL_ACCEPT
            )
            result = await service.cancel(
                order_id=created.current_order.order_id,
                adapter=adapter,
                policy=policy,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=10),
            )
            current = await orders.get_by_order_id(created.current_order.order_id)
            assert result.record.state is CancelState.CANCELLED
            assert (
                current is not None
                and current.current_order.status is OrderStatus.CANCELLED
            )
            assert current.current_order.filled_quantity == part
            assert (
                processed.trade.quantity == part
                and processed.accounting.state.sequence == 1
            )
        finally:
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_failed_before_send_is_the_only_safe_direct_retry(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        values = await _foundation(test_database_settings)
        resources, orders, created, *_ = values
        try:
            _, _, failing, policy, service, _ = _services(
                resources, FakeCancelMode.CANCEL_FAIL_BEFORE_SEND
            )
            failed = await service.cancel(
                order_id=created.current_order.order_id,
                adapter=failing,
                policy=policy,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=10),
            )
            assert failed.record.state is CancelState.FAILED_BEFORE_SEND
            _, _, accepting, same_policy, recovery, _ = _services(
                resources, FakeCancelMode.CANCEL_ACCEPT, seconds=11
            )
            recovered = await recovery.cancel(
                order_id=created.current_order.order_id,
                adapter=accepting,
                policy=same_policy,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=11),
            )
            current = await orders.get_by_order_id(created.current_order.order_id)
            assert recovered.record.state is CancelState.CANCELLED
            assert failing.cancel_calls == 1 and accepting.cancel_calls == 1
            assert (
                current is not None
                and current.current_order.status is OrderStatus.CANCELLED
            )
        finally:
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_concurrent_cancel_has_one_broker_side_effect(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        values = await _foundation(test_database_settings)
        resources, orders, created, *_ = values
        try:
            _, repository, adapter, policy, first, _ = _services(
                resources, FakeCancelMode.CANCEL_ACCEPT
            )
            second = OrderCancellationService(
                repository=SQLAlchemyBrokerCancellationRepository(
                    resources.session_factory
                ),
                order_repository=orders,
                submission_repository=SQLAlchemyBrokerSubmissionRepository(
                    resources.session_factory
                ),
            )
            results = await asyncio.gather(
                first.cancel(
                    order_id=created.current_order.order_id,
                    adapter=adapter,
                    policy=policy,
                    effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=10),
                ),
                second.cancel(
                    order_id=created.current_order.order_id,
                    adapter=adapter,
                    policy=policy,
                    effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=10),
                ),
            )
            durable = await repository.get_by_order_id(created.current_order.order_id)
            current = await orders.get_by_order_id(created.current_order.order_id)
            assert adapter.cancel_calls == 1 and durable is not None
            assert durable.record.state is CancelState.CANCELLED
            assert any(
                x.record.state in {CancelState.AMBIGUOUS, CancelState.CANCELLED}
                for x in results
            )
            assert (
                current is not None
                and current.current_order.status is OrderStatus.CANCELLED
            )
        finally:
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_broker_fill_summary_requires_real_fill_facts(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        values = await _foundation(test_database_settings)
        resources, orders, created, *_ = values
        try:
            _, _, adapter, policy, service, reconciliation = _services(
                resources, FakeCancelMode.CANCEL_UNKNOWN
            )
            ambiguous = await service.cancel(
                order_id=created.current_order.order_id,
                adapter=adapter,
                policy=policy,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=10),
            )
            report = adapter.create_status(
                ambiguous.request,
                BrokerOrderState.FILLED,
                cumulative_filled_quantity=str(created.current_order.quantity),
            )
            adapter.set_order_status(report)
            result = await reconciliation.reconcile(
                order_id=created.current_order.order_id, adapter=adapter, policy=policy
            )
            current = await orders.get_by_order_id(created.current_order.order_id)
            assert (
                result.reconciliations[-1].required_action
                is ReconciliationAction.FETCH_MISSING_FILLS
            )
            assert result.record.state is CancelState.AMBIGUOUS
            assert (
                current is not None
                and current.current_order.status is OrderStatus.SUBMITTED
            )
            assert current.current_order.filled_quantity == 0
            repeated = await reconciliation.reconcile(
                order_id=created.current_order.order_id,
                adapter=adapter,
                policy=policy,
            )
            assert len(repeated.reconciliations) == 2
            assert repeated.record.state is CancelState.AMBIGUOUS
        finally:
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_submit_retry_and_cancel_start_concurrently_remain_consistent(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        values = await _foundation(test_database_settings)
        resources, orders, created, submit_adapter, *_ = values
        try:
            submissions = BrokerSubmissionService(
                repository=SQLAlchemyBrokerSubmissionRepository(
                    resources.session_factory
                ),
                order_repository=orders,
            )
            submit_policy = BrokerSubmissionPolicy.create_testing(
                version="1.0.0", created_at=SYNTHETIC_LIMIT_NOW
            )
            _, _, cancel_adapter, cancel_policy, cancellation, _ = _services(
                resources, FakeCancelMode.CANCEL_ACCEPT
            )
            started = asyncio.Event()

            async def retry_submission() -> OrderSubmissionBundle:
                started.set()
                return await submissions.submit(
                    order_id=created.current_order.order_id,
                    adapter=submit_adapter,
                    policy=submit_policy,
                    effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=10),
                )

            async def start_cancel() -> OrderCancelBundle:
                await started.wait()
                return cast(
                    OrderCancelBundle,
                    await cancellation.cancel(
                        order_id=created.current_order.order_id,
                        adapter=cancel_adapter,
                        policy=cancel_policy,
                        effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=10),
                    ),
                )

            results = await asyncio.gather(
                retry_submission(), start_cancel(), return_exceptions=True
            )
            current = await orders.get_by_order_id(created.current_order.order_id)
            assert any(not isinstance(value, BaseException) for value in results)
            assert submit_adapter.submit_calls == 1
            assert cancel_adapter.cancel_calls == 1
            assert (
                current is not None
                and current.current_order.status is OrderStatus.CANCELLED
            )
        finally:
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_fill_and_cancel_overlap_preserves_partial_fill(
    test_database_settings: Settings,
) -> None:
    class CoordinatedFillRepository(SQLAlchemyFillTradeRepository):
        def __init__(self, factory, lifecycle_applied: asyncio.Event):  # type: ignore[no-untyped-def]
            super().__init__(factory)
            self._lifecycle_applied = lifecycle_applied

        async def _after_lifecycle(self, session, fill) -> None:  # type: ignore[no-untyped-def]
            self._lifecycle_applied.set()
            await asyncio.sleep(0.02)

    async def scenario() -> None:
        values = await _foundation(test_database_settings)
        (
            resources,
            orders,
            created,
            fill_broker,
            submitted,
            identity,
            fill_policy,
            accounting_policy,
            state,
            instrument,
        ) = values
        try:
            part = created.current_order.quantity / Decimal("4")
            fill = _fill(
                fill_broker,
                submitted,
                created,
                name="concurrent-before-cancel",
                quantity=part,
                seconds=3,
                sequence=1,
            )
            lifecycle_applied = asyncio.Event()
            ingestion = FillIngestionService(
                CoordinatedFillRepository(resources.session_factory, lifecycle_applied)
            )
            _, _, cancel_adapter, cancel_policy, cancellation, _ = _services(
                resources, FakeCancelMode.CANCEL_ACCEPT
            )

            async def cancel_after_fill_lifecycle() -> OrderCancelBundle:
                await lifecycle_applied.wait()
                return cast(
                    OrderCancelBundle,
                    await cancellation.cancel(
                        order_id=created.current_order.order_id,
                        adapter=cancel_adapter,
                        policy=cancel_policy,
                        effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=10),
                    ),
                )

            processed, cancelled = await asyncio.gather(
                ingestion.ingest(
                    fill=fill,
                    fill_policy=fill_policy,
                    identity_policy=identity,
                    prior_state=state,
                    instrument=instrument,
                    accounting_policy=accounting_policy,
                ),
                cancel_after_fill_lifecycle(),
            )
            current = await orders.get_by_order_id(created.current_order.order_id)
            assert processed.trade.quantity == part
            assert cancelled.record.state is CancelState.CANCELLED
            assert (
                current is not None
                and current.current_order.status is OrderStatus.CANCELLED
            )
            assert current.current_order.filled_quantity == part
        finally:
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())
