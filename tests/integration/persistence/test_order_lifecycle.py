"""PostgreSQL integration coverage for M4-02 Order lifecycle persistence."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from quantos.config import Settings
from quantos.core.enums import AssetType, OrderStatus
from quantos.core.models import Instrument
from quantos.db import create_database_resources
from quantos.execution.models import ExecutionAttempt, ExecutionPolicy, ExecutionRequest
from quantos.execution.order_lifecycle import (
    ExecutableOrderInstruction,
    OrderFactoryPolicy,
    OrderLifecycleBundle,
    OrderLifecycleCommand,
    OrderLifecycleError,
    OrderLifecycleErrorCode,
)
from quantos.persistence.mappers.core import order_intent_to_orm
from quantos.persistence.models import (
    BrokerOrderReconciliationRecordORM,
    ExecutionAttemptORM,
    ExecutionAuditRecordORM,
    ExecutionOrderLinkORM,
    OrderCancelAuditRecordORM,
    OrderCancelEventORM,
    OrderCancelRecordORM,
    OrderIntentORM,
    OrderLifecycleEventORM,
    OrderORM,
    RiskAuditRecordORM,
    RiskAuthorizationEventORM,
    RiskAuthorizationORM,
    RiskEvaluationORM,
    TradeORM,
)
from quantos.persistence.repositories.execution import (
    SQLAlchemyExecutionStartBundleRepository,
)
from quantos.persistence.repositories.order_lifecycle import (
    SQLAlchemyOrderLifecycleRepository,
)
from quantos.persistence.repositories.risk_authorization import (
    SQLAlchemyRiskAuthorizationBundleRepository,
)
from quantos.recovery.models import RecoveryReadiness
from quantos.risk.authorization import (
    RecoveredRiskAuthorizationBundle,
    RiskAuthorizationBundle,
    derive_authorization_state,
)
from quantos.risk.authorization_synthetic import synthetic_authorization_bundle
from quantos.risk.execution_handoff import (
    ExecutionAuthorizationEnvelope,
    ExecutionEnvironment,
)
from quantos.risk.limit_synthetic import (
    SYNTHETIC_LIMIT_NOW,
    build_synthetic_limit_authority,
)

_Setup = tuple[
    RiskAuthorizationBundle,
    ExecutionRequest,
    ExecutionAttempt,
    ExecutableOrderInstruction,
    ExecutionPolicy,
    OrderFactoryPolicy,
]


async def _clear(session_factory: object) -> None:
    typed_factory = session_factory
    async with typed_factory() as session:  # type: ignore[operator]
        for model in (
            OrderCancelAuditRecordORM,
            BrokerOrderReconciliationRecordORM,
            OrderCancelEventORM,
            OrderCancelRecordORM,
            TradeORM,
            OrderLifecycleEventORM,
            ExecutionOrderLinkORM,
            OrderORM,
            OrderIntentORM,
            ExecutionAuditRecordORM,
            ExecutionAttemptORM,
            RiskAuthorizationEventORM,
            RiskAuthorizationORM,
            RiskAuditRecordORM,
            RiskEvaluationORM,
        ):
            await session.execute(delete(model))
        await session.commit()


async def _counts(session_factory: object) -> tuple[int, int, int, int]:
    typed_factory = session_factory
    async with typed_factory() as session:  # type: ignore[operator]
        result = []
        for model in (
            OrderORM,
            ExecutionOrderLinkORM,
            OrderLifecycleEventORM,
            TradeORM,
        ):
            count = await session.scalar(select(func.count()).select_from(model))
            result.append(int(count or 0))
        return result[0], result[1], result[2], result[3]


def _readiness() -> RecoveryReadiness:
    return RecoveryReadiness.create(
        postgres_available=True,
        redis_available=True,
        portfolio_recovered=True,
        risk_ledger_recovered=True,
        reconciliation_consistent=True,
        evaluated_at=SYNTHETIC_LIMIT_NOW,
    )


def _execution_policy() -> ExecutionPolicy:
    return ExecutionPolicy.create_testing(
        version="1.0.0",
        environment=ExecutionEnvironment.SIMULATION,
        created_at=SYNTHETIC_LIMIT_NOW,
    )


def _envelope(bundle: RiskAuthorizationBundle) -> ExecutionAuthorizationEnvelope:
    recovered = RecoveredRiskAuthorizationBundle(
        bundle=bundle,
        events=(),
        state=derive_authorization_state(
            bundle.authorization, (), current_time=SYNTHETIC_LIMIT_NOW
        ),
    )
    return ExecutionAuthorizationEnvelope.create(
        recovered=recovered,
        current_authority=bundle.authorization.authority_identity,
        recovery_readiness=_readiness(),
        current_time=SYNTHETIC_LIMIT_NOW,
    )


async def _setup(
    session_factory: object,
    *,
    fixture: str = "pass",
) -> _Setup:
    bundle = synthetic_authorization_bundle(fixture)  # type: ignore[arg-type]
    typed_factory = session_factory
    risk = SQLAlchemyRiskAuthorizationBundleRepository(typed_factory)  # type: ignore[arg-type]
    await risk.persist_bundle(bundle)
    async with typed_factory() as session:  # type: ignore[operator]
        session.add(order_intent_to_orm(bundle.authorization.effective_intent))
        await session.commit()
    execution_policy = _execution_policy()
    request = ExecutionRequest.create(
        envelope=_envelope(bundle),
        policy=execution_policy,
        correlation_id=bundle.authorization.correlation_id,
        request_timestamp=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
    )
    started = await SQLAlchemyExecutionStartBundleRepository(typed_factory).start(  # type: ignore[arg-type]
        request=request,
        envelope=_envelope(bundle),
        policy=execution_policy,
        current_authority=bundle.authorization.authority_identity,
        recovery_readiness=_readiness(),
        current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
        durable_ledger_available=True,
    )
    authority = build_synthetic_limit_authority(
        f"m3-06-{fixture}",
        target=Decimal("0.8") if fixture == "modify" else Decimal("0.5"),
    )
    context = (
        authority.rebuild_target_percent(Decimal("0.60"))
        if fixture == "modify"
        else authority.original_context
    )
    instrument = Instrument(
        symbol="AAA",
        exchange="XNAS",
        name="Synthetic AAA",
        asset_type=AssetType.STOCK,
        currency="USD",
        lot_size=Decimal("1"),
        tick_size=Decimal("0.01"),
    )
    factory_policy = OrderFactoryPolicy.create_testing(
        version="1.0.0", created_at=SYNTHETIC_LIMIT_NOW
    )
    instruction = ExecutableOrderInstruction.create(
        request=request,
        attempt=started.attempt,
        authorized_context=context,
        instrument=instrument,
        policy=factory_policy,
    )
    return (
        bundle,
        request,
        started.attempt,
        instruction,
        execution_policy,
        factory_policy,
    )


async def _create(
    repository: SQLAlchemyOrderLifecycleRepository, values: _Setup
) -> OrderLifecycleBundle:
    _bundle, request, attempt, instruction, execution_policy, factory_policy = values
    return await repository.create_order(
        request=request,
        attempt=attempt,
        instruction=instruction,
        execution_policy=execution_policy,
        factory_policy=factory_policy,
    )


class _FailOrder(SQLAlchemyOrderLifecycleRepository):
    async def _before_order_write(
        self, session: AsyncSession, request: ExecutionRequest
    ) -> None:
        raise RuntimeError("synthetic order write failure")


class _FailLink(SQLAlchemyOrderLifecycleRepository):
    async def _after_order_before_link(
        self, session: AsyncSession, request: ExecutionRequest
    ) -> None:
        raise RuntimeError("synthetic link write failure")


class _FailEvent(SQLAlchemyOrderLifecycleRepository):
    async def _after_link_before_initial_event(
        self, session: AsyncSession, request: ExecutionRequest
    ) -> None:
        raise RuntimeError("synthetic initial event failure")


def test_creation_retry_restart_traceability_and_lifecycle(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            values = await _setup(resources.session_factory)
            repository = SQLAlchemyOrderLifecycleRepository(resources.session_factory)
            created = await _create(repository, values)
            replay = await _create(repository, values)
            restarted = SQLAlchemyOrderLifecycleRepository(resources.session_factory)
            recovered = await restarted.get_by_order_id(created.current_order.order_id)
            by_attempt = await restarted.get_by_attempt_id(
                created.link.execution_attempt_id
            )
            assert replay == created == recovered == by_attempt
            assert (
                created.link.authorization_id
                == values[0].authorization.authorization_id
            )
            assert await _counts(resources.session_factory) == (1, 1, 1, 0)

            submitted_command = OrderLifecycleCommand.create(
                event_identity="synthetic-submit",
                order_id=created.current_order.order_id,
                execution_attempt_id=created.link.execution_attempt_id,
                target_status=OrderStatus.SUBMITTED,
                cumulative_filled_quantity=Decimal("0"),
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=2),
                reason_code="SYNTHETIC_SUBMIT",
            )
            submitted = await restarted.transition(submitted_command)
            duplicate = await restarted.transition(submitted_command)
            assert duplicate == submitted
            assert await _counts(resources.session_factory) == (1, 1, 2, 0)

            conflicting = submitted_command.model_copy(
                update={"reason_code": "DIFFERENT"}
            )
            with pytest.raises(OrderLifecycleError) as conflict:
                await restarted.transition(conflicting)
            assert conflict.value.code is (
                OrderLifecycleErrorCode.ORDER_EVENT_IDENTITY_CONFLICT
            )

            partial_command = OrderLifecycleCommand.create(
                event_identity="synthetic-partial",
                order_id=created.current_order.order_id,
                execution_attempt_id=created.link.execution_attempt_id,
                target_status=OrderStatus.PARTIALLY_FILLED,
                cumulative_filled_quantity=created.current_order.quantity / 2,
                effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=3),
                reason_code="SYNTHETIC_PARTIAL",
            )
            partial = await restarted.transition(partial_command)
            assert (
                partial.current_order.filled_quantity
                == created.current_order.quantity / 2
            )
            assert await _counts(resources.session_factory) == (1, 1, 3, 0)
        finally:
            await _clear(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_concurrent_creation_and_modified_authority(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            values = await _setup(resources.session_factory, fixture="modify")
            repository = SQLAlchemyOrderLifecycleRepository(resources.session_factory)
            first, second = await asyncio.gather(
                _create(repository, values), _create(repository, values)
            )
            assert first == second
            assert await _counts(resources.session_factory) == (1, 1, 1, 0)
        finally:
            await _clear(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize("repository_type", [_FailOrder, _FailLink, _FailEvent])
def test_creation_transaction_rolls_back_all_three_failure_boundaries(
    test_database_settings: Settings,
    repository_type: type[SQLAlchemyOrderLifecycleRepository],
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            values = await _setup(resources.session_factory)
            with pytest.raises(RuntimeError, match="synthetic"):
                await _create(repository_type(resources.session_factory), values)
            assert await _counts(resources.session_factory) == (0, 0, 0, 0)
        finally:
            await _clear(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_persisted_link_and_snapshot_tamper_fail_closed(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            values = await _setup(resources.session_factory)
            repository = SQLAlchemyOrderLifecycleRepository(resources.session_factory)
            created = await _create(repository, values)
            async with resources.session_factory() as session:
                row = await session.get(ExecutionOrderLinkORM, created.link.link_id)
                assert row is not None
                row.link_hash = "f" * 64
                await session.commit()
            with pytest.raises(OrderLifecycleError) as tamper:
                await repository.get_by_order_id(created.current_order.order_id)
            assert tamper.value.code is (
                OrderLifecycleErrorCode.ORDER_PERSISTENCE_INTEGRITY_ERROR
            )
            async with resources.session_factory() as session:
                link_row = await session.get(
                    ExecutionOrderLinkORM, created.link.link_id
                )
                event_row = await session.get(
                    OrderLifecycleEventORM, created.events[0].event_id
                )
                assert link_row is not None and event_row is not None
                link_row.link_hash = created.link.link_hash
                event_row.event_payload = {
                    **event_row.event_payload,
                    "event_hash": "f" * 64,
                }
                await session.commit()
            with pytest.raises(OrderLifecycleError):
                await repository.get_by_order_id(created.current_order.order_id)
        finally:
            await _clear(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())
