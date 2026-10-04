"""Application orchestration for the deterministic Paper runtime."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from quantos.execution.paper_execution_models import PaperMarketContextV2
from quantos.execution.paper_runtime import (
    DeterministicRuntimeClock,
    PaperRuntimeCrashDisposition,
    PaperRuntimeDispatcher,
    PaperRuntimeError,
    PaperRuntimeErrorCode,
    PaperRuntimeEvent,
    PaperRuntimeEventPriorityPolicy,
    PaperRuntimeEventProcessingStatus,
    PaperRuntimeEventRecord,
    PaperRuntimeEventResult,
    PaperRuntimeEventType,
    PaperRuntimeIntegrityChecker,
    PaperRuntimePolicy,
    PaperRuntimeReadinessEvaluation,
    PaperRuntimeReadinessState,
    PaperRuntimeReconciliationRequired,
    PaperRuntimeSession,
    PaperRuntimeSnapshot,
    PaperRuntimeStatus,
)


class PaperRuntimeRepository(Protocol):
    async def create_session(
        self, value: PaperRuntimeSession
    ) -> PaperRuntimeSession: ...

    async def get_session(
        self, runtime_session_id: UUID
    ) -> PaperRuntimeSession | None: ...

    async def update_session(
        self, value: PaperRuntimeSession
    ) -> PaperRuntimeSession: ...

    async def next_sequence(self, runtime_session_id: UUID) -> int: ...

    async def append_event(
        self, event: PaperRuntimeEvent
    ) -> tuple[PaperRuntimeEvent, PaperRuntimeEventRecord]: ...

    async def update_record(
        self, value: PaperRuntimeEventRecord
    ) -> PaperRuntimeEventRecord: ...

    async def snapshot(self, runtime_session_id: UUID) -> PaperRuntimeSnapshot: ...

    async def processing_records(
        self, runtime_session_id: UUID
    ) -> tuple[tuple[PaperRuntimeEvent, PaperRuntimeEventRecord], ...]: ...


_SAFETY_EVENTS = frozenset(
    {
        PaperRuntimeEventType.RECOVERY_REQUESTED,
        PaperRuntimeEventType.RECONCILIATION_REQUESTED,
        PaperRuntimeEventType.MARKET_SESSION_TRANSITION,
        PaperRuntimeEventType.RUNTIME_PAUSE_REQUESTED,
        PaperRuntimeEventType.RUNTIME_STOP_REQUESTED,
        PaperRuntimeEventType.CANCEL_REQUESTED,
        PaperRuntimeEventType.VENUE_FILL_AVAILABLE,
    }
)


class PaperRuntimeCoordinator:
    """Schedules existing services without owning economic business logic."""

    def __init__(
        self,
        *,
        repository: PaperRuntimeRepository,
        dispatcher: PaperRuntimeDispatcher,
        policy: PaperRuntimePolicy,
        priority_policy: PaperRuntimeEventPriorityPolicy,
    ) -> None:
        if policy.priority_policy_hash != priority_policy.priority_policy_hash:
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_AUTHORITY_MISMATCH
            )
        self._repository = repository
        self._dispatcher = dispatcher
        self._policy = policy
        self._priority_policy = priority_policy

    async def create(
        self,
        *,
        venue_session_id: UUID,
        market_session_ids: tuple[UUID, ...],
        paper_account_hash: str,
        execution_policy_hash: str,
        execution_model_set_hash: str,
        market_data_authority_hash: str,
        clock: DeterministicRuntimeClock,
    ) -> PaperRuntimeSession:
        value = PaperRuntimeSession.create(
            venue_session_id=venue_session_id,
            market_session_ids=market_session_ids,
            paper_account_hash=paper_account_hash,
            execution_policy_hash=execution_policy_hash,
            execution_model_set_hash=execution_model_set_hash,
            market_data_authority_hash=market_data_authority_hash,
            clock=clock,
            policy=self._policy,
        )
        return await self._repository.create_session(value)

    async def start(
        self, runtime_session_id: UUID, *, clock: DeterministicRuntimeClock
    ) -> PaperRuntimeSession:
        current = await self._required_session(runtime_session_id)
        if current.status is PaperRuntimeStatus.RUNNING:
            return current
        updated = current.transition(
            PaperRuntimeStatus.RUNNING, semantic_time=clock.current_time
        )
        updated = await self._repository.update_session(updated)
        await self.enqueue(
            runtime_session_id,
            event_type=PaperRuntimeEventType.RUNTIME_STARTED,
            clock=clock,
            correlation_identity=f"runtime-start:{runtime_session_id}",
            payload={"runtime_hash": updated.runtime_hash},
        )
        return updated

    async def enqueue(
        self,
        runtime_session_id: UUID,
        *,
        event_type: PaperRuntimeEventType,
        clock: DeterministicRuntimeClock,
        correlation_identity: str,
        payload: dict[str, object],
    ) -> PaperRuntimeEvent:
        current = await self._required_session(runtime_session_id)
        if current.runtime_policy_hash != self._policy.runtime_policy_hash:
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_AUTHORITY_MISMATCH
            )
        if current.status in {PaperRuntimeStatus.STOPPING, PaperRuntimeStatus.STOPPED}:
            raise PaperRuntimeError(PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_BLOCKED)
        snapshot = await self._repository.snapshot(runtime_session_id)
        for existing in snapshot.events:
            if (
                existing.event_type is event_type
                and existing.correlation_identity == correlation_identity
            ):
                from quantos.portfolio.models import portfolio_semantic_hash

                if existing.payload_hash != portfolio_semantic_hash(payload):
                    raise PaperRuntimeError(
                        PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_IDENTITY_CONFLICT
                    )
                return existing
        sequence = await self._repository.next_sequence(runtime_session_id)
        event = PaperRuntimeEvent.create(
            runtime_session_id=runtime_session_id,
            event_type=event_type,
            semantic_timestamp=clock.current_time,
            sequence=sequence,
            correlation_identity=correlation_identity,
            payload=payload,
            priority_policy=self._priority_policy,
        )
        persisted, _ = await self._repository.append_event(event)
        return persisted

    async def process_event(
        self, runtime_session_id: UUID
    ) -> PaperRuntimeEventRecord | None:
        snapshot = await self._repository.snapshot(runtime_session_id)
        PaperRuntimeIntegrityChecker().validate(snapshot)
        pending = self._eligible_pending(snapshot)
        if not pending:
            return None
        event = pending[0]
        record_by_id = {item.runtime_event_id: item for item in snapshot.records}
        record = record_by_id[event.runtime_event_id].begin(event.semantic_timestamp)
        record = await self._repository.update_record(record)
        try:
            result = await self._dispatch_runtime_or_service(event)
        except PaperRuntimeReconciliationRequired:
            record = record.finish(
                status=PaperRuntimeEventProcessingStatus.RECONCILIATION_REQUIRED,
                at=event.semantic_timestamp,
                result=None,
                reason_code="DURABLE_FACT_RECONCILIATION_REQUIRED",
            )
            await self._repository.update_record(record)
            await self._mark_recovery_required(snapshot.session, event)
            return record
        except Exception:
            record = record.finish(
                status=PaperRuntimeEventProcessingStatus.FAILED,
                at=event.semantic_timestamp,
                result=None,
                reason_code="SANITIZED_RUNTIME_DISPATCH_FAILURE",
            )
            await self._repository.update_record(record)
            current = await self._required_session(runtime_session_id)
            if current.status not in {
                PaperRuntimeStatus.FAILED,
                PaperRuntimeStatus.STOPPED,
            }:
                await self._repository.update_session(
                    current.transition(
                        PaperRuntimeStatus.FAILED,
                        semantic_time=event.semantic_timestamp,
                    )
                )
            raise
        completed = record.finish(
            status=PaperRuntimeEventProcessingStatus.COMPLETED,
            at=event.semantic_timestamp,
            result=result,
        )
        return await self._repository.update_record(completed)

    async def run_steps(
        self, runtime_session_id: UUID, *, max_events: int | None = None
    ) -> tuple[PaperRuntimeEventRecord, ...]:
        limit = min(
            max_events or self._policy.max_events_per_step,
            self._policy.max_events_per_step,
        )
        values: list[PaperRuntimeEventRecord] = []
        for _ in range(limit):
            item = await self.process_event(runtime_session_id)
            if item is None:
                break
            values.append(item)
        return tuple(values)

    async def run_until_idle(
        self, runtime_session_id: UUID
    ) -> tuple[PaperRuntimeEventRecord, ...]:
        return await self.run_steps(
            runtime_session_id, max_events=self._policy.max_events_per_step
        )

    async def pause(
        self, runtime_session_id: UUID, *, clock: DeterministicRuntimeClock
    ) -> PaperRuntimeSession:
        await self.enqueue(
            runtime_session_id,
            event_type=PaperRuntimeEventType.RUNTIME_PAUSE_REQUESTED,
            clock=clock,
            correlation_identity=f"runtime-pause:{runtime_session_id}:{clock.tick}",
            payload={"semantics": "NO_BROKER_CANCEL_NO_MARKET_CLOSE"},
        )
        await self.run_until_idle(runtime_session_id)
        return await self._required_session(runtime_session_id)

    async def resume(
        self,
        runtime_session_id: UUID,
        *,
        clock: DeterministicRuntimeClock,
        readiness: PaperRuntimeReadinessEvaluation,
    ) -> PaperRuntimeSession:
        current = await self._required_session(runtime_session_id)
        if (
            readiness.runtime_session_id != runtime_session_id
            or readiness.state
            not in {
                PaperRuntimeReadinessState.READY_FOR_ENGINEERING_RUN,
                PaperRuntimeReadinessState.PAUSED,
            }
            or readiness.unresolved_reconciliation
        ):
            raise PaperRuntimeError(PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_BLOCKED)
        return await self._repository.update_session(
            current.transition(
                PaperRuntimeStatus.RUNNING, semantic_time=clock.current_time
            )
        )

    async def stop(
        self, runtime_session_id: UUID, *, clock: DeterministicRuntimeClock
    ) -> PaperRuntimeSession:
        await self.enqueue(
            runtime_session_id,
            event_type=PaperRuntimeEventType.RUNTIME_STOP_REQUESTED,
            clock=clock,
            correlation_identity=f"runtime-stop:{runtime_session_id}:{clock.tick}",
            payload={"cancel_orders": False, "close_market_session": False},
        )
        await self.run_until_idle(runtime_session_id)
        return await self._required_session(runtime_session_id)

    async def recover_processing(self, runtime_session_id: UUID) -> PaperRuntimeSession:
        current = await self._required_session(runtime_session_id)
        for event, record in await self._repository.processing_records(
            runtime_session_id
        ):
            disposition = await self._dispatcher.inspect_processing_event(event, record)
            if disposition is PaperRuntimeCrashDisposition.SAFE_RETRY:
                pending = record.model_copy(
                    update={
                        "status": PaperRuntimeEventProcessingStatus.PENDING,
                        "started_semantic_time": None,
                        "completed_semantic_time": None,
                        "reason_code": "DURABLE_INSPECTION_CONFIRMED_SAFE_RETRY",
                    }
                )
                from quantos.portfolio.models import portfolio_semantic_hash

                pending = pending.model_copy(
                    update={
                        "record_hash": portfolio_semantic_hash(
                            pending.model_dump(mode="json", exclude={"record_hash"})
                        )
                    }
                )
                await self._repository.update_record(pending)
            else:
                processing = record
                result = (
                    PaperRuntimeEventResult.create(
                        outcome="DURABLE_DOWNSTREAM_FACT_ALREADY_COMPLETED"
                    )
                    if disposition is PaperRuntimeCrashDisposition.COMPLETED
                    else None
                )
                status = (
                    PaperRuntimeEventProcessingStatus.COMPLETED
                    if result is not None
                    else PaperRuntimeEventProcessingStatus.RECONCILIATION_REQUIRED
                )
                await self._repository.update_record(
                    processing.finish(
                        status=status,
                        at=event.semantic_timestamp,
                        result=result,
                        reason_code=(
                            "DURABLE_INSPECTION_CONFIRMED_COMPLETED"
                            if result is not None
                            else "DURABLE_INSPECTION_REQUIRES_RECONCILIATION"
                        ),
                    )
                )
                if result is None:
                    current = await self._mark_recovery_required(current, event)
        return current

    async def readiness(
        self,
        runtime_session_id: UUID,
        *,
        database_available: bool,
        execution_ready: bool,
        venue_ready: bool,
        market_session_integrity: bool,
        authority_valid: bool,
    ) -> PaperRuntimeReadinessEvaluation:
        snapshot = await self._repository.snapshot(runtime_session_id)
        integrity = True
        try:
            PaperRuntimeIntegrityChecker().validate(snapshot)
        except PaperRuntimeError:
            integrity = False
        unresolved = any(
            item.status is PaperRuntimeEventProcessingStatus.RECONCILIATION_REQUIRED
            for item in snapshot.records
        )
        return PaperRuntimeReadinessEvaluation.create(
            session=snapshot.session,
            database_available=database_available,
            execution_ready=execution_ready,
            venue_ready=venue_ready,
            market_session_integrity=market_session_integrity,
            runtime_event_integrity=integrity,
            unresolved_reconciliation=unresolved,
            authority_valid=authority_valid,
            environment_valid=True,
        )

    async def _required_session(self, runtime_session_id: UUID) -> PaperRuntimeSession:
        value = await self._repository.get_session(runtime_session_id)
        if value is None:
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_AUTHORITY_MISMATCH
            )
        return value

    def _eligible_pending(
        self, snapshot: PaperRuntimeSnapshot
    ) -> tuple[PaperRuntimeEvent, ...]:
        unresolved = any(
            item.status
            in {
                PaperRuntimeEventProcessingStatus.PROCESSING,
                PaperRuntimeEventProcessingStatus.RECONCILIATION_REQUIRED,
            }
            for item in snapshot.records
        )
        values = snapshot.pending_events
        if snapshot.session.status is PaperRuntimeStatus.PAUSED or unresolved:
            return tuple(item for item in values if item.event_type in _SAFETY_EVENTS)
        if snapshot.session.status not in {
            PaperRuntimeStatus.RUNNING,
            PaperRuntimeStatus.STOPPING,
        }:
            return ()
        return values

    async def _dispatch_runtime_or_service(
        self, event: PaperRuntimeEvent
    ) -> PaperRuntimeEventResult:
        current = await self._required_session(event.runtime_session_id)
        if event.event_type is PaperRuntimeEventType.RUNTIME_STARTED:
            return PaperRuntimeEventResult.create(outcome="RUNTIME_STARTED")
        if event.event_type is PaperRuntimeEventType.RUNTIME_PAUSE_REQUESTED:
            await self._repository.update_session(
                current.transition(
                    PaperRuntimeStatus.PAUSED,
                    semantic_time=event.semantic_timestamp,
                )
            )
            return PaperRuntimeEventResult.create(outcome="RUNTIME_PAUSED")
        if event.event_type is PaperRuntimeEventType.RUNTIME_STOP_REQUESTED:
            stopping = current.transition(
                PaperRuntimeStatus.STOPPING,
                semantic_time=event.semantic_timestamp,
            )
            await self._repository.update_session(stopping)
            await self._repository.update_session(
                stopping.transition(
                    PaperRuntimeStatus.STOPPED,
                    semantic_time=event.semantic_timestamp,
                )
            )
            return PaperRuntimeEventResult.create(
                outcome="RUNTIME_STOPPED_CHECKPOINTED"
            )
        return await self._dispatcher.process(event)

    async def _mark_recovery_required(
        self, session: PaperRuntimeSession, event: PaperRuntimeEvent
    ) -> PaperRuntimeSession:
        current = await self._required_session(session.runtime_session_id)
        if current.status is PaperRuntimeStatus.RECOVERY_REQUIRED:
            return current
        updated = current.transition(
            PaperRuntimeStatus.RECOVERY_REQUIRED,
            semantic_time=event.semantic_timestamp,
        )
        return await self._repository.update_session(updated)


class PaperMarketContextIngestionService:
    """Validates explicit context authority before scheduling existing matching."""

    def __init__(self, coordinator: PaperRuntimeCoordinator) -> None:
        self._coordinator = coordinator

    async def ingest(
        self,
        *,
        runtime_session: PaperRuntimeSession,
        market_session_id: UUID,
        context: PaperMarketContextV2,
        clock: DeterministicRuntimeClock,
    ) -> tuple[PaperRuntimeEvent, PaperRuntimeEvent]:
        if (
            market_session_id not in runtime_session.market_session_ids
            or context.authority_hash != runtime_session.market_data_authority_hash
            or context.market_timestamp > clock.current_time
            or context.received_timestamp > clock.current_time
        ):
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_AUTHORITY_MISMATCH
            )
        context_event = await self._coordinator.enqueue(
            runtime_session.runtime_session_id,
            event_type=PaperRuntimeEventType.MARKET_CONTEXT_RECEIVED,
            clock=clock,
            correlation_identity=f"market-context:{context.context_id}",
            payload={
                "market_session_id": str(market_session_id),
                "context_id": str(context.context_id),
                "context_hash": context.context_hash,
                "context_sequence": context.sequence,
                "context": context.model_dump(mode="json"),
            },
        )
        evaluation_event = await self._coordinator.enqueue(
            runtime_session.runtime_session_id,
            event_type=PaperRuntimeEventType.MATCHING_EVALUATION_REQUESTED,
            clock=clock,
            correlation_identity=f"matching-evaluation:{context.context_id}",
            payload={
                "market_session_id": str(market_session_id),
                "context_id": str(context.context_id),
                "context_hash": context.context_hash,
                "model_set_hash": runtime_session.execution_model_set_hash,
            },
        )
        return context_event, evaluation_event
