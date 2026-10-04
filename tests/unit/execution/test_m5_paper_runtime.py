"""M5-05 deterministic Paper runtime, recovery, runner, and artifact tests."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, ParamSpec
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.execution.paper_runtime import (
    DeterministicRuntimeClock,
    PaperRuntimeAudit,
    PaperRuntimeCrashDisposition,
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
    PaperRuntimeReadinessState,
    PaperRuntimeReplayResult,
    PaperRuntimeSession,
    PaperRuntimeStatus,
    PaperSessionRunAction,
    PaperSessionRunSpec,
)
from quantos.execution.paper_runtime_artifacts import (
    SCENARIO_NAMES,
    M5PaperRuntimeArtifactError,
    M5PaperRuntimeArtifactStore,
    create_m5_paper_runtime_artifacts,
)
from quantos.execution.paper_runtime_dispatch import (
    PaperRuntimeRecoveryCoordinator,
    PaperRuntimeServiceDispatcher,
)
from quantos.execution.paper_runtime_failure_injection import (
    InjectedPaperRuntimeFault,
    PaperRuntimeFailureInjector,
    PaperRuntimeFault,
    required_paper_runtime_faults,
)
from quantos.execution.paper_runtime_service import (
    PaperMarketContextIngestionService,
    PaperRuntimeCoordinator,
)
from quantos.execution.paper_session_runner import (
    InMemoryPaperRuntimeRepository,
    PaperSessionRunner,
)
from quantos.portfolio.models import portfolio_semantic_hash
from tests.unit.execution.test_m5_paper_execution_models import _stack

P = ParamSpec("P")


def _sync_test(
    function: Callable[P, Coroutine[Any, Any, None]],
) -> Callable[P, None]:
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> None:
        asyncio.run(function(*args, **kwargs))

    return wrapper


NOW = datetime(2031, 1, 2, 14, 30, tzinfo=UTC)
VENUE_SESSION_ID = UUID("11111111-1111-5111-8111-111111111111")
MARKET_SESSION_ID = UUID("22222222-2222-5222-8222-222222222222")


class _Services:
    def __init__(self) -> None:
        self.processed: list[PaperRuntimeEvent] = []
        self.inspection = PaperRuntimeCrashDisposition.SAFE_RETRY

    async def _result(self, event: PaperRuntimeEvent) -> PaperRuntimeEventResult:
        self.processed.append(event)
        return PaperRuntimeEventResult.create(
            outcome=f"FORMAL_SERVICE:{event.event_type.value}",
            downstream_fact_hashes=(portfolio_semantic_hash(event.payload),),
            economic_side_effect_acknowledged=event.event_type
            in {
                PaperRuntimeEventType.ORDER_AVAILABLE_FOR_SUBMISSION,
                PaperRuntimeEventType.VENUE_FILL_AVAILABLE,
                PaperRuntimeEventType.CANCEL_REQUESTED,
            },
        )

    transition_market_session = _result
    record_market_context = _result
    submit_authorized_execution = _result
    evaluate_matching = _result
    ingest_venue_fill = _result
    cancel_order = _result
    reconcile = _result
    recover = _result

    async def inspect_processing_event(
        self, event: PaperRuntimeEvent, record: PaperRuntimeEventRecord
    ) -> PaperRuntimeCrashDisposition:
        assert event.runtime_event_id == record.runtime_event_id
        return self.inspection

    async def summarize(
        self,
    ) -> tuple[
        tuple[str, ...], tuple[str, ...], tuple[str, ...], str, dict[str, str], str
    ]:
        submissions = tuple(
            portfolio_semantic_hash(event.payload)
            for event in self.processed
            if event.event_type is PaperRuntimeEventType.ORDER_AVAILABLE_FOR_SUBMISSION
        )
        fills = tuple(
            portfolio_semantic_hash(event.payload)
            for event in self.processed
            if event.event_type is PaperRuntimeEventType.VENUE_FILL_AVAILABLE
        )
        trades = tuple(portfolio_semantic_hash({"fill": value}) for value in fills)
        accounting = portfolio_semantic_hash(
            {"trades": trades, "services": "PortfolioAccountingEngine"}
        )
        return (
            submissions,
            fills,
            trades,
            accounting,
            {f"order-{index}": "filled" for index, _ in enumerate(submissions, 1)},
            "CONSISTENT",
        )


def _policies() -> tuple[PaperRuntimeEventPriorityPolicy, PaperRuntimePolicy]:
    priority = PaperRuntimeEventPriorityPolicy.create_testing()
    return priority, PaperRuntimePolicy.create_testing(priority_policy=priority)


def _clock(seconds: int = 0, tick: int = 0) -> DeterministicRuntimeClock:
    return DeterministicRuntimeClock(
        current_time=NOW + timedelta(seconds=seconds), tick=tick
    )


def _session() -> PaperRuntimeSession:
    priority, policy = _policies()
    del priority
    return PaperRuntimeSession.create(
        venue_session_id=VENUE_SESSION_ID,
        market_session_ids=(MARKET_SESSION_ID,),
        paper_account_hash="1" * 64,
        execution_policy_hash="2" * 64,
        execution_model_set_hash="3" * 64,
        market_data_authority_hash="4" * 64,
        clock=_clock(),
        policy=policy,
    )


async def _coordinator(
    *, market_authority_hash: str = "4" * 64
) -> tuple[
    PaperRuntimeCoordinator,
    InMemoryPaperRuntimeRepository,
    _Services,
    PaperRuntimeSession,
]:
    priority, policy = _policies()
    repository = InMemoryPaperRuntimeRepository()
    services = _Services()
    coordinator = PaperRuntimeCoordinator(
        repository=repository,
        dispatcher=PaperRuntimeServiceDispatcher(services),
        policy=policy,
        priority_policy=priority,
    )
    session = await coordinator.create(
        venue_session_id=VENUE_SESSION_ID,
        market_session_ids=(MARKET_SESSION_ID,),
        paper_account_hash="1" * 64,
        execution_policy_hash="2" * 64,
        execution_model_set_hash="3" * 64,
        market_data_authority_hash=market_authority_hash,
        clock=_clock(),
    )
    await coordinator.start(session.runtime_session_id, clock=_clock())
    return coordinator, repository, services, session


def test_runtime_clock_session_identity_and_status_are_deterministic() -> None:
    first = _session()
    assert _session() == first
    assert first.runtime_session_id not in {
        first.venue_session_id,
        *first.market_session_ids,
    }
    assert first.environment.value == "simulation"
    assert first.authority == "ORCHESTRATION_ONLY_NO_ECONOMIC_AUTHORITY"
    running = first.transition(PaperRuntimeStatus.RUNNING, semantic_time=NOW)
    paused = running.transition(
        PaperRuntimeStatus.PAUSED, semantic_time=NOW + timedelta(seconds=1)
    )
    assert paused.runtime_session_id == first.runtime_session_id
    assert paused.status_sequence == 3
    assert _clock().advance(timedelta(seconds=2)).current_time == NOW + timedelta(
        seconds=2
    )
    with pytest.raises(PaperRuntimeError):
        running.transition(
            PaperRuntimeStatus.CREATED, semantic_time=NOW + timedelta(seconds=1)
        )


@_sync_test
async def test_event_ordering_is_explicit_deterministic_and_safety_first() -> None:
    coordinator, repository, services, session = await _coordinator()
    same = _clock(1, 1)
    ordinary = await coordinator.enqueue(
        session.runtime_session_id,
        event_type=PaperRuntimeEventType.MATCHING_EVALUATION_REQUESTED,
        clock=same,
        correlation_identity="match-1",
        payload={"context_hash": "5" * 64},
    )
    halt = await coordinator.enqueue(
        session.runtime_session_id,
        event_type=PaperRuntimeEventType.MARKET_SESSION_TRANSITION,
        clock=same,
        correlation_identity="halt-1",
        payload={"target": "halted"},
    )
    assert halt.ordering_key < ordinary.ordering_key
    await coordinator.run_until_idle(session.runtime_session_id)
    assert [event.event_type for event in services.processed] == [
        PaperRuntimeEventType.MARKET_SESSION_TRANSITION,
        PaperRuntimeEventType.MATCHING_EVALUATION_REQUESTED,
    ]
    replay = PaperRuntimeReplayResult.replay(
        await repository.snapshot(session.runtime_session_id)
    )
    assert len(replay.event_hashes) == 3


@_sync_test
async def test_event_exact_duplicate_is_idempotent_and_conflict_fails_safe() -> None:
    coordinator, repository, _, session = await _coordinator()
    event = await coordinator.enqueue(
        session.runtime_session_id,
        event_type=PaperRuntimeEventType.CANCEL_REQUESTED,
        clock=_clock(1, 1),
        correlation_identity="cancel-order-1",
        payload={"order_id": "order-1"},
    )
    duplicate = await coordinator.enqueue(
        session.runtime_session_id,
        event_type=PaperRuntimeEventType.CANCEL_REQUESTED,
        clock=_clock(2, 2),
        correlation_identity="cancel-order-1",
        payload={"order_id": "order-1"},
    )
    assert duplicate == event
    with pytest.raises(PaperRuntimeError) as caught:
        await coordinator.enqueue(
            session.runtime_session_id,
            event_type=PaperRuntimeEventType.CANCEL_REQUESTED,
            clock=_clock(2, 2),
            correlation_identity="cancel-order-1",
            payload={"order_id": "changed"},
        )
    assert caught.value.code is (
        PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_IDENTITY_CONFLICT
    )
    assert len((await repository.snapshot(session.runtime_session_id)).events) == 2


@_sync_test
async def test_pause_resume_and_stop_do_not_cancel_or_close() -> None:
    coordinator, repository, services, session = await _coordinator()
    paused = await coordinator.pause(session.runtime_session_id, clock=_clock(1, 1))
    assert paused.status is PaperRuntimeStatus.PAUSED
    readiness = await coordinator.readiness(
        session.runtime_session_id,
        database_available=True,
        execution_ready=True,
        venue_ready=True,
        market_session_integrity=True,
        authority_valid=True,
    )
    assert readiness.state is PaperRuntimeReadinessState.PAUSED
    resumed = await coordinator.resume(
        session.runtime_session_id, clock=_clock(2, 2), readiness=readiness
    )
    assert resumed.status is PaperRuntimeStatus.RUNNING
    stopped = await coordinator.stop(session.runtime_session_id, clock=_clock(3, 3))
    assert stopped.status is PaperRuntimeStatus.STOPPED
    assert not any(
        event.event_type is PaperRuntimeEventType.CANCEL_REQUESTED
        for event in services.processed
    )
    assert all(
        event.payload.get("target") != "closed"
        for event in (await repository.snapshot(session.runtime_session_id)).events
    )


@_sync_test
async def test_processing_crash_inspects_durable_facts_before_retry() -> None:
    coordinator, repository, services, session = await _coordinator()
    event = await coordinator.enqueue(
        session.runtime_session_id,
        event_type=PaperRuntimeEventType.ORDER_AVAILABLE_FOR_SUBMISSION,
        clock=_clock(1, 1),
        correlation_identity="submission-1",
        payload={"execution_request_hash": "6" * 64},
    )
    snapshot = await repository.snapshot(session.runtime_session_id)
    record = next(
        item
        for item in snapshot.records
        if item.runtime_event_id == event.runtime_event_id
    )
    await repository.update_record(record.begin(event.semantic_timestamp))
    services.inspection = PaperRuntimeCrashDisposition.SAFE_RETRY
    await coordinator.recover_processing(session.runtime_session_id)
    recovered = await repository.snapshot(session.runtime_session_id)
    recovered_record = next(
        item
        for item in recovered.records
        if item.runtime_event_id == event.runtime_event_id
    )
    assert recovered_record.status is PaperRuntimeEventProcessingStatus.PENDING
    await coordinator.run_until_idle(session.runtime_session_id)
    completed = await repository.snapshot(session.runtime_session_id)
    assert (
        next(
            item
            for item in completed.records
            if item.runtime_event_id == event.runtime_event_id
        ).status
        is PaperRuntimeEventProcessingStatus.COMPLETED
    )


@_sync_test
async def test_processing_crash_can_require_reconciliation_and_block_matching() -> None:
    coordinator, repository, services, session = await _coordinator()
    event = await coordinator.enqueue(
        session.runtime_session_id,
        event_type=PaperRuntimeEventType.VENUE_FILL_AVAILABLE,
        clock=_clock(1, 1),
        correlation_identity="fill-ack-loss",
        payload={"broker_fill_id": "fill-1"},
    )
    snapshot = await repository.snapshot(session.runtime_session_id)
    record = next(
        item
        for item in snapshot.records
        if item.runtime_event_id == event.runtime_event_id
    )
    await repository.update_record(record.begin(event.semantic_timestamp))
    services.inspection = PaperRuntimeCrashDisposition.RECONCILIATION_REQUIRED
    recovered = await coordinator.recover_processing(session.runtime_session_id)
    assert recovered.status is PaperRuntimeStatus.RECOVERY_REQUIRED
    assert (
        await coordinator.readiness(
            session.runtime_session_id,
            database_available=True,
            execution_ready=True,
            venue_ready=True,
            market_session_integrity=True,
            authority_valid=True,
        )
    ).state is PaperRuntimeReadinessState.RECONCILIATION_REQUIRED


@_sync_test
async def test_market_context_ingestion_validates_authority_and_no_lookahead() -> None:
    stack = _stack()
    coordinator, repository, _, session = await _coordinator(
        market_authority_hash=stack.authority.authority_hash
    )
    runtime = (await repository.snapshot(session.runtime_session_id)).session
    ingestion = PaperMarketContextIngestionService(coordinator)
    context = stack.contexts[0]
    clock = DeterministicRuntimeClock(current_time=context.received_timestamp, tick=2)
    context_event, evaluation_event = await ingestion.ingest(
        runtime_session=runtime,
        market_session_id=MARKET_SESSION_ID,
        context=context,
        clock=clock,
    )
    assert context_event.event_type is PaperRuntimeEventType.MARKET_CONTEXT_RECEIVED
    assert evaluation_event.event_type is (
        PaperRuntimeEventType.MATCHING_EVALUATION_REQUESTED
    )
    with pytest.raises(PaperRuntimeError):
        await ingestion.ingest(
            runtime_session=runtime,
            market_session_id=MARKET_SESSION_ID,
            context=context,
            clock=DeterministicRuntimeClock(
                current_time=context.market_timestamp - timedelta(microseconds=1)
            ),
        )


def _run_spec(*, changed: bool = False) -> PaperSessionRunSpec:
    priority, policy = _policies()
    action_time = NOW + timedelta(seconds=1)
    actions = (
        PaperSessionRunAction(
            event_type=PaperRuntimeEventType.MARKET_SESSION_TRANSITION,
            semantic_timestamp=action_time,
            correlation_identity="open-session",
            payload={"target": "open"},
        ),
        PaperSessionRunAction(
            event_type=PaperRuntimeEventType.ORDER_AVAILABLE_FOR_SUBMISSION,
            semantic_timestamp=action_time,
            correlation_identity="order-1",
            payload={"quantity": "5" if changed else "10"},
        ),
        PaperSessionRunAction(
            event_type=PaperRuntimeEventType.ORDER_AVAILABLE_FOR_SUBMISSION,
            semantic_timestamp=action_time,
            correlation_identity="order-2",
            payload={"quantity": "4"},
        ),
        PaperSessionRunAction(
            event_type=PaperRuntimeEventType.MARKET_CONTEXT_RECEIVED,
            semantic_timestamp=action_time,
            correlation_identity="context-1",
            payload={"context_hash": "7" * 64},
        ),
        PaperSessionRunAction(
            event_type=PaperRuntimeEventType.MATCHING_EVALUATION_REQUESTED,
            semantic_timestamp=action_time,
            correlation_identity="matching-1",
            payload={"partial_fill": True},
        ),
        PaperSessionRunAction(
            event_type=PaperRuntimeEventType.VENUE_FILL_AVAILABLE,
            semantic_timestamp=action_time,
            correlation_identity="fill-1",
            payload={"quantity": "5"},
        ),
        PaperSessionRunAction(
            event_type=PaperRuntimeEventType.CANCEL_REQUESTED,
            semantic_timestamp=action_time,
            correlation_identity="cancel-2",
            payload={"order": "order-2"},
        ),
        PaperSessionRunAction(
            event_type=PaperRuntimeEventType.MARKET_SESSION_TRANSITION,
            semantic_timestamp=action_time + timedelta(seconds=1),
            correlation_identity="close-session",
            payload={"target": "closed"},
        ),
    )
    return PaperSessionRunSpec.create(
        runtime_policy=policy,
        priority_policy=priority,
        venue_session_id=VENUE_SESSION_ID,
        market_session_ids=(MARKET_SESSION_ID,),
        paper_account_hash="1" * 64,
        execution_policy_hash="2" * 64,
        execution_model_set_hash="3" * 64,
        market_data_authority_hash="4" * 64,
        initial_clock=_clock(),
        actions=actions,
    )


@_sync_test
async def test_full_session_runner_determinism_and_changed_spec() -> None:
    first_services = _Services()
    first = await PaperSessionRunner(
        repository=InMemoryPaperRuntimeRepository(),
        dispatcher=PaperRuntimeServiceDispatcher(first_services),
    ).run(_run_spec())
    second_services = _Services()
    second = await PaperSessionRunner(
        repository=InMemoryPaperRuntimeRepository(),
        dispatcher=PaperRuntimeServiceDispatcher(second_services),
    ).run(_run_spec())
    assert first == second
    assert len(first.venue_order_hashes) == 2
    assert len(first.fill_hashes) == len(first.trade_hashes) == 1
    assert first.paper_enabled is first.live_enabled is False
    changed = await PaperSessionRunner(
        repository=InMemoryPaperRuntimeRepository(),
        dispatcher=PaperRuntimeServiceDispatcher(_Services()),
    ).run(_run_spec(changed=True))
    assert changed.run_spec_hash != first.run_spec_hash
    assert changed.result_hash != first.result_hash


def test_integrity_replay_audit_and_tamper_fail_closed() -> None:
    priority, policy = _policies()
    session = _session().transition(PaperRuntimeStatus.RUNNING, semantic_time=NOW)
    event = PaperRuntimeEvent.create(
        runtime_session_id=session.runtime_session_id,
        event_type=PaperRuntimeEventType.RUNTIME_STARTED,
        semantic_timestamp=NOW,
        sequence=1,
        correlation_identity="start",
        payload={"policy": policy.runtime_policy_hash},
        priority_policy=priority,
    )
    record = (
        PaperRuntimeEventRecord.pending(event)
        .begin(NOW)
        .finish(
            status=PaperRuntimeEventProcessingStatus.COMPLETED,
            at=NOW,
            result=PaperRuntimeEventResult.create(outcome="started"),
        )
    )
    from quantos.execution.paper_runtime import PaperRuntimeSnapshot

    snapshot = PaperRuntimeSnapshot(session=session, events=(event,), records=(record,))
    PaperRuntimeIntegrityChecker().validate(snapshot)
    assert PaperRuntimeReplayResult.replay(snapshot) == PaperRuntimeReplayResult.replay(
        snapshot
    )
    assert PaperRuntimeAudit.create(snapshot).completed_count == 1
    bad_record = record.model_copy(update={"event_hash": "f" * 64})
    with pytest.raises(PaperRuntimeError) as caught:
        PaperRuntimeIntegrityChecker().validate(
            snapshot.model_copy(update={"records": (bad_record,)})
        )
    assert caught.value.code is PaperRuntimeErrorCode.PAPER_RUNTIME_REPLAY_DIVERGENCE
    with pytest.raises(ValidationError):
        PaperRuntimeEvent.model_validate(
            {**event.model_dump(mode="json"), "payload": {"changed": True}}
        )


def test_recovery_combination_is_fail_safe() -> None:
    assert (
        PaperRuntimeRecoveryCoordinator.combine(
            execution_safe=True,
            venue_safe=True,
            reconciliation_required=False,
            manual_review_required=False,
        )
        is PaperRuntimeCrashDisposition.SAFE_RETRY
    )
    assert (
        PaperRuntimeRecoveryCoordinator.combine(
            execution_safe=True,
            venue_safe=True,
            reconciliation_required=True,
            manual_review_required=False,
        )
        is PaperRuntimeCrashDisposition.RECONCILIATION_REQUIRED
    )


def test_artifacts_have_50_scenarios_reload_and_tamper_fail_closed(
    tmp_path: Path,
) -> None:
    values = create_m5_paper_runtime_artifacts()
    assert len(SCENARIO_NAMES) == 50
    assert values[2].state == "M5_PAPER_RUNTIME_READY"
    assert values[2].handoff == "READY_FOR_M5_PAPER_OPERATIONAL_READINESS"
    assert values[2].zero_side_effects.model_dump() == {
        "paper_activations": 0,
        "live_activations": 0,
        "real_broker_calls": 0,
        "provider_calls": 0,
        "research_access": 0,
        "future_2027_access": 0,
    }
    store = M5PaperRuntimeArtifactStore(tmp_path)
    store.write_all(values)
    assert store.load_all() == values
    path = store.paths()[2]
    path.write_text(path.read_text().replace('"PASS"', '"FAIL"', 1))
    with pytest.raises(M5PaperRuntimeArtifactError):
        store.load_all()


@pytest.mark.parametrize("fault", required_paper_runtime_faults())
def test_all_required_failure_points_are_deterministic(
    fault: PaperRuntimeFault,
) -> None:
    enabled = PaperRuntimeFailureInjector(enabled=frozenset({fault}))
    with pytest.raises(InjectedPaperRuntimeFault):
        enabled.inject(fault)
    PaperRuntimeFailureInjector().inject(fault)


def test_required_failure_registry_has_20_points() -> None:
    assert len(required_paper_runtime_faults()) == 20
