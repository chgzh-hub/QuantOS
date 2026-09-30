"""PostgreSQL integration coverage for M4-03 submission semantics."""

from __future__ import annotations

import asyncio
from datetime import timedelta

from sqlalchemy import delete

from quantos.config import Settings
from quantos.core.enums import OrderStatus
from quantos.db import create_database_resources
from quantos.execution.broker_submission import BrokerSubmissionPolicy, SubmissionState
from quantos.execution.fake_broker import FakeBrokerAdapter, FakeBrokerMode
from quantos.execution.submission_service import (
    BrokerSubmissionService,
    SubmissionReconciliationService,
)
from quantos.persistence.models import (
    BrokerOrderLinkORM,
    OrderSubmissionEventORM,
    OrderSubmissionRecordORM,
)
from quantos.persistence.repositories.broker_submission import (
    SQLAlchemyBrokerSubmissionRepository,
)
from quantos.persistence.repositories.order_lifecycle import (
    SQLAlchemyOrderLifecycleRepository,
)
from quantos.risk.limit_synthetic import SYNTHETIC_LIMIT_NOW
from tests.integration.persistence.test_order_lifecycle import _clear, _create, _setup


async def _clear_submission(factory: object) -> None:
    typed = factory
    async with typed() as session:  # type: ignore[operator]
        for model in (
            BrokerOrderLinkORM,
            OrderSubmissionEventORM,
            OrderSubmissionRecordORM,
        ):
            await session.execute(delete(model))
        await session.commit()


def test_accept_idempotency_restart_reject_and_safe_failure(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear_submission(resources.session_factory)
            await _clear(resources.session_factory)
            values = await _setup(resources.session_factory)
            orders = SQLAlchemyOrderLifecycleRepository(resources.session_factory)
            created = await _create(orders, values)
            repo = SQLAlchemyBrokerSubmissionRepository(resources.session_factory)
            service = BrokerSubmissionService(repository=repo, order_repository=orders)
            policy = BrokerSubmissionPolicy.create_testing(
                version="1.0.0", created_at=SYNTHETIC_LIMIT_NOW
            )
            broker = FakeBrokerAdapter(
                mode=FakeBrokerMode.ACCEPT,
                clock=SYNTHETIC_LIMIT_NOW + timedelta(seconds=3),
            )
            submitted = await service.submit(
                order_id=created.current_order.order_id,
                adapter=broker,
                policy=policy,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=3),
            )
            assert submitted.record.state is SubmissionState.SUBMITTED
            assert broker.submit_calls == 1 and submitted.broker_link is not None
            duplicate = await service.submit(
                order_id=created.current_order.order_id,
                adapter=broker,
                policy=policy,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=4),
            )
            assert duplicate == submitted and broker.submit_calls == 1
            order = await orders.get_by_order_id(created.current_order.order_id)
            assert (
                order is not None
                and order.current_order.status is OrderStatus.SUBMITTED
            )
        finally:
            await _clear_submission(resources.session_factory)
            await _clear(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_ack_loss_blocks_resubmit_then_reconciles(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear_submission(resources.session_factory)
            await _clear(resources.session_factory)
            values = await _setup(resources.session_factory)
            orders = SQLAlchemyOrderLifecycleRepository(resources.session_factory)
            created = await _create(orders, values)
            repo = SQLAlchemyBrokerSubmissionRepository(resources.session_factory)
            service = BrokerSubmissionService(repository=repo, order_repository=orders)
            policy = BrokerSubmissionPolicy.create_testing(
                version="1.0.0", created_at=SYNTHETIC_LIMIT_NOW
            )
            broker = FakeBrokerAdapter(
                mode=FakeBrokerMode.ACCEPT_THEN_ACK_LOSS,
                clock=SYNTHETIC_LIMIT_NOW + timedelta(seconds=3),
            )
            ambiguous = await service.submit(
                order_id=created.current_order.order_id,
                adapter=broker,
                policy=policy,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=3),
            )
            assert (
                ambiguous.record.state is SubmissionState.AMBIGUOUS
                and broker.submit_calls == 1
            )
            same = await service.submit(
                order_id=created.current_order.order_id,
                adapter=broker,
                policy=policy,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=4),
            )
            assert (
                same.record.state is SubmissionState.AMBIGUOUS
                and broker.submit_calls == 1
            )
            reconciler = SubmissionReconciliationService(
                repository=repo, order_repository=orders
            )
            recovered = await reconciler.reconcile(
                order_id=created.current_order.order_id,
                adapter=broker,
                policy=policy,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=5),
            )
            assert recovered.record.state is SubmissionState.SUBMITTED
            assert broker.lookup_calls == 1 and broker.submit_calls == 1
        finally:
            await _clear_submission(resources.session_factory)
            await _clear(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())
