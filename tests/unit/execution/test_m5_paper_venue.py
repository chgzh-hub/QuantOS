"""M5-03 durable paper-venue domain, recovery, and artifact tests."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from quantos.core.enums import OrderStatus
from quantos.execution.paper_venue import (
    DurablePaperVenueOrderStatus,
    PaperVenueError,
    PaperVenueErrorCode,
    PaperVenueEvent,
    PaperVenueEventType,
    PaperVenueFill,
    PaperVenueIntegrityChecker,
    PaperVenueLocalFacts,
    PaperVenueOrder,
    PaperVenueReadinessEvaluation,
    PaperVenueReadinessState,
    PaperVenueReconciliation,
    PaperVenueReconciliationOutcome,
    PaperVenueRecoveryPlan,
    PaperVenueReplayResult,
    PaperVenueSession,
    PaperVenueSessionAudit,
    PaperVenueSessionStatus,
    PaperVenueSnapshot,
)
from quantos.execution.paper_venue_artifacts import (
    SCENARIO_NAMES,
    M5PaperVenueArtifactError,
    M5PaperVenueArtifactStore,
    create_m5_paper_venue_artifacts,
)
from quantos.execution.paper_venue_failure_injection import (
    InjectedPaperVenueFault,
    PaperVenueFailureInjector,
    PaperVenueFault,
    required_paper_venue_faults,
)
from tests.unit.execution.test_m5_paper_execution_models import NOW, _evaluate, _stack


def _session() -> PaperVenueSession:
    stack = _stack()
    return PaperVenueSession.open(
        venue_identity_hash="1" * 64,
        paper_account_hash="2" * 64,
        execution_policy_hash=stack.policy.policy_hash,
        execution_model_set_hash=stack.model_set.model_set_hash,
        market_data_authority_hash=stack.authority.authority_hash,
        randomness_policy_hash=stack.randomness.randomness_hash,
        scenario_authority="m5-03-unit-scenario",
        opened_at=NOW,
    )


def _snapshot(*, filled: bool = True) -> PaperVenueSnapshot:
    stack = _stack()
    session = _session()
    order = PaperVenueOrder.accepted(
        session=session,
        request=stack.request,
        venue_order_id="paper-order-m5-02",
        accepted_at=NOW,
    )
    events = [
        PaperVenueEvent.create(
            session_id=session.session_id,
            venue_order_id=None,
            sequence=1,
            event_type=PaperVenueEventType.SESSION_OPENED,
            before_status=None,
            after_status=session.status.value,
            payload={"session_hash": session.session_hash},
            effective_timestamp=NOW,
        ),
        PaperVenueEvent.create(
            session_id=session.session_id,
            venue_order_id=order.venue_order_id,
            sequence=2,
            event_type=PaperVenueEventType.ORDER_ACCEPTED,
            before_status=None,
            after_status=order.status.value,
            payload={"order_hash": order.order_hash},
            effective_timestamp=NOW,
        ),
    ]
    if not filled:
        return PaperVenueSnapshot(
            session=session, orders=(order,), fills=(), events=tuple(events)
        )
    outcome = _evaluate(stack)
    assert outcome.fill is not None
    fill = PaperVenueFill.create(
        session=session,
        order=order,
        fill=outcome.fill,
        provenance=outcome.provenance,
    )
    order = order.apply_fill(fill.fill_quantity)
    events.append(
        PaperVenueEvent.create(
            session_id=session.session_id,
            venue_order_id=order.venue_order_id,
            sequence=3,
            event_type=PaperVenueEventType.FILL_CREATED,
            before_status=DurablePaperVenueOrderStatus.OPEN.value,
            after_status=order.status.value,
            payload={
                "fill_hash": fill.fill_hash,
                "fill_quantity": str(fill.fill_quantity),
            },
            effective_timestamp=fill.execution_timestamp,
        )
    )
    return PaperVenueSnapshot(
        session=session, orders=(order,), fills=(fill,), events=tuple(events)
    )


def _local(
    snapshot: PaperVenueSnapshot, *, include_fill: bool = True
) -> PaperVenueLocalFacts:
    order = snapshot.orders[0]
    fill_ids = (
        tuple(fill.broker_fill_id for fill in snapshot.fills) if include_fill else ()
    )
    return PaperVenueLocalFacts(
        session_id=snapshot.session.session_id,
        submitted_client_order_ids=(order.client_order_id,),
        local_order_statuses={
            str(order.local_order_id): OrderStatus.FILLED
            if snapshot.fills
            else OrderStatus.SUBMITTED
        },
        broker_fill_ids=fill_ids,
        trade_broker_fill_ids=fill_ids,
    )


def test_session_identity_is_deterministic_and_authority_change_creates_new() -> None:
    first = _session()
    assert _session() == first
    changed = PaperVenueSession.open(
        **{
            **first.model_dump(
                exclude={
                    "session_id",
                    "session_hash",
                    "status",
                    "closed_at",
                    "environment",
                    "authority",
                }
            ),
            "execution_model_set_hash": "f" * 64,
        }
    )
    assert changed.session_id != first.session_id
    closed = first.close(closed_at=NOW + timedelta(hours=1))
    assert closed.session_id == first.session_id
    assert closed.status is PaperVenueSessionStatus.CLOSED


def test_order_fill_identity_quantity_and_cancel_invariants() -> None:
    stack = _stack()
    session = _session()
    order = PaperVenueOrder.accepted(
        session=session,
        request=stack.request,
        venue_order_id="paper-order-m5-02",
        accepted_at=NOW,
    )
    partial = order.apply_fill(Decimal("3"))
    assert partial.status is DurablePaperVenueOrderStatus.PARTIALLY_FILLED
    assert partial.venue_order_id == order.venue_order_id
    with pytest.raises(PaperVenueError) as caught:
        partial.apply_fill(Decimal("8"))
    assert caught.value.code is PaperVenueErrorCode.PAPER_VENUE_FILL_QUANTITY_INVALID
    cancelled = partial.cancel(cancelled_at=NOW + timedelta(seconds=1))
    assert cancelled.filled_quantity == Decimal("3")
    assert cancelled.status is DurablePaperVenueOrderStatus.CANCELLED


def test_replay_integrity_and_session_audit_are_deterministic() -> None:
    snapshot = _snapshot()
    first = PaperVenueIntegrityChecker().validate(snapshot)
    second = PaperVenueReplayResult.replay(snapshot)
    assert first == second
    assert first.order_statuses[snapshot.orders[0].venue_order_id] is (
        DurablePaperVenueOrderStatus.FILLED
    )
    assert first.filled_quantities[snapshot.orders[0].venue_order_id] == Decimal("10")
    assert PaperVenueSessionAudit.create(snapshot) == PaperVenueSessionAudit.create(
        snapshot
    )


def test_sequence_and_snapshot_tamper_fail_closed() -> None:
    snapshot = _snapshot()
    bad_event = snapshot.events[-1].model_copy(update={"sequence": 4})
    with pytest.raises(PaperVenueError) as caught:
        PaperVenueReplayResult.replay(
            snapshot.model_copy(update={"events": (*snapshot.events[:-1], bad_event)})
        )
    assert caught.value.code is PaperVenueErrorCode.PAPER_VENUE_EVENT_SEQUENCE_INVALID
    bad_order = snapshot.orders[0].model_copy(update={"filled_quantity": Decimal("9")})
    with pytest.raises(PaperVenueError) as caught:
        PaperVenueIntegrityChecker().validate(
            snapshot.model_copy(update={"orders": (bad_order,)})
        )
    assert caught.value.code is PaperVenueErrorCode.PAPER_VENUE_REPLAY_DIVERGENCE


def test_local_missing_fill_is_reemittable_but_missing_venue_fill_is_manual() -> None:
    snapshot = _snapshot()
    missing_local = PaperVenueReconciliation.compare(
        snapshot, _local(snapshot, include_fill=False)
    )
    assert missing_local.outcome is PaperVenueReconciliationOutcome.MISSING_LOCAL_FILL
    assert missing_local.reemittable_broker_fill_ids == (
        snapshot.fills[0].broker_fill_id,
    )
    plan = PaperVenueRecoveryPlan.create(
        snapshot, _local(snapshot, include_fill=False), missing_local
    )
    assert "REEMIT_EXISTING_STRONG_FILL" in plan.safe_auto_actions
    local_only = _local(snapshot).model_copy(
        update={"broker_fill_ids": ("unknown-fill",), "trade_broker_fill_ids": ()}
    )
    missing_venue = PaperVenueReconciliation.compare(snapshot, local_only)
    assert missing_venue.outcome is PaperVenueReconciliationOutcome.MISSING_VENUE_FILL
    assert missing_venue.manual_review_required
    assert (
        "FABRICATE_FILL"
        in PaperVenueRecoveryPlan.create(
            snapshot, local_only, missing_venue
        ).forbidden_actions
    )


def test_readiness_never_enables_paper() -> None:
    snapshot = _snapshot()
    reconciliation = PaperVenueReconciliation.compare(snapshot, _local(snapshot))
    readiness = PaperVenueReadinessEvaluation.create(
        session=snapshot.session,
        database_available=True,
        repository_healthy=True,
        replay_consistent=True,
        reconciliation=reconciliation,
    )
    assert readiness.state is PaperVenueReadinessState.READY_FOR_ENGINEERING_SIMULATION
    assert readiness.paper_governance_enabled is False


def test_artifacts_have_38_scenarios_reload_and_tamper_fail_closed(
    tmp_path: Path,
) -> None:
    values = create_m5_paper_venue_artifacts()
    assert len(SCENARIO_NAMES) == 38
    assert values[2].state == "M5_PAPER_VENUE_DURABILITY_READY"
    assert values[2].handoff == "READY_FOR_M5_PAPER_ORDERBOOK_AND_SESSION_CONTROL"
    store = M5PaperVenueArtifactStore(tmp_path)
    store.write_all(values)
    assert store.load_all() == values
    path = store.paths()[2]
    path.write_text(path.read_text().replace('"PASS"', '"FAIL"', 1))
    with pytest.raises(M5PaperVenueArtifactError):
        store.load_all()


def test_fill_and_event_hash_tamper_are_rejected() -> None:
    snapshot = _snapshot()
    fill_payload = snapshot.fills[0].model_dump(mode="json")
    fill_payload["commission"] = "999"
    with pytest.raises(ValidationError):
        PaperVenueFill.model_validate(fill_payload)
    event_payload = snapshot.events[0].model_dump(mode="json")
    event_payload["payload"] = {"changed": True}
    with pytest.raises(ValidationError):
        PaperVenueEvent.model_validate(event_payload)


@pytest.mark.parametrize("fault", required_paper_venue_faults())
def test_all_required_failure_injection_points_are_deterministic(
    fault: PaperVenueFault,
) -> None:
    enabled = PaperVenueFailureInjector(enabled=frozenset({fault}))
    with pytest.raises(InjectedPaperVenueFault):
        enabled.inject(fault)
    PaperVenueFailureInjector().inject(fault)


def test_required_failure_injection_registry_has_20_points() -> None:
    assert len(required_paper_venue_faults()) == 20
