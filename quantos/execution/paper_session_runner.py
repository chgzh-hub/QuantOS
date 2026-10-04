"""Deterministic end-to-end engineering runner for Paper orchestration."""

from __future__ import annotations

from uuid import UUID

from quantos.execution.paper_runtime import (
    DeterministicRuntimeClock,
    PaperRuntimeDispatcher,
    PaperRuntimeError,
    PaperRuntimeErrorCode,
    PaperRuntimeEvent,
    PaperRuntimeEventProcessingStatus,
    PaperRuntimeEventRecord,
    PaperRuntimeReadinessState,
    PaperRuntimeReplayResult,
    PaperRuntimeSession,
    PaperRuntimeSnapshot,
    PaperRuntimeStatus,
    PaperSessionRunResult,
    PaperSessionRunSpec,
)
from quantos.execution.paper_runtime_service import (
    PaperRuntimeCoordinator,
    PaperRuntimeRepository,
)


class InMemoryPaperRuntimeRepository(PaperRuntimeRepository):
    """Test projection; PostgreSQL remains the durable production authority."""

    def __init__(self) -> None:
        self._sessions: dict[UUID, PaperRuntimeSession] = {}
        self._events: dict[UUID, list[PaperRuntimeEvent]] = {}
        self._records: dict[UUID, dict[UUID, PaperRuntimeEventRecord]] = {}

    async def create_session(self, value: PaperRuntimeSession) -> PaperRuntimeSession:
        existing = self._sessions.get(value.runtime_session_id)
        if existing is not None:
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
            if any(getattr(existing, key) != getattr(value, key) for key in immutable):
                raise PaperRuntimeError(
                    PaperRuntimeErrorCode.PAPER_RUNTIME_AUTHORITY_MISMATCH
                )
            return existing
        self._sessions[value.runtime_session_id] = value
        self._events[value.runtime_session_id] = []
        self._records[value.runtime_session_id] = {}
        return value

    async def get_session(self, runtime_session_id: UUID) -> PaperRuntimeSession | None:
        return self._sessions.get(runtime_session_id)

    async def update_session(self, value: PaperRuntimeSession) -> PaperRuntimeSession:
        if value.runtime_session_id not in self._sessions:
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_AUTHORITY_MISMATCH
            )
        self._sessions[value.runtime_session_id] = value
        return value

    async def next_sequence(self, runtime_session_id: UUID) -> int:
        return len(self._events.get(runtime_session_id, ())) + 1

    async def append_event(
        self, event: PaperRuntimeEvent
    ) -> tuple[PaperRuntimeEvent, PaperRuntimeEventRecord]:
        records = self._records.get(event.runtime_session_id)
        events = self._events.get(event.runtime_session_id)
        if records is None or events is None:
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_AUTHORITY_MISMATCH
            )
        existing = records.get(event.runtime_event_id)
        if existing is not None:
            existing_event = next(
                item
                for item in events
                if item.runtime_event_id == event.runtime_event_id
            )
            if existing_event.event_hash != event.event_hash:
                raise PaperRuntimeError(
                    PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_IDENTITY_CONFLICT
                )
            return existing_event, existing
        if event.sequence != len(events) + 1:
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_SEQUENCE_INVALID
            )
        record = PaperRuntimeEventRecord.pending(event)
        events.append(event)
        records[event.runtime_event_id] = record
        return event, record

    async def update_record(
        self, value: PaperRuntimeEventRecord
    ) -> PaperRuntimeEventRecord:
        records = self._records.get(value.runtime_session_id)
        if records is None or value.runtime_event_id not in records:
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_IDENTITY_CONFLICT
            )
        records[value.runtime_event_id] = value
        return value

    async def snapshot(self, runtime_session_id: UUID) -> PaperRuntimeSnapshot:
        session = self._sessions.get(runtime_session_id)
        if session is None:
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_AUTHORITY_MISMATCH
            )
        events = tuple(self._events[runtime_session_id])
        records = self._records[runtime_session_id]
        return PaperRuntimeSnapshot(
            session=session,
            events=events,
            records=tuple(records[event.runtime_event_id] for event in events),
        )

    async def processing_records(
        self, runtime_session_id: UUID
    ) -> tuple[tuple[PaperRuntimeEvent, PaperRuntimeEventRecord], ...]:
        snapshot = await self.snapshot(runtime_session_id)
        records = {item.runtime_event_id: item for item in snapshot.records}
        return tuple(
            (event, records[event.runtime_event_id])
            for event in snapshot.events
            if records[event.runtime_event_id].status
            is PaperRuntimeEventProcessingStatus.PROCESSING
        )


class PaperSessionRunner:
    """Run explicit synthetic actions through formal service dispatch."""

    def __init__(
        self,
        *,
        repository: PaperRuntimeRepository,
        dispatcher: PaperRuntimeDispatcher,
    ) -> None:
        self._repository = repository
        self._dispatcher = dispatcher

    async def run(self, spec: PaperSessionRunSpec) -> PaperSessionRunResult:
        coordinator = PaperRuntimeCoordinator(
            repository=self._repository,
            dispatcher=self._dispatcher,
            policy=spec.runtime_policy,
            priority_policy=spec.priority_policy,
        )
        session = await coordinator.create(
            venue_session_id=spec.venue_session_id,
            market_session_ids=spec.market_session_ids,
            paper_account_hash=spec.paper_account_hash,
            execution_policy_hash=spec.execution_policy_hash,
            execution_model_set_hash=spec.execution_model_set_hash,
            market_data_authority_hash=spec.market_data_authority_hash,
            clock=spec.initial_clock,
        )
        await coordinator.start(session.runtime_session_id, clock=spec.initial_clock)
        for action in spec.actions:
            await coordinator.enqueue(
                session.runtime_session_id,
                event_type=action.event_type,
                clock=DeterministicRuntimeClock(
                    current_time=action.semantic_timestamp,
                    tick=spec.initial_clock.tick + 1,
                ),
                correlation_identity=action.correlation_identity,
                payload=action.payload,
            )
        await coordinator.run_until_idle(session.runtime_session_id)
        snapshot = await self._repository.snapshot(session.runtime_session_id)
        if any(
            record.status is not PaperRuntimeEventProcessingStatus.COMPLETED
            for record in snapshot.records
        ):
            raise PaperRuntimeError(PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_BLOCKED)
        final_time = max(
            (event.semantic_timestamp for event in snapshot.events),
            default=spec.initial_clock.current_time,
        )
        await coordinator.stop(
            session.runtime_session_id,
            clock=DeterministicRuntimeClock(current_time=final_time, tick=10_000),
        )
        snapshot = await self._repository.snapshot(session.runtime_session_id)
        if snapshot.session.status is not PaperRuntimeStatus.STOPPED:
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_INTEGRITY_FAILURE
            )
        PaperRuntimeReplayResult.replay(snapshot)
        (
            venue_order_hashes,
            fill_hashes,
            trade_hashes,
            accounting_hash,
            order_states,
            reconciliation_status,
        ) = await self._dispatcher.summarize()
        readiness = PaperRuntimeReadinessState.READY_FOR_ENGINEERING_RUN
        return PaperSessionRunResult.create(
            spec=spec,
            snapshot=snapshot,
            venue_order_hashes=venue_order_hashes,
            fill_hashes=fill_hashes,
            trade_hashes=trade_hashes,
            final_accounting_state_hash=accounting_hash,
            final_order_states=order_states,
            reconciliation_status=reconciliation_status,
            readiness=readiness,
        )
