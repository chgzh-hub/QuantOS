"""PostgreSQL repository for durable simulated paper-venue facts."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from quantos.db.session import session_scope
from quantos.execution.paper_venue import (
    DurablePaperVenueOrderStatus,
    PaperVenueError,
    PaperVenueErrorCode,
    PaperVenueEvent,
    PaperVenueEventType,
    PaperVenueFill,
    PaperVenueOrder,
    PaperVenueSession,
    PaperVenueSessionStatus,
    PaperVenueSnapshot,
)
from quantos.persistence.models.paper_venue import (
    PaperVenueEventORM,
    PaperVenueFillORM,
    PaperVenueOrderORM,
    PaperVenueSessionORM,
)


class SQLAlchemyPaperVenueRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self._session_factory) as session:
                yield session
        except PaperVenueError:
            raise
        except (IntegrityError, SQLAlchemyError, ValidationError, ValueError) as exc:
            raise PaperVenueError(
                PaperVenueErrorCode.PAPER_VENUE_PERSISTENCE_FAILURE
            ) from exc

    async def open_session(self, value: PaperVenueSession) -> PaperVenueSession:
        async with self._session() as session:
            row = await session.get(PaperVenueSessionORM, value.session_id)
            if row is not None:
                existing = self._session_model(row)
                if any(
                    getattr(existing, field) != getattr(value, field)
                    for field in (
                        "venue_identity_hash",
                        "paper_account_hash",
                        "execution_policy_hash",
                        "execution_model_set_hash",
                        "market_data_authority_hash",
                        "randomness_policy_hash",
                        "scenario_authority",
                        "opened_at",
                    )
                ):
                    raise PaperVenueError(
                        PaperVenueErrorCode.PAPER_VENUE_SESSION_AUTHORITY_MISMATCH
                    )
                return existing
            session.add(self._session_row(value))
            await session.flush()
            event = PaperVenueEvent.create(
                session_id=value.session_id,
                venue_order_id=None,
                sequence=1,
                event_type=PaperVenueEventType.SESSION_OPENED,
                before_status=None,
                after_status=value.status.value,
                payload={"session_hash": value.session_hash},
                effective_timestamp=value.opened_at,
            )
            session.add(self._event_row(event))
            await session.flush()
            return value

    async def get_session(self, session_id: UUID) -> PaperVenueSession | None:
        async with self._session() as session:
            row = await session.get(PaperVenueSessionORM, session_id)
            return None if row is None else self._session_model(row)

    async def get_order_by_client(
        self, session_id: UUID, client_order_id: str
    ) -> PaperVenueOrder | None:
        async with self._session() as session:
            row = await session.scalar(
                select(PaperVenueOrderORM).where(
                    PaperVenueOrderORM.session_id == session_id,
                    PaperVenueOrderORM.client_order_id == client_order_id,
                )
            )
            return None if row is None else self._order_model(row)

    async def submit_order(self, value: PaperVenueOrder) -> PaperVenueOrder:
        async with self._session() as session:
            session_row = await self._locked_session(session, value.session_id)
            session_value = self._session_model(session_row)
            if session_value.status is not PaperVenueSessionStatus.OPEN:
                raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_SESSION_NOT_OPEN)
            existing = await session.scalar(
                select(PaperVenueOrderORM)
                .where(
                    PaperVenueOrderORM.session_id == value.session_id,
                    PaperVenueOrderORM.client_order_id == value.client_order_id,
                )
                .with_for_update()
            )
            if existing is not None:
                current = self._order_model(existing)
                if (
                    current.request_hash != value.request_hash
                    or current.venue_order_id != value.venue_order_id
                ):
                    raise PaperVenueError(
                        PaperVenueErrorCode.PAPER_VENUE_ORDER_IDENTITY_CONFLICT
                    )
                return current
            session.add(self._order_row(value))
            await session.flush()
            event = PaperVenueEvent.create(
                session_id=value.session_id,
                venue_order_id=value.venue_order_id,
                sequence=await self._next_event_sequence(session, value.session_id),
                event_type=PaperVenueEventType.ORDER_ACCEPTED,
                before_status=None,
                after_status=value.status.value,
                payload={
                    "order_hash": value.order_hash,
                    "client_order_id": value.client_order_id,
                    "request_hash": value.request_hash,
                },
                effective_timestamp=value.accepted_at,
            )
            session.add(self._event_row(event))
            await session.flush()
            return value

    async def append_fill(
        self, value: PaperVenueFill
    ) -> tuple[PaperVenueOrder, PaperVenueFill]:
        async with self._session() as session:
            session_value = self._session_model(
                await self._locked_session(session, value.session_id)
            )
            if session_value.status is not PaperVenueSessionStatus.OPEN:
                raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_SESSION_NOT_OPEN)
            order_row = await session.scalar(
                select(PaperVenueOrderORM)
                .where(PaperVenueOrderORM.venue_order_id == value.venue_order_id)
                .with_for_update()
            )
            if order_row is None:
                raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_ORDER_NOT_FOUND)
            existing = await session.scalar(
                select(PaperVenueFillORM).where(
                    PaperVenueFillORM.broker_fill_id == value.broker_fill_id
                )
            )
            if existing is not None:
                current_fill = self._fill_model(existing)
                if current_fill.fill_hash != value.fill_hash:
                    raise PaperVenueError(
                        PaperVenueErrorCode.PAPER_VENUE_FILL_IDENTITY_CONFLICT
                    )
                return self._order_model(order_row), current_fill
            before = self._order_model(order_row)
            after = before.apply_fill(value.fill_quantity)
            session.add(self._fill_row(value))
            self._update_order_row(order_row, after)
            await session.flush()
            event = PaperVenueEvent.create(
                session_id=value.session_id,
                venue_order_id=value.venue_order_id,
                sequence=await self._next_event_sequence(session, value.session_id),
                event_type=PaperVenueEventType.FILL_CREATED,
                before_status=before.status.value,
                after_status=after.status.value,
                payload={
                    "fill_hash": value.fill_hash,
                    "broker_fill_id": value.broker_fill_id,
                    "fill_quantity": str(value.fill_quantity),
                    "model_provenance_hash": value.model_provenance_hash,
                },
                effective_timestamp=value.execution_timestamp,
            )
            session.add(self._event_row(event))
            await session.flush()
            return after, value

    async def cancel_order(
        self,
        *,
        session_id: UUID,
        client_order_id: str,
        cancelled_at: datetime,
    ) -> PaperVenueOrder:
        async with self._session() as session:
            session_value = self._session_model(
                await self._locked_session(session, session_id)
            )
            if session_value.status is not PaperVenueSessionStatus.OPEN:
                raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_SESSION_NOT_OPEN)
            row = await session.scalar(
                select(PaperVenueOrderORM)
                .where(
                    PaperVenueOrderORM.session_id == session_id,
                    PaperVenueOrderORM.client_order_id == client_order_id,
                )
                .with_for_update()
            )
            if row is None:
                raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_ORDER_NOT_FOUND)
            before = self._order_model(row)
            if before.status is DurablePaperVenueOrderStatus.CANCELLED:
                return before
            after = before.cancel(cancelled_at=cancelled_at)
            self._update_order_row(row, after)
            event = PaperVenueEvent.create(
                session_id=session_id,
                venue_order_id=after.venue_order_id,
                sequence=await self._next_event_sequence(session, session_id),
                event_type=PaperVenueEventType.CANCEL_ACCEPTED,
                before_status=before.status.value,
                after_status=after.status.value,
                payload={"order_hash": after.order_hash},
                effective_timestamp=cancelled_at,
            )
            session.add(self._event_row(event))
            await session.flush()
            return after

    async def expire_order(
        self,
        *,
        session_id: UUID,
        venue_order_id: str,
        expired_at: datetime,
    ) -> PaperVenueOrder:
        async with self._session() as session:
            session_value = self._session_model(
                await self._locked_session(session, session_id)
            )
            if session_value.status is not PaperVenueSessionStatus.OPEN:
                raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_SESSION_NOT_OPEN)
            row = await session.scalar(
                select(PaperVenueOrderORM)
                .where(
                    PaperVenueOrderORM.session_id == session_id,
                    PaperVenueOrderORM.venue_order_id == venue_order_id,
                )
                .with_for_update()
            )
            if row is None:
                raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_ORDER_NOT_FOUND)
            before = self._order_model(row)
            if before.status is DurablePaperVenueOrderStatus.EXPIRED:
                return before
            after = before.expire(expired_at=expired_at)
            self._update_order_row(row, after)
            event = PaperVenueEvent.create(
                session_id=session_id,
                venue_order_id=venue_order_id,
                sequence=await self._next_event_sequence(session, session_id),
                event_type=PaperVenueEventType.ORDER_EXPIRED,
                before_status=before.status.value,
                after_status=after.status.value,
                payload={
                    "order_hash": after.order_hash,
                    "reason_code": "SESSION_EXPIRED",
                    "local_status_mapping": "cancelled",
                },
                effective_timestamp=expired_at,
            )
            session.add(self._event_row(event))
            await session.flush()
            return after

    async def close_session(
        self, session_id: UUID, *, closed_at: datetime
    ) -> PaperVenueSession:
        async with self._session() as session:
            row = await self._locked_session(session, session_id)
            current = self._session_model(row)
            if current.status is PaperVenueSessionStatus.CLOSED:
                return current
            open_count = await session.scalar(
                select(func.count())
                .select_from(PaperVenueOrderORM)
                .where(
                    PaperVenueOrderORM.session_id == session_id,
                    PaperVenueOrderORM.status.in_(
                        (
                            DurablePaperVenueOrderStatus.OPEN.value,
                            DurablePaperVenueOrderStatus.PARTIALLY_FILLED.value,
                            DurablePaperVenueOrderStatus.ACCEPTED.value,
                        )
                    ),
                )
            )
            if open_count:
                raise PaperVenueError(
                    PaperVenueErrorCode.PAPER_VENUE_SESSION_CLOSE_BLOCKED
                )
            updated = current.close(closed_at=closed_at)
            self._update_session_row(row, updated)
            event = PaperVenueEvent.create(
                session_id=session_id,
                venue_order_id=None,
                sequence=await self._next_event_sequence(session, session_id),
                event_type=PaperVenueEventType.SESSION_CLOSED,
                before_status=current.status.value,
                after_status=updated.status.value,
                payload={"session_hash": updated.session_hash},
                effective_timestamp=closed_at,
            )
            session.add(self._event_row(event))
            await session.flush()
            return updated

    async def snapshot(self, session_id: UUID) -> PaperVenueSnapshot:
        async with self._session() as session:
            session_row = await session.get(PaperVenueSessionORM, session_id)
            if session_row is None:
                raise PaperVenueError(
                    PaperVenueErrorCode.PAPER_VENUE_SESSION_AUTHORITY_MISMATCH
                )
            order_rows = tuple(
                await session.scalars(
                    select(PaperVenueOrderORM)
                    .where(PaperVenueOrderORM.session_id == session_id)
                    .order_by(
                        PaperVenueOrderORM.accepted_at,
                        PaperVenueOrderORM.venue_order_id,
                    )
                )
            )
            fill_rows = tuple(
                await session.scalars(
                    select(PaperVenueFillORM)
                    .where(PaperVenueFillORM.session_id == session_id)
                    .order_by(
                        PaperVenueFillORM.venue_order_id, PaperVenueFillORM.sequence
                    )
                )
            )
            event_rows = tuple(
                await session.scalars(
                    select(PaperVenueEventORM)
                    .where(PaperVenueEventORM.session_id == session_id)
                    .order_by(PaperVenueEventORM.sequence)
                )
            )
            return PaperVenueSnapshot(
                session=self._session_model(session_row),
                orders=tuple(self._order_model(row) for row in order_rows),
                fills=tuple(self._fill_model(row) for row in fill_rows),
                events=tuple(self._event_model(row) for row in event_rows),
            )

    async def open_orders(self, session_id: UUID) -> tuple[PaperVenueOrder, ...]:
        snapshot = await self.snapshot(session_id)
        return tuple(
            order
            for order in snapshot.orders
            if order.status
            in {
                DurablePaperVenueOrderStatus.OPEN,
                DurablePaperVenueOrderStatus.PARTIALLY_FILLED,
                DurablePaperVenueOrderStatus.ACCEPTED,
            }
        )

    async def _locked_session(
        self, session: AsyncSession, session_id: UUID
    ) -> PaperVenueSessionORM:
        row = await session.scalar(
            select(PaperVenueSessionORM)
            .where(PaperVenueSessionORM.session_id == session_id)
            .with_for_update()
        )
        if row is None:
            raise PaperVenueError(
                PaperVenueErrorCode.PAPER_VENUE_SESSION_AUTHORITY_MISMATCH
            )
        return row

    async def _next_event_sequence(
        self, session: AsyncSession, session_id: UUID
    ) -> int:
        latest = await session.scalar(
            select(func.max(PaperVenueEventORM.sequence)).where(
                PaperVenueEventORM.session_id == session_id
            )
        )
        return int(latest or 0) + 1

    @staticmethod
    def _session_row(value: PaperVenueSession) -> PaperVenueSessionORM:
        return PaperVenueSessionORM(
            session_id=value.session_id,
            venue_identity_hash=value.venue_identity_hash,
            paper_account_hash=value.paper_account_hash,
            execution_policy_hash=value.execution_policy_hash,
            execution_model_set_hash=value.execution_model_set_hash,
            market_data_authority_hash=value.market_data_authority_hash,
            randomness_policy_hash=value.randomness_policy_hash,
            status=value.status.value,
            opened_at=value.opened_at,
            closed_at=value.closed_at,
            session_hash=value.session_hash,
            session_payload=value.model_dump(mode="json"),
        )

    @staticmethod
    def _order_row(value: PaperVenueOrder) -> PaperVenueOrderORM:
        return PaperVenueOrderORM(
            venue_order_id=value.venue_order_id,
            session_id=value.session_id,
            client_order_id=value.client_order_id,
            local_order_id=value.local_order_id,
            request_hash=value.request_hash,
            status=value.status.value,
            quantity=value.quantity,
            filled_quantity=value.filled_quantity,
            accepted_at=value.accepted_at,
            cancelled_at=value.cancelled_at,
            expired_at=value.expired_at,
            order_hash=value.order_hash,
            order_payload=value.model_dump(mode="json"),
        )

    @staticmethod
    def _fill_row(value: PaperVenueFill) -> PaperVenueFillORM:
        return PaperVenueFillORM(
            paper_fill_id=value.paper_fill_id,
            broker_fill_id=value.broker_fill_id,
            session_id=value.session_id,
            venue_order_id=value.venue_order_id,
            sequence=value.sequence,
            fill_quantity=value.fill_quantity,
            fill_price=value.fill_price,
            commission=value.commission,
            execution_timestamp=value.execution_timestamp,
            market_context_hash=value.market_context_hash,
            model_provenance_hash=value.model_provenance_hash,
            fill_hash=value.fill_hash,
            fill_payload=value.model_dump(mode="json"),
        )

    @staticmethod
    def _event_row(value: PaperVenueEvent) -> PaperVenueEventORM:
        return PaperVenueEventORM(
            event_id=value.event_id,
            session_id=value.session_id,
            venue_order_id=value.venue_order_id,
            sequence=value.sequence,
            event_type=value.event_type.value,
            before_status=value.before_status,
            after_status=value.after_status,
            payload_hash=value.payload_hash,
            effective_timestamp=value.effective_timestamp,
            event_hash=value.event_hash,
            event_payload=value.model_dump(mode="json"),
        )

    @staticmethod
    def _update_order_row(row: PaperVenueOrderORM, value: PaperVenueOrder) -> None:
        row.status = value.status.value
        row.filled_quantity = value.filled_quantity
        row.cancelled_at = value.cancelled_at
        row.expired_at = value.expired_at
        row.order_hash = value.order_hash
        row.order_payload = value.model_dump(mode="json")
        row.updated_at = value.cancelled_at or value.expired_at or value.accepted_at

    @staticmethod
    def _update_session_row(
        row: PaperVenueSessionORM, value: PaperVenueSession
    ) -> None:
        row.status = value.status.value
        row.closed_at = value.closed_at
        row.session_hash = value.session_hash
        row.session_payload = value.model_dump(mode="json")
        row.updated_at = value.closed_at or value.opened_at

    @staticmethod
    def _session_model(row: PaperVenueSessionORM) -> PaperVenueSession:
        return PaperVenueSession.model_validate(row.session_payload)

    @staticmethod
    def _order_model(row: PaperVenueOrderORM) -> PaperVenueOrder:
        return PaperVenueOrder.model_validate(row.order_payload)

    @staticmethod
    def _fill_model(row: PaperVenueFillORM) -> PaperVenueFill:
        return PaperVenueFill.model_validate(row.fill_payload)

    @staticmethod
    def _event_model(row: PaperVenueEventORM) -> PaperVenueEvent:
        return PaperVenueEvent.model_validate(row.event_payload)
