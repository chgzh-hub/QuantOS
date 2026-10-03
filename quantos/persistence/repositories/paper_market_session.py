"""PostgreSQL repository for Paper market-session lifecycle facts."""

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
from quantos.execution.paper_market_session import (
    PaperMarketSession,
    PaperMarketSessionError,
    PaperMarketSessionErrorCode,
    PaperMarketSessionEvent,
    PaperMarketSessionEventType,
    PaperMarketSessionSnapshot,
    PaperMarketSessionStatus,
    PaperMatchingEvaluation,
    PaperOrderTimeInForce,
    PaperVenueLifecyclePolicy,
    PaperVenueOrderBinding,
)
from quantos.execution.paper_venue import PaperVenueOrder
from quantos.persistence.models.paper_market_session import (
    PaperMarketSessionEventORM,
    PaperMarketSessionORM,
)


class SQLAlchemyPaperMarketSessionRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self._session_factory) as session:
                yield session
        except PaperMarketSessionError:
            raise
        except (IntegrityError, SQLAlchemyError, ValidationError, ValueError) as exc:
            raise PaperMarketSessionError(
                PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_PERSISTENCE_FAILURE
            ) from exc

    async def create(self, value: PaperMarketSession) -> PaperMarketSession:
        async with self._session() as session:
            row = await session.get(PaperMarketSessionORM, value.market_session_id)
            if row is not None:
                current = self._session_model(row)
                immutable_fields = (
                    "venue_session_id",
                    "instrument_id",
                    "symbol",
                    "exchange",
                    "session_date",
                    "opened_at",
                    "scheduled_close_at",
                    "lifecycle_policy_hash",
                    "market_authority_hash",
                )
                if any(
                    getattr(current, field) != getattr(value, field)
                    for field in immutable_fields
                ):
                    raise PaperMarketSessionError(
                        PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_AUTHORITY_MISMATCH
                    )
                return current
            session.add(self._session_row(value))
            await session.flush()
            event = PaperMarketSessionEvent.create(
                market_session_id=value.market_session_id,
                sequence=1,
                event_type=PaperMarketSessionEventType.SESSION_CREATED,
                previous_status=PaperMarketSessionStatus.PRE_OPEN,
                new_status=PaperMarketSessionStatus.PRE_OPEN,
                reason_code="EXPLICIT_ENGINEERING_SESSION_CREATED",
                effective_at=value.opened_at,
                payload={"session_hash": value.session_hash},
            )
            session.add(self._event_row(event))
            await session.flush()
            return value

    async def get(self, market_session_id: UUID) -> PaperMarketSession | None:
        async with self._session() as session:
            row = await session.get(PaperMarketSessionORM, market_session_id)
            return None if row is None else self._session_model(row)

    async def transition(
        self,
        market_session_id: UUID,
        *,
        new_status: PaperMarketSessionStatus,
        reason_code: str,
        effective_at: datetime,
    ) -> PaperMarketSession:
        async with self._session() as session:
            row = await self._locked_session(session, market_session_id)
            current = self._session_model(row)
            if current.status is new_status:
                return current
            updated = current.transition(new_status, effective_at=effective_at)
            self._update_session_row(row, updated)
            event = PaperMarketSessionEvent.create(
                market_session_id=market_session_id,
                sequence=await self._next_sequence(session, market_session_id),
                event_type=PaperMarketSessionEventType.SESSION_TRANSITIONED,
                previous_status=current.status,
                new_status=updated.status,
                reason_code=reason_code,
                effective_at=effective_at,
                payload={
                    "before_session_hash": current.session_hash,
                    "after_session_hash": updated.session_hash,
                    "status_sequence": updated.status_sequence,
                },
            )
            session.add(self._event_row(event))
            await session.flush()
            return updated

    async def bind_order(
        self,
        *,
        market_session_id: UUID,
        order: PaperVenueOrder,
        time_in_force: PaperOrderTimeInForce,
        policy: PaperVenueLifecyclePolicy,
    ) -> PaperVenueOrderBinding:
        async with self._session() as session:
            session_row = await self._locked_session(session, market_session_id)
            market_session = self._session_model(session_row)
            if market_session.lifecycle_policy_hash != policy.lifecycle_policy_hash:
                raise PaperMarketSessionError(
                    PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_AUTHORITY_MISMATCH
                )
            existing = await self._binding_for_order(
                session, market_session_id, order.venue_order_id
            )
            if existing is not None:
                if existing.time_in_force is not time_in_force:
                    raise PaperMarketSessionError(
                        PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_ORDER_BINDING_CONFLICT
                    )
                return existing
            if not policy.allows_submit(market_session.status, order.order_type):
                code = (
                    PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_PREOPEN_MARKET_BLOCKED
                    if market_session.status is PaperMarketSessionStatus.PRE_OPEN
                    and order.order_type.value == "market"
                    else PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_SUBMIT_BLOCKED
                )
                raise PaperMarketSessionError(code)
            sequence = await self._next_sequence(session, market_session_id)
            binding = PaperVenueOrderBinding.create(
                market_session=market_session,
                order=order,
                time_in_force=time_in_force,
                priority_sequence=sequence,
            )
            event = PaperMarketSessionEvent.create(
                market_session_id=market_session_id,
                sequence=sequence,
                event_type=PaperMarketSessionEventType.ORDER_BOUND,
                previous_status=market_session.status,
                new_status=market_session.status,
                reason_code="EXPLICIT_TIF_ORDER_BOUND",
                effective_at=order.accepted_at,
                payload=binding.event_payload(),
            )
            session.add(self._event_row(event))
            await session.flush()
            return binding

    async def record_evaluation(
        self, value: PaperMatchingEvaluation
    ) -> PaperMatchingEvaluation:
        async with self._session() as session:
            session_row = await self._locked_session(session, value.market_session_id)
            market_session = self._session_model(session_row)
            existing = await self._evaluation_for_context(
                session, value.market_session_id, value.context_id
            )
            if existing is not None:
                if (
                    existing.context_hash != value.context_hash
                    or existing.evaluation_hash != value.evaluation_hash
                ):
                    raise PaperMarketSessionError(
                        PaperMarketSessionErrorCode.PAPER_MATCHING_EVALUATION_CONFLICT
                    )
                return existing
            event = PaperMarketSessionEvent.create(
                market_session_id=value.market_session_id,
                sequence=await self._next_sequence(session, value.market_session_id),
                event_type=PaperMarketSessionEventType.MATCHING_EVALUATED,
                previous_status=market_session.status,
                new_status=market_session.status,
                reason_code="EXPLICIT_MARKET_CONTEXT_EVALUATION",
                effective_at=value.evaluated_at,
                payload=value.event_payload(),
            )
            session.add(self._event_row(event))
            await session.flush()
            return value

    async def record_close_order_action(
        self,
        *,
        market_session_id: UUID,
        venue_order_id: str,
        event_type: PaperMarketSessionEventType,
        reason_code: str,
        effective_at: datetime,
        payload: dict[str, object],
    ) -> PaperMarketSessionEvent:
        if event_type not in {
            PaperMarketSessionEventType.ORDER_EXPIRED,
            PaperMarketSessionEventType.GTC_CARRY_FORWARD_PENDING,
        }:
            raise PaperMarketSessionError(
                PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_AUTHORITY_MISMATCH
            )
        async with self._session() as session:
            session_row = await self._locked_session(session, market_session_id)
            market_session = self._session_model(session_row)
            existing = await self._close_action_for_order(
                session, market_session_id, venue_order_id, event_type
            )
            if existing is not None:
                return existing
            event = PaperMarketSessionEvent.create(
                market_session_id=market_session_id,
                sequence=await self._next_sequence(session, market_session_id),
                event_type=event_type,
                previous_status=market_session.status,
                new_status=market_session.status,
                reason_code=reason_code,
                effective_at=effective_at,
                payload={"venue_order_id": venue_order_id, **payload},
            )
            session.add(self._event_row(event))
            await session.flush()
            return event

    async def snapshot(self, market_session_id: UUID) -> PaperMarketSessionSnapshot:
        async with self._session() as session:
            row = await session.get(PaperMarketSessionORM, market_session_id)
            if row is None:
                raise PaperMarketSessionError(
                    PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_AUTHORITY_MISMATCH
                )
            event_rows = tuple(
                await session.scalars(
                    select(PaperMarketSessionEventORM)
                    .where(
                        PaperMarketSessionEventORM.market_session_id
                        == market_session_id
                    )
                    .order_by(PaperMarketSessionEventORM.sequence)
                )
            )
            return PaperMarketSessionSnapshot(
                session=self._session_model(row),
                events=tuple(self._event_model(item) for item in event_rows),
            )

    async def _locked_session(
        self, session: AsyncSession, market_session_id: UUID
    ) -> PaperMarketSessionORM:
        row = await session.scalar(
            select(PaperMarketSessionORM)
            .where(PaperMarketSessionORM.market_session_id == market_session_id)
            .with_for_update()
        )
        if row is None:
            raise PaperMarketSessionError(
                PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_AUTHORITY_MISMATCH
            )
        return row

    async def _next_sequence(
        self, session: AsyncSession, market_session_id: UUID
    ) -> int:
        latest = await session.scalar(
            select(func.max(PaperMarketSessionEventORM.sequence)).where(
                PaperMarketSessionEventORM.market_session_id == market_session_id
            )
        )
        return int(latest or 0) + 1

    async def _binding_for_order(
        self, session: AsyncSession, market_session_id: UUID, venue_order_id: str
    ) -> PaperVenueOrderBinding | None:
        rows = await session.scalars(
            select(PaperMarketSessionEventORM).where(
                PaperMarketSessionEventORM.market_session_id == market_session_id,
                PaperMarketSessionEventORM.event_type
                == PaperMarketSessionEventType.ORDER_BOUND.value,
            )
        )
        for row in rows:
            event = self._event_model(row)
            if event.payload.get("venue_order_id") == venue_order_id:
                return PaperVenueOrderBinding.model_validate(event.payload)
        return None

    async def _evaluation_for_context(
        self, session: AsyncSession, market_session_id: UUID, context_id: UUID
    ) -> PaperMatchingEvaluation | None:
        rows = await session.scalars(
            select(PaperMarketSessionEventORM).where(
                PaperMarketSessionEventORM.market_session_id == market_session_id,
                PaperMarketSessionEventORM.event_type
                == PaperMarketSessionEventType.MATCHING_EVALUATED.value,
            )
        )
        for row in rows:
            event = self._event_model(row)
            if event.payload.get("context_id") == str(context_id):
                return PaperMatchingEvaluation.model_validate(event.payload)
        return None

    async def _close_action_for_order(
        self,
        session: AsyncSession,
        market_session_id: UUID,
        venue_order_id: str,
        event_type: PaperMarketSessionEventType,
    ) -> PaperMarketSessionEvent | None:
        rows = await session.scalars(
            select(PaperMarketSessionEventORM).where(
                PaperMarketSessionEventORM.market_session_id == market_session_id,
                PaperMarketSessionEventORM.event_type == event_type.value,
            )
        )
        for row in rows:
            event = self._event_model(row)
            if event.payload.get("venue_order_id") == venue_order_id:
                return event
        return None

    @staticmethod
    def _session_row(value: PaperMarketSession) -> PaperMarketSessionORM:
        return PaperMarketSessionORM(
            market_session_id=value.market_session_id,
            venue_session_id=value.venue_session_id,
            instrument_id=value.instrument_id,
            symbol=value.symbol,
            exchange=value.exchange,
            session_date=value.session_date,
            status=value.status.value,
            status_sequence=value.status_sequence,
            lifecycle_policy_hash=value.lifecycle_policy_hash,
            market_authority_hash=value.market_authority_hash,
            opened_at=value.opened_at,
            scheduled_close_at=value.scheduled_close_at,
            closed_at=value.closed_at,
            last_transition_at=value.last_transition_at,
            session_hash=value.session_hash,
            session_payload=value.model_dump(mode="json"),
        )

    @staticmethod
    def _event_row(value: PaperMarketSessionEvent) -> PaperMarketSessionEventORM:
        return PaperMarketSessionEventORM(
            event_id=value.event_id,
            market_session_id=value.market_session_id,
            sequence=value.sequence,
            event_type=value.event_type.value,
            previous_status=value.previous_status.value,
            new_status=value.new_status.value,
            reason_code=value.reason_code,
            effective_at=value.effective_at,
            payload_hash=value.payload_hash,
            event_hash=value.event_hash,
            event_payload=value.model_dump(mode="json"),
        )

    @staticmethod
    def _update_session_row(
        row: PaperMarketSessionORM, value: PaperMarketSession
    ) -> None:
        row.status = value.status.value
        row.status_sequence = value.status_sequence
        row.closed_at = value.closed_at
        row.last_transition_at = value.last_transition_at
        row.session_hash = value.session_hash
        row.session_payload = value.model_dump(mode="json")
        row.updated_at = value.last_transition_at

    @staticmethod
    def _session_model(row: PaperMarketSessionORM) -> PaperMarketSession:
        return PaperMarketSession.model_validate(row.session_payload)

    @staticmethod
    def _event_model(row: PaperMarketSessionEventORM) -> PaperMarketSessionEvent:
        return PaperMarketSessionEvent.model_validate(row.event_payload)
