"""Transactional cancellation and reconciliation persistence boundary."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from decimal import Decimal
from typing import cast
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from quantos.core.enums import OrderStatus
from quantos.db.session import session_scope
from quantos.execution.broker_cancellation import (
    BrokerCancelPolicy,
    BrokerCancelRequest,
    BrokerCancelResult,
    BrokerOrderReconciliationRecord,
    BrokerOrderStatusReport,
    CancelAdapterCallError,
    CancelErrorCode,
    CancelEventType,
    CancelProcessingError,
    CancelResultStatus,
    CancelState,
    ExecutionReconciliationIntegrityChecker,
    OrderCancelAuditRecord,
    OrderCancelBundle,
    OrderCancelEvent,
    ReconciliationAction,
    create_audit,
    create_cancel_event,
    create_cancel_record,
    evolve_cancel_record,
    reconcile_facts,
)
from quantos.execution.broker_submission import BrokerAdapterIdentity
from quantos.persistence.models import OrderORM
from quantos.persistence.models.broker_cancellation import (
    BrokerOrderReconciliationRecordORM,
    OrderCancelAuditRecordORM,
    OrderCancelEventORM,
    OrderCancelRecordORM,
)
from quantos.portfolio.models import portfolio_semantic_hash


class SQLAlchemyBrokerCancellationRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._integrity = ExecutionReconciliationIntegrityChecker()

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self._session_factory) as session:
                yield session
        except CancelProcessingError:
            raise
        except (IntegrityError, SQLAlchemyError, ValidationError, ValueError) as error:
            raise CancelProcessingError(
                CancelErrorCode.CANCEL_STATE_DIVERGENCE
            ) from error

    async def get_by_order_id(self, order_id: UUID) -> OrderCancelBundle | None:
        async with self._session() as session:
            row = await self._row_by_order(session, order_id)
            return None if row is None else await self._load(session, row)

    async def recovery_candidates(self) -> tuple[OrderCancelBundle, ...]:
        async with self._session() as session:
            rows = await session.scalars(
                select(OrderCancelRecordORM).where(
                    OrderCancelRecordORM.state.in_(
                        [
                            CancelState.PENDING.value,
                            CancelState.AMBIGUOUS.value,
                        ]
                    )
                )
            )
            return tuple([await self._load(session, row) for row in rows])

    async def prepare(
        self,
        *,
        request: BrokerCancelRequest,
        adapter: BrokerAdapterIdentity,
        policy: BrokerCancelPolicy,
    ) -> OrderCancelBundle:
        self._validate_authority(request, adapter, policy)
        async with self._session() as session:
            order = await session.scalar(
                select(OrderORM)
                .where(OrderORM.order_id == request.order_id)
                .with_for_update()
            )
            if order is None:
                raise CancelProcessingError(CancelErrorCode.CANCEL_NOT_ALLOWED)
            existing = await self._row_by_order(session, request.order_id)
            if existing is not None:
                bundle = await self._load(session, existing)
                self._validate_same_operation(bundle.request, request)
                return bundle
            record = create_cancel_record(request, local_only=request.local_only)
            event = create_cancel_event(
                request=request,
                before=None,
                after=record,
                sequence=record.sequence,
                event_type=CancelEventType.LOCAL_CANCELLED
                if request.local_only
                else CancelEventType.PENDING,
                at=request.created_at,
                reason_code="LOCAL_BROKER_CANCEL_NOT_NEEDED"
                if request.local_only
                else "CANCEL_INTENT_DURABLY_PERSISTED",
            )
            audit = create_audit(
                request=request,
                record=record,
                reason=event.reason_code,
                lifecycle_identity=f"local-cancel:{record.cancel_record_id}"
                if request.local_only
                else None,
            )
            session.add(self._record_row(request, record))
            await session.flush()
            session.add(self._event_row(request.order_id, event))
            session.add(self._audit_row(audit))
            await session.flush()
            return OrderCancelBundle(
                request=request,
                record=record,
                events=(event,),
                reconciliations=(),
                audits=(audit,),
            )

    async def begin_send(
        self, record_id: UUID, *, at: datetime
    ) -> tuple[OrderCancelBundle, bool]:
        async with self._session() as session:
            row = await self._locked(session, record_id)
            bundle = await self._load(session, row)
            if (
                bundle.record.state is CancelState.PENDING
                and bundle.record.send_attempts == 1
            ):
                updated = evolve_cancel_record(
                    bundle.record, state=CancelState.AMBIGUOUS, at=at, send_attempts=1
                )
                return await self._append(
                    session,
                    row,
                    bundle,
                    updated,
                    CancelEventType.AMBIGUOUS,
                    at,
                    "RECOVERED_SEND_STARTED_WITHOUT_RESULT",
                ), False
            if bundle.record.state is CancelState.FAILED_BEFORE_SEND:
                reset = evolve_cancel_record(
                    bundle.record, state=CancelState.PENDING, at=at, send_attempts=0
                )
                bundle = await self._append(
                    session,
                    row,
                    bundle,
                    reset,
                    CancelEventType.SAFE_RETRY,
                    at,
                    "SAFE_RETRY_AFTER_PROVEN_PRE_SEND_FAILURE",
                )
            if bundle.record.state is not CancelState.PENDING:
                return bundle, False
            updated = evolve_cancel_record(
                bundle.record, state=CancelState.PENDING, at=at, send_attempts=1
            )
            return await self._append(
                session,
                row,
                bundle,
                updated,
                CancelEventType.SEND_STARTED,
                at,
                "DURABLE_CANCEL_SEND_STARTED",
            ), True

    async def apply_result(
        self, record_id: UUID, *, result: BrokerCancelResult, at: datetime
    ) -> OrderCancelBundle:
        async with self._session() as session:
            row = await self._locked(session, record_id)
            bundle = await self._load(session, row)
            if (
                result.request_hash != bundle.request.request_hash
                or result.broker_order_id != bundle.request.broker_order_id
            ):
                raise CancelProcessingError(CancelErrorCode.CANCEL_IDENTITY_CONFLICT)
            target = (
                CancelState.CANCELLED
                if result.status is CancelResultStatus.CANCELLED
                else CancelState.REJECTED
            )
            if (
                bundle.record.state is target
                and bundle.record.latest_result_hash == result.result_hash
            ):
                return bundle
            updated = evolve_cancel_record(
                bundle.record,
                state=target,
                at=at,
                send_attempts=1,
                result_hash=result.result_hash,
                cancel_effective_at=result.cancel_effective_at,
            )
            return await self._append(
                session,
                row,
                bundle,
                updated,
                CancelEventType.ACK_CANCELLED
                if target is CancelState.CANCELLED
                else CancelEventType.ACK_REJECTED,
                at,
                result.reason_code,
                result.result_hash,
                lifecycle_identity=f"broker-cancel:{record_id}",
            )

    async def record_error(
        self, record_id: UUID, *, error: CancelAdapterCallError, at: datetime
    ) -> OrderCancelBundle:
        async with self._session() as session:
            row = await self._locked(session, record_id)
            bundle = await self._load(session, row)
            state = (
                CancelState.AMBIGUOUS if error.sent else CancelState.FAILED_BEFORE_SEND
            )
            digest = portfolio_semantic_hash(
                {"code": error.code.value, "sent": error.sent}
            )
            updated = evolve_cancel_record(
                bundle.record,
                state=state,
                at=at,
                send_attempts=1 if error.sent else 0,
                result_hash=digest,
            )
            return await self._append(
                session,
                row,
                bundle,
                updated,
                CancelEventType.AMBIGUOUS
                if error.sent
                else CancelEventType.FAILED_BEFORE_SEND,
                at,
                error.code.value,
                digest,
            )

    async def apply_reconciliation(
        self,
        record_id: UUID,
        *,
        report: BrokerOrderStatusReport,
        local_status: OrderStatus,
        local_filled: Decimal,
    ) -> tuple[OrderCancelBundle, BrokerOrderReconciliationRecord]:
        async with self._session() as session:
            row = await self._locked(session, record_id)
            bundle = await self._load(session, row)
            if (
                report.client_order_id != bundle.request.client_order_id
                or report.broker_order_id != bundle.request.broker_order_id
                or report.adapter_identity_hash != bundle.request.adapter_identity_hash
            ):
                raise CancelProcessingError(
                    CancelErrorCode.BROKER_LOCAL_ORDER_DIVERGENCE
                )
            reconciliation = reconcile_facts(
                request=bundle.request,
                record=bundle.record,
                local_status=local_status,
                local_filled=local_filled,
                report=report,
                sequence=len(bundle.reconciliations) + 1,
            )
            session.add(self._reconciliation_row(reconciliation))
            target_state = (
                CancelState.CANCELLED
                if reconciliation.required_action
                is ReconciliationAction.APPLY_CANCEL_TRANSITION
                else bundle.record.state
            )
            target = evolve_cancel_record(
                bundle.record,
                state=target_state,
                at=report.observed_at,
                send_attempts=bundle.record.send_attempts,
                result_hash=report.report_hash,
                cancel_effective_at=(
                    report.cancel_effective_at
                    if target_state is CancelState.CANCELLED
                    else bundle.record.cancel_effective_at
                ),
            )
            bundle = await self._append(
                session,
                row,
                bundle,
                target,
                CancelEventType.RECONCILED,
                report.observed_at,
                reconciliation.outcome.value,
                report.report_hash,
                reconciliation=reconciliation,
                lifecycle_identity=f"broker-cancel-reconciliation:{record_id}",
            )
            return bundle, reconciliation

    async def _append(
        self,
        session: AsyncSession,
        row: OrderCancelRecordORM,
        bundle: OrderCancelBundle,
        updated: object,
        event_type: CancelEventType,
        at: datetime,
        reason: str,
        result_hash: str | None = None,
        *,
        reconciliation: BrokerOrderReconciliationRecord | None = None,
        lifecycle_identity: str | None = None,
    ) -> OrderCancelBundle:
        from quantos.execution.broker_cancellation import OrderCancelRecord

        assert isinstance(updated, OrderCancelRecord)
        event = create_cancel_event(
            request=bundle.request,
            before=bundle.record,
            after=updated,
            sequence=updated.sequence,
            event_type=event_type,
            at=at,
            reason_code=reason,
            result_hash=result_hash,
        )
        audit = create_audit(
            request=bundle.request,
            record=updated,
            reason=reason,
            result_hash=result_hash,
            reconciliation_id=None
            if reconciliation is None
            else reconciliation.reconciliation_record_id,
            lifecycle_identity=lifecycle_identity,
            race_fact_hash=result_hash
            if event_type is CancelEventType.RECONCILED
            else None,
        )
        self._update_row(row, updated)
        session.add(self._event_row(updated.order_id, event))
        session.add(self._audit_row(audit))
        await session.flush()
        return OrderCancelBundle(
            request=bundle.request,
            record=updated,
            events=(*bundle.events, event),
            reconciliations=bundle.reconciliations
            if reconciliation is None
            else (*bundle.reconciliations, reconciliation),
            audits=(*bundle.audits, audit),
        )

    async def _load(
        self, session: AsyncSession, row: OrderCancelRecordORM
    ) -> OrderCancelBundle:
        request = BrokerCancelRequest.model_validate(row.request_payload)
        from quantos.execution.broker_cancellation import OrderCancelRecord

        record = OrderCancelRecord.model_validate(row.record_payload)
        events = tuple(
            OrderCancelEvent.model_validate(x.event_payload)
            for x in await session.scalars(
                select(OrderCancelEventORM)
                .where(OrderCancelEventORM.cancel_record_id == row.cancel_record_id)
                .order_by(OrderCancelEventORM.sequence)
            )
        )
        reconciliations = tuple(
            BrokerOrderReconciliationRecord.model_validate(x.record_payload)
            for x in await session.scalars(
                select(BrokerOrderReconciliationRecordORM)
                .where(
                    BrokerOrderReconciliationRecordORM.cancel_record_id
                    == row.cancel_record_id
                )
                .order_by(BrokerOrderReconciliationRecordORM.sequence)
            )
        )
        audits = tuple(
            OrderCancelAuditRecord.model_validate(x.audit_payload)
            for x in await session.scalars(
                select(OrderCancelAuditRecordORM)
                .where(
                    OrderCancelAuditRecordORM.cancel_record_id == row.cancel_record_id
                )
                .order_by(OrderCancelAuditRecordORM.sequence)
            )
        )
        bundle = OrderCancelBundle(
            request=request,
            record=record,
            events=events,
            reconciliations=reconciliations,
            audits=audits,
        )
        if (
            row.request_hash != request.request_hash
            or row.record_hash != record.record_hash
            or row.state != record.state.value
            or row.sequence != record.sequence
            or row.send_attempts != record.send_attempts
            or row.latest_result_hash != record.latest_result_hash
            or row.cancel_effective_at != record.cancel_effective_at
        ):
            raise CancelProcessingError(CancelErrorCode.CANCEL_STATE_DIVERGENCE)
        self._integrity.validate(bundle)
        return bundle

    @staticmethod
    def _validate_authority(
        request: BrokerCancelRequest,
        adapter: BrokerAdapterIdentity,
        policy: BrokerCancelPolicy,
    ) -> None:
        if (
            request.adapter_identity_hash != adapter.identity_hash
            or request.cancel_policy_hash != policy.cancel_policy_hash
            or adapter.authority
            not in {
                "DETERMINISTIC_FAKE_BROKER_ONLY",
                "DETERMINISTIC_PAPER_BROKER_ENGINEERING_ONLY",
            }
        ):
            raise CancelProcessingError(CancelErrorCode.ADAPTER_AUTHORITY_MISMATCH)

    @staticmethod
    def _validate_same_operation(
        existing: BrokerCancelRequest, candidate: BrokerCancelRequest
    ) -> None:
        if (
            existing.order_id != candidate.order_id
            or existing.adapter_identity_hash != candidate.adapter_identity_hash
            or existing.cancel_policy_hash != candidate.cancel_policy_hash
            or existing.submission_record_id != candidate.submission_record_id
        ):
            raise CancelProcessingError(CancelErrorCode.CANCEL_IDENTITY_CONFLICT)

    @staticmethod
    async def _row_by_order(
        session: AsyncSession, order_id: UUID
    ) -> OrderCancelRecordORM | None:
        return (
            await session.scalars(
                select(OrderCancelRecordORM).where(
                    OrderCancelRecordORM.order_id == order_id
                )
            )
        ).one_or_none()

    @staticmethod
    async def _locked(session: AsyncSession, record_id: UUID) -> OrderCancelRecordORM:
        row = (
            await session.scalars(
                select(OrderCancelRecordORM)
                .where(OrderCancelRecordORM.cancel_record_id == record_id)
                .with_for_update()
            )
        ).one_or_none()
        if row is None:
            raise CancelProcessingError(CancelErrorCode.CANCEL_STATE_DIVERGENCE)
        return row

    @staticmethod
    def _record_row(
        request: BrokerCancelRequest, record: object
    ) -> OrderCancelRecordORM:
        from quantos.execution.broker_cancellation import OrderCancelRecord

        assert isinstance(record, OrderCancelRecord)
        return OrderCancelRecordORM(
            cancel_record_id=record.cancel_record_id,
            order_id=record.order_id,
            request_hash=record.request_hash,
            client_order_id=record.client_order_id,
            broker_order_id=record.broker_order_id,
            submission_record_id=request.submission_record_id,
            adapter_identity_hash=record.adapter_identity_hash,
            state=record.state.value,
            sequence=record.sequence,
            send_attempts=record.send_attempts,
            latest_result_hash=record.latest_result_hash,
            cancel_effective_at=record.cancel_effective_at,
            created_at=record.created_at,
            updated_at=record.updated_at,
            record_hash=record.record_hash,
            request_payload=_json(request),
            record_payload=_json(record),
        )

    @staticmethod
    def _update_row(row: OrderCancelRecordORM, record: object) -> None:
        from quantos.execution.broker_cancellation import OrderCancelRecord

        assert isinstance(record, OrderCancelRecord)
        row.state = record.state.value
        row.sequence = record.sequence
        row.send_attempts = record.send_attempts
        row.latest_result_hash = record.latest_result_hash
        row.cancel_effective_at = record.cancel_effective_at
        row.updated_at = record.updated_at
        row.record_hash = record.record_hash
        row.record_payload = _json(record)

    @staticmethod
    def _event_row(order_id: UUID, event: OrderCancelEvent) -> OrderCancelEventORM:
        return OrderCancelEventORM(
            cancel_event_id=event.cancel_event_id,
            cancel_record_id=event.cancel_record_id,
            order_id=order_id,
            sequence=event.sequence,
            event_type=event.event_type.value,
            state_before=None
            if event.state_before is None
            else event.state_before.value,
            state_after=event.state_after.value,
            result_or_report_hash=event.result_or_report_hash,
            effective_at=event.effective_at,
            reason_code=event.reason_code,
            event_hash=event.event_hash,
            event_payload=_json(event),
        )

    @staticmethod
    def _audit_row(audit: OrderCancelAuditRecord) -> OrderCancelAuditRecordORM:
        return OrderCancelAuditRecordORM(
            audit_id=audit.audit_id,
            cancel_record_id=audit.cancel_record_id,
            order_id=audit.order_id,
            sequence=audit.sequence,
            state=audit.state.value,
            audit_hash=audit.audit_hash,
            audit_payload=_json(audit),
        )

    @staticmethod
    def _reconciliation_row(
        record: BrokerOrderReconciliationRecord,
    ) -> BrokerOrderReconciliationRecordORM:
        return BrokerOrderReconciliationRecordORM(
            reconciliation_record_id=record.reconciliation_record_id,
            cancel_record_id=record.cancel_record_id,
            order_id=record.order_id,
            sequence=record.sequence,
            local_status=record.local_status.value,
            broker_state=record.broker_state.value,
            outcome=record.outcome.value,
            required_action=record.required_action.value,
            observed_at=record.observed_at,
            status_report_hash=record.status_report_hash,
            record_hash=record.record_hash,
            record_payload=_json(record),
        )


def _json(value: BaseModel) -> dict[str, object]:
    return cast(dict[str, object], json.loads(value.model_dump_json()))
