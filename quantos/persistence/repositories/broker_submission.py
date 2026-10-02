"""Transactional local persistence around the non-atomic broker boundary."""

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

from quantos.core.enums import OrderStatus
from quantos.db.session import session_scope
from quantos.execution.broker_submission import (
    BrokerAdapterCallError,
    BrokerAdapterIdentity,
    BrokerLookupStatus,
    BrokerOrderLink,
    BrokerStatusLookup,
    BrokerSubmissionError,
    BrokerSubmissionErrorCode,
    BrokerSubmissionPolicy,
    BrokerSubmissionRequest,
    BrokerSubmissionResult,
    BrokerSubmissionStatus,
    OrderSubmissionBundle,
    OrderSubmissionEvent,
    OrderSubmissionRecord,
    SubmissionEventType,
    SubmissionIntegrityChecker,
    SubmissionState,
    create_broker_order_link,
    create_submission_event,
    create_submission_record,
    evolve_submission_record,
)
from quantos.persistence.models import OrderORM
from quantos.persistence.models.broker_submission import (
    BrokerOrderLinkORM,
    OrderSubmissionEventORM,
    OrderSubmissionRecordORM,
)
from quantos.portfolio.models import portfolio_semantic_hash


class SQLAlchemyBrokerSubmissionRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._integrity = SubmissionIntegrityChecker()

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self._session_factory) as session:
                yield session
        except BrokerSubmissionError:
            raise
        except (IntegrityError, SQLAlchemyError, ValidationError, ValueError):
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.SUBMISSION_STATE_DIVERGENCE
            ) from None

    async def get_by_order_id(self, order_id: UUID) -> OrderSubmissionBundle | None:
        async with self._session() as session:
            row = await self._row_by_order(session, order_id)
            return None if row is None else await self._load(session, row)

    async def recovery_candidates(self) -> tuple[OrderSubmissionBundle, ...]:
        async with self._session() as session:
            stmt = select(OrderSubmissionRecordORM).where(
                OrderSubmissionRecordORM.state.in_(
                    [SubmissionState.PENDING.value, SubmissionState.AMBIGUOUS.value]
                )
            )
            return tuple(
                [await self._load(session, row) for row in await session.scalars(stmt)]
            )

    async def prepare(
        self,
        *,
        request: BrokerSubmissionRequest,
        adapter: BrokerAdapterIdentity,
        policy: BrokerSubmissionPolicy,
    ) -> OrderSubmissionBundle:
        self._validate_authority(request, adapter, policy)
        async with self._session() as session:
            order_stmt = (
                select(OrderORM)
                .where(OrderORM.order_id == request.order_id)
                .with_for_update()
            )
            order = (await session.scalars(order_stmt)).one_or_none()
            if order is None or order.status != OrderStatus.CREATED.value:
                raise BrokerSubmissionError(
                    BrokerSubmissionErrorCode.SUBMISSION_ALREADY_CONFIRMED
                )
            existing = await self._row_by_order(session, request.order_id)
            if existing is not None:
                bundle = await self._load(session, existing)
                if bundle.request != request:
                    raise BrokerSubmissionError(
                        BrokerSubmissionErrorCode.CLIENT_ORDER_ID_CONFLICT
                    )
                return bundle
            record = create_submission_record(request)
            event = create_submission_event(
                request=request,
                before=None,
                after=record,
                sequence=1,
                event_type=SubmissionEventType.INTENT_PERSISTED,
                effective_at=request.created_at,
                reason_code="SUBMISSION_INTENT_DURABLY_PERSISTED",
            )
            session.add(self._record_row(request, record))
            await session.flush()
            session.add(self._event_row(request.order_id, event))
            await session.flush()
            return OrderSubmissionBundle(
                request=request, record=record, events=(event,), broker_link=None
            )

    async def begin_send(
        self, record_id: UUID, *, effective_at: datetime
    ) -> tuple[OrderSubmissionBundle, bool]:
        async with self._session() as session:
            row = await self._locked(session, record_id)
            bundle = await self._load(session, row)
            if (
                bundle.record.state is SubmissionState.PENDING
                and bundle.record.send_attempts == 1
            ):
                updated = evolve_submission_record(
                    bundle.record,
                    state=SubmissionState.AMBIGUOUS,
                    effective_at=effective_at,
                    send_attempts=1,
                )
                return await self._append(
                    session,
                    row,
                    bundle,
                    updated,
                    SubmissionEventType.SEND_AMBIGUOUS,
                    effective_at,
                    "RECOVERED_SEND_STARTED_WITHOUT_LOCAL_RESULT",
                ), False
            if bundle.record.state is SubmissionState.FAILED_BEFORE_SEND:
                reset = evolve_submission_record(
                    bundle.record,
                    state=SubmissionState.PENDING,
                    effective_at=effective_at,
                    send_attempts=0,
                )
                bundle = await self._append(
                    session,
                    row,
                    bundle,
                    reset,
                    SubmissionEventType.SAFE_RETRY_PREPARED,
                    effective_at,
                    "EXPLICIT_SAFE_RETRY_AFTER_PROVEN_PRE_SEND_FAILURE",
                )
            if bundle.record.state is not SubmissionState.PENDING:
                return bundle, False
            updated = evolve_submission_record(
                bundle.record,
                state=SubmissionState.PENDING,
                effective_at=effective_at,
                send_attempts=1,
            )
            return await self._append(
                session,
                row,
                bundle,
                updated,
                SubmissionEventType.SEND_STARTED,
                effective_at,
                "DURABLE_SEND_STARTED_MARKER",
            ), True

    async def apply_result(
        self,
        record_id: UUID,
        *,
        result: BrokerSubmissionResult,
        adapter: BrokerAdapterIdentity,
        effective_at: datetime,
    ) -> OrderSubmissionBundle:
        async with self._session() as session:
            row = await self._locked(session, record_id)
            bundle = await self._load(session, row)
            if (
                result.request_hash != bundle.request.request_hash
                or result.client_order_id != bundle.request.client_order_id
            ):
                raise BrokerSubmissionError(
                    BrokerSubmissionErrorCode.CLIENT_ORDER_ID_CONFLICT
                )
            target = (
                SubmissionState.SUBMITTED
                if result.status is BrokerSubmissionStatus.SUBMITTED
                else SubmissionState.REJECTED
            )
            if (
                bundle.record.state is target
                and bundle.record.latest_result_hash == result.response_hash
            ):
                return bundle
            lifecycle_identity = f"broker-submission:{record_id}:{target.value}"
            updated = evolve_submission_record(
                bundle.record,
                state=target,
                effective_at=effective_at,
                send_attempts=1,
                broker_order_id=result.broker_order_id,
                latest_result_hash=result.response_hash,
            )
            event_type = (
                SubmissionEventType.SEND_ACCEPTED
                if target is SubmissionState.SUBMITTED
                else SubmissionEventType.SEND_REJECTED
            )
            bundle = await self._append(
                session,
                row,
                bundle,
                updated,
                event_type,
                effective_at,
                result.reason_code,
                result.response_hash,
                lifecycle_identity,
            )
            if target is SubmissionState.SUBMITTED:
                link = create_broker_order_link(record=updated, adapter=adapter)
                session.add(
                    BrokerOrderLinkORM(
                        link_id=link.link_id,
                        order_id=link.order_id,
                        client_order_id=link.client_order_id,
                        broker_adapter_id=link.broker_adapter_id,
                        broker_order_id=link.broker_order_id,
                        submission_record_id=link.submission_record_id,
                        link_hash=link.link_hash,
                        link_payload=_json(link),
                    )
                )
                await session.flush()
                bundle = bundle.model_copy(update={"broker_link": link})
            return bundle

    async def record_error(
        self, record_id: UUID, *, error: BrokerAdapterCallError, effective_at: datetime
    ) -> OrderSubmissionBundle:
        async with self._session() as session:
            row = await self._locked(session, record_id)
            bundle = await self._load(session, row)
            state = (
                SubmissionState.AMBIGUOUS
                if error.sent
                else SubmissionState.FAILED_BEFORE_SEND
            )
            attempts = 1 if error.sent else 0
            digest = portfolio_semantic_hash(
                {"code": error.code.value, "sent": error.sent}
            )
            updated = evolve_submission_record(
                bundle.record,
                state=state,
                effective_at=effective_at,
                send_attempts=attempts,
                latest_result_hash=digest,
            )
            event_type = (
                SubmissionEventType.SEND_AMBIGUOUS
                if error.sent
                else SubmissionEventType.SEND_FAILED_BEFORE_SEND
            )
            return await self._append(
                session,
                row,
                bundle,
                updated,
                event_type,
                effective_at,
                error.code.value,
                digest,
            )

    async def apply_lookup(
        self,
        record_id: UUID,
        *,
        lookup: BrokerStatusLookup,
        adapter: BrokerAdapterIdentity,
        effective_at: datetime,
    ) -> OrderSubmissionBundle:
        async with self._session() as session:
            row = await self._locked(session, record_id)
            bundle = await self._load(session, row)
            if (
                lookup.client_order_id != bundle.request.client_order_id
                or lookup.adapter_identity_hash != adapter.identity_hash
            ):
                raise BrokerSubmissionError(
                    BrokerSubmissionErrorCode.ADAPTER_AUTHORITY_MISMATCH
                )
            if lookup.status is BrokerLookupStatus.FOUND_ACCEPTED:
                state, event_type, broker_id = (
                    SubmissionState.SUBMITTED,
                    SubmissionEventType.RECONCILIATION_ACCEPTED,
                    lookup.broker_order_id,
                )
            elif lookup.status is BrokerLookupStatus.FOUND_REJECTED:
                state, event_type, broker_id = (
                    SubmissionState.REJECTED,
                    SubmissionEventType.RECONCILIATION_REJECTED,
                    None,
                )
            elif (
                lookup.status is BrokerLookupStatus.NOT_FOUND
                and lookup.strong_not_found
            ):
                state, event_type, broker_id = (
                    SubmissionState.PENDING,
                    SubmissionEventType.RECONCILIATION_STRONG_NOT_FOUND,
                    None,
                )
            else:
                state, event_type, broker_id = (
                    SubmissionState.AMBIGUOUS,
                    SubmissionEventType.RECONCILIATION_UNRESOLVED,
                    None,
                )
            lifecycle_identity = (
                None
                if state not in {SubmissionState.SUBMITTED, SubmissionState.REJECTED}
                else f"broker-reconciliation:{record_id}:{state.value}"
            )
            updated = evolve_submission_record(
                bundle.record,
                state=state,
                effective_at=effective_at,
                send_attempts=0 if state is SubmissionState.PENDING else 1,
                broker_order_id=broker_id,
                latest_result_hash=lookup.lookup_hash,
            )
            bundle = await self._append(
                session,
                row,
                bundle,
                updated,
                event_type,
                effective_at,
                lookup.reason_code,
                lookup.lookup_hash,
                lifecycle_identity,
            )
            if state is SubmissionState.SUBMITTED:
                link = create_broker_order_link(record=updated, adapter=adapter)
                session.add(
                    BrokerOrderLinkORM(
                        link_id=link.link_id,
                        order_id=link.order_id,
                        client_order_id=link.client_order_id,
                        broker_adapter_id=link.broker_adapter_id,
                        broker_order_id=link.broker_order_id,
                        submission_record_id=link.submission_record_id,
                        link_hash=link.link_hash,
                        link_payload=_json(link),
                    )
                )
                await session.flush()
                bundle = bundle.model_copy(update={"broker_link": link})
            return bundle

    async def _append(
        self,
        session: AsyncSession,
        row: OrderSubmissionRecordORM,
        bundle: OrderSubmissionBundle,
        updated: OrderSubmissionRecord,
        event_type: SubmissionEventType,
        at: datetime,
        reason: str,
        result_hash: str | None = None,
        lifecycle_identity: str | None = None,
    ) -> OrderSubmissionBundle:
        event = create_submission_event(
            request=bundle.request,
            before=bundle.record,
            after=updated,
            sequence=len(bundle.events) + 1,
            event_type=event_type,
            effective_at=at,
            reason_code=reason,
            result_or_lookup_hash=result_hash,
            lifecycle_event_identity=lifecycle_identity,
        )
        self._update_row(row, updated)
        session.add(self._event_row(updated.order_id, event))
        await session.flush()
        return OrderSubmissionBundle(
            request=bundle.request,
            record=updated,
            events=(*bundle.events, event),
            broker_link=bundle.broker_link,
        )

    async def _load(
        self, session: AsyncSession, row: OrderSubmissionRecordORM
    ) -> OrderSubmissionBundle:
        request = BrokerSubmissionRequest.model_validate(row.request_payload)
        record = OrderSubmissionRecord.model_validate(row.record_payload)
        stmt = (
            select(OrderSubmissionEventORM)
            .where(
                OrderSubmissionEventORM.submission_record_id == row.submission_record_id
            )
            .order_by(OrderSubmissionEventORM.sequence)
        )
        events = tuple(
            OrderSubmissionEvent.model_validate(item.event_payload)
            for item in await session.scalars(stmt)
        )
        link_stmt = select(BrokerOrderLinkORM).where(
            BrokerOrderLinkORM.submission_record_id == row.submission_record_id
        )
        link_row = (await session.scalars(link_stmt)).one_or_none()
        link = (
            None
            if link_row is None
            else BrokerOrderLink.model_validate(link_row.link_payload)
        )
        bundle = OrderSubmissionBundle(
            request=request, record=record, events=events, broker_link=link
        )
        if (
            row.request_hash != request.request_hash
            or row.client_order_id != request.client_order_id
            or row.record_hash != record.record_hash
            or row.state != record.state.value
            or row.send_attempts != record.send_attempts
            or row.broker_order_id != record.broker_order_id
            or row.latest_result_hash != record.latest_result_hash
        ):
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.SUBMISSION_STATE_DIVERGENCE
            )
        self._integrity.validate(bundle)
        return bundle

    @staticmethod
    def _validate_authority(
        request: BrokerSubmissionRequest,
        adapter: BrokerAdapterIdentity,
        policy: BrokerSubmissionPolicy,
    ) -> None:
        if (
            request.adapter_identity_hash != adapter.identity_hash
            or request.submission_policy_hash != policy.policy_hash
        ):
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.SUBMISSION_POLICY_MISMATCH
            )
        if adapter.authority not in {
            "DETERMINISTIC_FAKE_BROKER_ONLY",
            "DETERMINISTIC_PAPER_BROKER_ENGINEERING_ONLY",
        }:
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.ADAPTER_AUTHORITY_MISMATCH
            )

    @staticmethod
    async def _row_by_order(
        session: AsyncSession, order_id: UUID
    ) -> OrderSubmissionRecordORM | None:
        return (
            await session.scalars(
                select(OrderSubmissionRecordORM).where(
                    OrderSubmissionRecordORM.order_id == order_id
                )
            )
        ).one_or_none()

    @staticmethod
    async def _locked(
        session: AsyncSession, record_id: UUID
    ) -> OrderSubmissionRecordORM:
        row = (
            await session.scalars(
                select(OrderSubmissionRecordORM)
                .where(OrderSubmissionRecordORM.submission_record_id == record_id)
                .with_for_update()
            )
        ).one_or_none()
        if row is None:
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.SUBMISSION_STATE_DIVERGENCE
            )
        return row

    @staticmethod
    def _record_row(
        request: BrokerSubmissionRequest, record: OrderSubmissionRecord
    ) -> OrderSubmissionRecordORM:
        return OrderSubmissionRecordORM(
            submission_record_id=record.submission_record_id,
            order_id=record.order_id,
            client_order_id=record.client_order_id,
            request_hash=record.request_hash,
            adapter_identity_hash=record.adapter_identity_hash,
            submission_policy_hash=record.submission_policy_hash,
            state=record.state.value,
            broker_order_id=record.broker_order_id,
            send_attempts=record.send_attempts,
            latest_result_hash=record.latest_result_hash,
            created_at=record.created_at,
            updated_at=record.updated_at,
            record_hash=record.record_hash,
            request_payload=_json(request),
            record_payload=_json(record),
        )

    @staticmethod
    def _update_row(
        row: OrderSubmissionRecordORM, record: OrderSubmissionRecord
    ) -> None:
        row.state = record.state.value
        row.broker_order_id = record.broker_order_id
        row.send_attempts = record.send_attempts
        row.latest_result_hash = record.latest_result_hash
        row.updated_at = record.updated_at
        row.record_hash = record.record_hash
        row.record_payload = _json(record)

    @staticmethod
    def _event_row(
        order_id: UUID, event: OrderSubmissionEvent
    ) -> OrderSubmissionEventORM:
        return OrderSubmissionEventORM(
            event_id=event.event_id,
            submission_record_id=event.submission_record_id,
            order_id=order_id,
            sequence=event.sequence,
            event_type=event.event_type.value,
            state_before=None
            if event.state_before is None
            else event.state_before.value,
            state_after=event.state_after.value,
            request_hash=event.request_hash,
            result_or_lookup_hash=event.result_or_lookup_hash,
            effective_at=event.effective_at,
            event_hash=event.event_hash,
            audit_hash=event.audit.audit_hash,
            event_payload=_json(event),
            audit_payload=_json(event.audit),
        )


def _json(value: BaseModel) -> dict[str, object]:
    return cast(dict[str, object], json.loads(value.model_dump_json()))
