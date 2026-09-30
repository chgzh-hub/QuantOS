"""Transactional persistence for deterministic Order creation and lifecycle."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import cast
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from quantos.core.enums import RiskDecisionType
from quantos.core.models import Order
from quantos.db.session import session_scope
from quantos.execution.models import (
    ExecutionAttempt,
    ExecutionAttemptState,
    ExecutionOrderLink,
    ExecutionPolicy,
    ExecutionRequest,
)
from quantos.execution.order_lifecycle import (
    CoreOrderFactory,
    ExecutableOrderInstruction,
    OrderFactoryPolicy,
    OrderLifecycleBundle,
    OrderLifecycleCommand,
    OrderLifecycleError,
    OrderLifecycleErrorCode,
    OrderLifecycleEvent,
    OrderLifecycleIntegrityChecker,
    OrderLifecycleStateMachine,
    order_semantic_hash,
)
from quantos.persistence.mappers.core import order_to_domain, order_to_orm
from quantos.persistence.models import (
    ExecutionAttemptORM,
    ExecutionOrderLinkORM,
    OrderIntentORM,
    OrderLifecycleEventORM,
    OrderORM,
    RiskAuthorizationEventORM,
    RiskAuthorizationORM,
    RiskEvaluationORM,
)
from quantos.risk.authorization import (
    AuthorizationEventType,
    RiskAuthorizationRecord,
)
from quantos.risk.limit_engine import VersionedRiskEvaluation


class SQLAlchemyOrderLifecycleRepository:
    """One-attempt/one-order persistence plus append-only lifecycle replay."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._factory = CoreOrderFactory()
        self._machine = OrderLifecycleStateMachine()
        self._integrity = OrderLifecycleIntegrityChecker()

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self._session_factory) as session:
                yield session
        except OrderLifecycleError:
            raise
        except (IntegrityError, SQLAlchemyError, ValidationError, ValueError):
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_PERSISTENCE_INTEGRITY_ERROR
            ) from None

    async def create_order(
        self,
        *,
        request: ExecutionRequest,
        attempt: ExecutionAttempt,
        instruction: ExecutableOrderInstruction,
        execution_policy: ExecutionPolicy,
        factory_policy: OrderFactoryPolicy,
    ) -> OrderLifecycleBundle:
        """Atomically persist Order, traceability link, and CREATED event."""
        async with self._session() as session:
            attempt_row = await self._locked_attempt(
                session, attempt.execution_attempt_id
            )
            persisted_attempt = ExecutionAttempt.model_validate(
                attempt_row.attempt_payload
            )
            persisted_request = ExecutionRequest.model_validate(
                attempt_row.request_payload
            )
            if (
                persisted_attempt != attempt
                or persisted_request != request
                or attempt.state is not ExecutionAttemptState.READY_FOR_ORDER_CREATION
            ):
                raise OrderLifecycleError(
                    OrderLifecycleErrorCode.ORDER_FACTORY_NOT_AUTHORIZED
                )

            existing = await self._link_by_attempt(
                session, attempt.execution_attempt_id
            )
            if existing is not None:
                if (
                    existing.instruction_hash != instruction.instruction_hash
                    or existing.factory_policy_hash
                    != factory_policy.factory_policy_hash
                    or existing.execution_request_id != request.execution_request_id
                ):
                    raise OrderLifecycleError(
                        OrderLifecycleErrorCode.ORDER_CREATION_CONFLICT
                    )
                return await self._load_bundle(session, existing)

            await self._verify_consumed_authority(
                session=session,
                request=request,
                attempt=attempt,
                instruction=instruction,
            )
            if await session.get(OrderIntentORM, request.order_intent_id) is None:
                raise OrderLifecycleError(
                    OrderLifecycleErrorCode.ORDER_PERSISTENCE_INTEGRITY_ERROR
                )

            order, _identity = self._factory.create_order(
                request=request,
                attempt=attempt,
                instruction=instruction,
                execution_policy=execution_policy,
                factory_policy=factory_policy,
            )
            await self._before_order_write(session, request)
            session.add(order_to_orm(order))
            await session.flush()
            await self._after_order_before_link(session, request)

            link = ExecutionOrderLink.create(order_id=order.order_id, attempt=attempt)
            link_row = ExecutionOrderLinkORM(
                link_id=link.link_id,
                order_id=link.order_id,
                execution_attempt_id=link.execution_attempt_id,
                execution_request_id=link.execution_request_id,
                authorization_id=link.authorization_id,
                effective_intent_hash=link.effective_intent_hash,
                instruction_hash=instruction.instruction_hash,
                factory_policy_hash=factory_policy.factory_policy_hash,
                initial_order_hash=order_semantic_hash(order),
                link_hash=link.link_hash,
                link_payload=_json_model(link),
                instruction_payload=_json_model(instruction),
                factory_policy_payload=_json_model(factory_policy),
                initial_order_payload=_json_model(order),
            )
            session.add(link_row)
            await session.flush()
            await self._after_link_before_initial_event(session, request)

            initial = OrderLifecycleEvent.create_initial(
                order=order,
                attempt=attempt,
                link=link,
                policy=factory_policy,
            )
            session.add(_event_row(initial, None))
            await session.flush()
            return OrderLifecycleBundle(
                initial_order=order,
                current_order=order,
                link=link,
                instruction=instruction,
                factory_policy=factory_policy,
                events=(initial,),
            )

    async def transition(self, command: OrderLifecycleCommand) -> OrderLifecycleBundle:
        """Apply one cumulative-fill lifecycle command under an order row lock."""
        async with self._session() as session:
            return await self.transition_in_session(session, command)

    async def transition_in_session(
        self, session: AsyncSession, command: OrderLifecycleCommand
    ) -> OrderLifecycleBundle:
        """Apply a lifecycle transition inside a caller-owned atomic unit of work."""
        order_row = await self._locked_order(session, command.order_id)
        link_row = await self._required_link_by_order(session, command.order_id)
        if link_row.execution_attempt_id != command.execution_attempt_id:
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_EVENT_IDENTITY_CONFLICT
            )
        duplicate = await self._event_by_identity(
            session, command.order_id, command.event_identity
        )
        if duplicate is not None:
            if duplicate.command_payload != _json_model(command):
                raise OrderLifecycleError(
                    OrderLifecycleErrorCode.ORDER_EVENT_IDENTITY_CONFLICT
                )
            return await self._load_bundle(session, link_row)

        event_rows = await self._event_rows(session, command.order_id)
        persisted = await self._load_bundle(session, link_row)
        before = self._integrity.validate(persisted)
        after, event = self._machine.transition(
            current=before,
            command=command,
            attempt_id=link_row.execution_attempt_id,
            sequence=len(event_rows) + 1,
            link_hash=link_row.link_hash,
            factory_policy_hash=link_row.factory_policy_hash,
        )
        order_row.status = after.status.value
        order_row.filled_quantity = after.filled_quantity
        order_row.updated_at = after.updated_at
        session.add(_event_row(event, command))
        await session.flush()
        return await self._load_bundle(session, link_row)

    async def get_by_order_id(self, order_id: UUID) -> OrderLifecycleBundle | None:
        async with self._session() as session:
            statement = select(ExecutionOrderLinkORM).where(
                ExecutionOrderLinkORM.order_id == order_id
            )
            row = (await session.scalars(statement)).one_or_none()
            return None if row is None else await self._load_bundle(session, row)

    async def get_by_attempt_id(self, attempt_id: UUID) -> OrderLifecycleBundle | None:
        async with self._session() as session:
            row = await self._link_by_attempt(session, attempt_id)
            return None if row is None else await self._load_bundle(session, row)

    async def _verify_consumed_authority(
        self,
        *,
        session: AsyncSession,
        request: ExecutionRequest,
        attempt: ExecutionAttempt,
        instruction: ExecutableOrderInstruction,
    ) -> None:
        authorization_row = await session.get(
            RiskAuthorizationORM, request.authorization_id
        )
        if authorization_row is None:
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_FACTORY_NOT_AUTHORIZED
            )
        authorization = RiskAuthorizationRecord.model_validate(
            authorization_row.authorization_payload
        )
        consumed_statement = select(RiskAuthorizationEventORM).where(
            RiskAuthorizationEventORM.authorization_id == request.authorization_id,
            RiskAuthorizationEventORM.event_type
            == AuthorizationEventType.CONSUMED.value,
        )
        consumed = (await session.scalars(consumed_statement)).one_or_none()
        evaluation_row = await session.get(
            RiskEvaluationORM, authorization.evaluation_id
        )
        if consumed is None or evaluation_row is None:
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_FACTORY_NOT_AUTHORIZED
            )
        evaluation = VersionedRiskEvaluation.model_validate(
            evaluation_row.evaluation_payload
        )
        expected_context_hash = (
            evaluation.modified_context_hash
            if authorization.decision_type is RiskDecisionType.MODIFY
            else evaluation.original_context_hash
        )
        normalized_mismatch = (
            authorization.decision_type is not RiskDecisionType.MODIFY
            and instruction.source_normalized_intent_hash
            != authorization.normalized_intent_hash
        )
        if (
            expected_context_hash is None
            or instruction.source_risk_context_hash != expected_context_hash
            or normalized_mismatch
            or authorization.effective_intent_hash != request.effective_intent_hash
            or authorization.authorization_id != attempt.authorization_id
            or instruction.authorization_id != authorization.authorization_id
        ):
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_FACTORY_NOT_AUTHORIZED
            )

    async def _load_bundle(
        self, session: AsyncSession, link_row: ExecutionOrderLinkORM
    ) -> OrderLifecycleBundle:
        order_row = await session.get(OrderORM, link_row.order_id)
        if order_row is None:
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_PERSISTENCE_INTEGRITY_ERROR
            )
        initial_order = Order.model_validate(link_row.initial_order_payload)
        if order_semantic_hash(initial_order) != link_row.initial_order_hash:
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_PERSISTENCE_INTEGRITY_ERROR
            )
        events = tuple(
            OrderLifecycleEvent.model_validate(row.event_payload)
            for row in await self._event_rows(session, link_row.order_id)
        )
        bundle = OrderLifecycleBundle(
            initial_order=initial_order,
            current_order=order_to_domain(order_row),
            link=ExecutionOrderLink.model_validate(link_row.link_payload),
            instruction=ExecutableOrderInstruction.model_validate(
                link_row.instruction_payload
            ),
            factory_policy=OrderFactoryPolicy.model_validate(
                link_row.factory_policy_payload
            ),
            events=events,
        )
        if (
            bundle.link.link_hash != link_row.link_hash
            or bundle.instruction.instruction_hash != link_row.instruction_hash
            or bundle.factory_policy.factory_policy_hash != link_row.factory_policy_hash
        ):
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_PERSISTENCE_INTEGRITY_ERROR
            )
        self._integrity.validate(bundle)
        return bundle

    @staticmethod
    async def _locked_attempt(
        session: AsyncSession, attempt_id: UUID
    ) -> ExecutionAttemptORM:
        statement = (
            select(ExecutionAttemptORM)
            .where(ExecutionAttemptORM.execution_attempt_id == attempt_id)
            .with_for_update()
        )
        row = (await session.scalars(statement)).one_or_none()
        if row is None:
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_FACTORY_NOT_AUTHORIZED
            )
        return row

    @staticmethod
    async def _locked_order(session: AsyncSession, order_id: UUID) -> OrderORM:
        statement = (
            select(OrderORM).where(OrderORM.order_id == order_id).with_for_update()
        )
        row = (await session.scalars(statement)).one_or_none()
        if row is None:
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_PERSISTENCE_INTEGRITY_ERROR
            )
        return row

    @staticmethod
    async def _link_by_attempt(
        session: AsyncSession, attempt_id: UUID
    ) -> ExecutionOrderLinkORM | None:
        statement = select(ExecutionOrderLinkORM).where(
            ExecutionOrderLinkORM.execution_attempt_id == attempt_id
        )
        return (await session.scalars(statement)).one_or_none()

    @staticmethod
    async def _required_link_by_order(
        session: AsyncSession, order_id: UUID
    ) -> ExecutionOrderLinkORM:
        statement = select(ExecutionOrderLinkORM).where(
            ExecutionOrderLinkORM.order_id == order_id
        )
        row = (await session.scalars(statement)).one_or_none()
        if row is None:
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_PERSISTENCE_INTEGRITY_ERROR
            )
        return row

    @staticmethod
    async def _event_by_identity(
        session: AsyncSession, order_id: UUID, identity: str
    ) -> OrderLifecycleEventORM | None:
        statement = select(OrderLifecycleEventORM).where(
            OrderLifecycleEventORM.order_id == order_id,
            OrderLifecycleEventORM.event_identity == identity,
        )
        return (await session.scalars(statement)).one_or_none()

    @staticmethod
    async def _event_rows(
        session: AsyncSession, order_id: UUID
    ) -> list[OrderLifecycleEventORM]:
        statement = (
            select(OrderLifecycleEventORM)
            .where(OrderLifecycleEventORM.order_id == order_id)
            .order_by(OrderLifecycleEventORM.sequence)
        )
        return list((await session.scalars(statement)).all())

    async def _before_order_write(
        self, session: AsyncSession, request: ExecutionRequest
    ) -> None:
        """Test seam before the current Order snapshot write."""

    async def _after_order_before_link(
        self, session: AsyncSession, request: ExecutionRequest
    ) -> None:
        """Test seam after Order and before traceability linkage."""

    async def _after_link_before_initial_event(
        self, session: AsyncSession, request: ExecutionRequest
    ) -> None:
        """Test seam after linkage and before CREATED event."""


def _event_row(
    event: OrderLifecycleEvent, command: OrderLifecycleCommand | None
) -> OrderLifecycleEventORM:
    return OrderLifecycleEventORM(
        event_id=event.event_id,
        event_identity=event.event_identity,
        order_id=event.order_id,
        execution_attempt_id=event.execution_attempt_id,
        sequence=event.sequence,
        previous_status=None
        if event.previous_status is None
        else event.previous_status.value,
        new_status=event.new_status.value,
        filled_quantity_before=event.filled_quantity_before,
        filled_quantity_after=event.filled_quantity_after,
        event_type=event.event_type.value,
        reason_code=event.reason_code,
        effective_at=event.effective_at,
        traceability_link_hash=event.traceability_link_hash,
        factory_policy_hash=event.factory_policy_hash,
        command_hash=event.command_hash,
        event_hash=event.event_hash,
        event_payload=_json_model(event),
        command_payload=None if command is None else _json_model(command),
    )


def _json_model(value: BaseModel) -> dict[str, object]:
    return cast(dict[str, object], json.loads(value.model_dump_json()))
