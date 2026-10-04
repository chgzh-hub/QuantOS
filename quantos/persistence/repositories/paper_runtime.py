"""PostgreSQL repository for durable Paper runtime orchestration facts."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from quantos.db.session import session_scope
from quantos.execution.paper_runtime import (
    PaperRuntimeError,
    PaperRuntimeErrorCode,
    PaperRuntimeEvent,
    PaperRuntimeEventProcessingStatus,
    PaperRuntimeEventRecord,
    PaperRuntimeSession,
    PaperRuntimeSnapshot,
)
from quantos.persistence.models.paper_runtime import (
    PaperRuntimeEventORM,
    PaperRuntimeSessionORM,
)


class SQLAlchemyPaperRuntimeRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self._session_factory) as session:
                yield session
        except PaperRuntimeError:
            raise
        except (IntegrityError, SQLAlchemyError, ValidationError, ValueError) as exc:
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_PERSISTENCE_FAILURE
            ) from exc

    async def create_session(self, value: PaperRuntimeSession) -> PaperRuntimeSession:
        async with self._session() as session:
            row = await session.get(PaperRuntimeSessionORM, value.runtime_session_id)
            if row is not None:
                current = self._session_model(row)
                immutable = (
                    "venue_session_id",
                    "market_session_ids",
                    "paper_account_hash",
                    "execution_policy_hash",
                    "execution_model_set_hash",
                    "market_data_authority_hash",
                    "runtime_policy_hash",
                    "created_at",
                )
                if any(
                    getattr(current, key) != getattr(value, key) for key in immutable
                ):
                    raise PaperRuntimeError(
                        PaperRuntimeErrorCode.PAPER_RUNTIME_AUTHORITY_MISMATCH
                    )
                return current
            session.add(
                PaperRuntimeSessionORM(
                    runtime_session_id=value.runtime_session_id,
                    venue_session_id=value.venue_session_id,
                    status=value.status.value,
                    status_sequence=value.status_sequence,
                    runtime_policy_hash=value.runtime_policy_hash,
                    last_semantic_time=value.last_semantic_time,
                    runtime_hash=value.runtime_hash,
                    session_payload=value.model_dump(mode="json"),
                )
            )
            await session.flush()
            return value

    async def get_session(self, runtime_session_id: UUID) -> PaperRuntimeSession | None:
        async with self._session() as session:
            row = await session.get(PaperRuntimeSessionORM, runtime_session_id)
            return None if row is None else self._session_model(row)

    async def update_session(self, value: PaperRuntimeSession) -> PaperRuntimeSession:
        async with self._session() as session:
            row = await session.scalar(
                select(PaperRuntimeSessionORM)
                .where(
                    PaperRuntimeSessionORM.runtime_session_id
                    == value.runtime_session_id
                )
                .with_for_update()
            )
            if row is None:
                raise PaperRuntimeError(
                    PaperRuntimeErrorCode.PAPER_RUNTIME_AUTHORITY_MISMATCH
                )
            current = self._session_model(row)
            if value.status_sequence < current.status_sequence:
                raise PaperRuntimeError(
                    PaperRuntimeErrorCode.PAPER_RUNTIME_INVALID_TRANSITION
                )
            row.status = value.status.value
            row.status_sequence = value.status_sequence
            row.last_semantic_time = value.last_semantic_time
            row.runtime_hash = value.runtime_hash
            row.session_payload = value.model_dump(mode="json")
            row.updated_at = value.last_semantic_time
            await session.flush()
            return value

    async def next_sequence(self, runtime_session_id: UUID) -> int:
        async with self._session() as session:
            latest = await session.scalar(
                select(func.max(PaperRuntimeEventORM.sequence)).where(
                    PaperRuntimeEventORM.runtime_session_id == runtime_session_id
                )
            )
            return int(latest or 0) + 1

    async def append_event(
        self, event: PaperRuntimeEvent
    ) -> tuple[PaperRuntimeEvent, PaperRuntimeEventRecord]:
        async with self._session() as session:
            session_row = await session.get(
                PaperRuntimeSessionORM, event.runtime_session_id
            )
            if session_row is None:
                raise PaperRuntimeError(
                    PaperRuntimeErrorCode.PAPER_RUNTIME_AUTHORITY_MISMATCH
                )
            row = await session.get(PaperRuntimeEventORM, event.runtime_event_id)
            if row is not None:
                existing = self._event_model(row)
                if existing.event_hash != event.event_hash:
                    raise PaperRuntimeError(
                        PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_IDENTITY_CONFLICT
                    )
                return existing, self._record_model(row)
            expected = await session.scalar(
                select(func.max(PaperRuntimeEventORM.sequence)).where(
                    PaperRuntimeEventORM.runtime_session_id == event.runtime_session_id
                )
            )
            if event.sequence != int(expected or 0) + 1:
                raise PaperRuntimeError(
                    PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_SEQUENCE_INVALID
                )
            record = PaperRuntimeEventRecord.pending(event)
            session.add(self._event_row(event, record))
            await session.flush()
            return event, record

    async def update_record(
        self, value: PaperRuntimeEventRecord
    ) -> PaperRuntimeEventRecord:
        async with self._session() as session:
            row = await session.scalar(
                select(PaperRuntimeEventORM)
                .where(PaperRuntimeEventORM.runtime_event_id == value.runtime_event_id)
                .with_for_update()
            )
            if row is None or row.event_hash != value.event_hash:
                raise PaperRuntimeError(
                    PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_IDENTITY_CONFLICT
                )
            current = self._record_model(row)
            if value.processing_attempt < current.processing_attempt:
                raise PaperRuntimeError(
                    PaperRuntimeErrorCode.PAPER_RUNTIME_INTEGRITY_FAILURE
                )
            row.processing_status = value.status.value
            row.processing_attempt = value.processing_attempt
            row.result_hash = None if value.result is None else value.result.result_hash
            row.record_payload = value.model_dump(mode="json")
            row.updated_at = (
                value.completed_semantic_time
                or value.started_semantic_time
                or self._event_model(row).semantic_timestamp
            )
            await session.flush()
            return value

    async def snapshot(self, runtime_session_id: UUID) -> PaperRuntimeSnapshot:
        async with self._session() as session:
            session_row = await session.get(PaperRuntimeSessionORM, runtime_session_id)
            if session_row is None:
                raise PaperRuntimeError(
                    PaperRuntimeErrorCode.PAPER_RUNTIME_AUTHORITY_MISMATCH
                )
            rows = tuple(
                await session.scalars(
                    select(PaperRuntimeEventORM)
                    .where(
                        PaperRuntimeEventORM.runtime_session_id == runtime_session_id
                    )
                    .order_by(PaperRuntimeEventORM.sequence)
                )
            )
            return PaperRuntimeSnapshot(
                session=self._session_model(session_row),
                events=tuple(self._event_model(row) for row in rows),
                records=tuple(self._record_model(row) for row in rows),
            )

    async def processing_records(
        self, runtime_session_id: UUID
    ) -> tuple[tuple[PaperRuntimeEvent, PaperRuntimeEventRecord], ...]:
        snapshot = await self.snapshot(runtime_session_id)
        by_id = {event.runtime_event_id: event for event in snapshot.events}
        return tuple(
            (by_id[record.runtime_event_id], record)
            for record in snapshot.records
            if record.status is PaperRuntimeEventProcessingStatus.PROCESSING
        )

    @staticmethod
    def _event_row(
        event: PaperRuntimeEvent, record: PaperRuntimeEventRecord
    ) -> PaperRuntimeEventORM:
        return PaperRuntimeEventORM(
            runtime_event_id=event.runtime_event_id,
            runtime_session_id=event.runtime_session_id,
            event_type=event.event_type.value,
            semantic_timestamp=event.semantic_timestamp,
            priority=int(event.priority),
            sequence=event.sequence,
            correlation_identity=event.correlation_identity,
            payload_hash=event.payload_hash,
            event_hash=event.event_hash,
            processing_status=record.status.value,
            processing_attempt=record.processing_attempt,
            result_hash=None,
            event_payload=event.model_dump(mode="json"),
            record_payload=record.model_dump(mode="json"),
        )

    @staticmethod
    def _session_model(row: PaperRuntimeSessionORM) -> PaperRuntimeSession:
        return PaperRuntimeSession.model_validate(row.session_payload)

    @staticmethod
    def _event_model(row: PaperRuntimeEventORM) -> PaperRuntimeEvent:
        return PaperRuntimeEvent.model_validate(row.event_payload)

    @staticmethod
    def _record_model(row: PaperRuntimeEventORM) -> PaperRuntimeEventRecord:
        return PaperRuntimeEventRecord.model_validate(row.record_payload)
