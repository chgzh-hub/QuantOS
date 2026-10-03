"""M5-04 Paper market-session, orderbook, matching, and artifact tests."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest
from pydantic import ValidationError

from quantos.core.enums import OrderType, Side
from quantos.execution.paper import PaperMarketState
from quantos.execution.paper_market_session import (
    PaperMarketSession,
    PaperMarketSessionError,
    PaperMarketSessionErrorCode,
    PaperMarketSessionEvent,
    PaperMarketSessionEventType,
    PaperMarketSessionIntegrityChecker,
    PaperMarketSessionReplay,
    PaperMarketSessionStatus,
    PaperMatchingEvaluation,
    PaperMatchingPriorityPolicy,
    PaperOrderBook,
    PaperOrderBookIntegrityChecker,
    PaperOrderTimeInForce,
    PaperVenueLifecyclePolicy,
    PaperVenueOrderBinding,
    validate_matching_context,
)
from quantos.execution.paper_market_session_artifacts import (
    SCENARIO_NAMES,
    M5PaperMarketSessionArtifactError,
    M5PaperMarketSessionArtifactStore,
    create_m5_paper_market_session_artifacts,
)
from quantos.execution.paper_market_session_failure_injection import (
    InjectedPaperMarketSessionFault,
    PaperMarketSessionFailureInjector,
    PaperMarketSessionFault,
    required_paper_market_session_faults,
)
from quantos.execution.paper_venue import (
    DurablePaperVenueOrderStatus,
    PaperVenueOrder,
    PaperVenueSnapshot,
)
from quantos.portfolio.models import portfolio_semantic_hash
from tests.unit.execution.test_m5_paper_execution_models import NOW, _stack
from tests.unit.execution.test_m5_paper_venue import _session as _venue_session


def _policy() -> PaperVenueLifecyclePolicy:
    return PaperVenueLifecyclePolicy.create_testing(
        version="1.0.0",
        priority_policy=PaperMatchingPriorityPolicy.create_testing(version="1.0.0"),
    )


def _pre_open() -> PaperMarketSession:
    stack = _stack()
    return PaperMarketSession.create_pre_open(
        venue_session_id=_venue_session().session_id,
        instrument_id="synthetic:AAA:XNAS",
        symbol="AAA",
        exchange="XNAS",
        session_date=NOW.date(),
        opened_at=NOW,
        scheduled_close_at=NOW + timedelta(hours=8),
        lifecycle_policy=_policy(),
        market_authority_hash=stack.authority.authority_hash,
    )


def _created_event(session: PaperMarketSession) -> PaperMarketSessionEvent:
    return PaperMarketSessionEvent.create(
        market_session_id=session.market_session_id,
        sequence=1,
        event_type=PaperMarketSessionEventType.SESSION_CREATED,
        previous_status=PaperMarketSessionStatus.PRE_OPEN,
        new_status=PaperMarketSessionStatus.PRE_OPEN,
        reason_code="UNIT_SESSION_CREATED",
        effective_at=NOW,
        payload={"session_hash": session.session_hash},
    )


def _open_setup() -> tuple[PaperMarketSession, tuple[PaperMarketSessionEvent, ...]]:
    pre_open = _pre_open()
    opened = pre_open.transition(
        PaperMarketSessionStatus.OPEN, effective_at=NOW + timedelta(seconds=1)
    )
    event = PaperMarketSessionEvent.create(
        market_session_id=opened.market_session_id,
        sequence=2,
        event_type=PaperMarketSessionEventType.SESSION_TRANSITIONED,
        previous_status=PaperMarketSessionStatus.PRE_OPEN,
        new_status=PaperMarketSessionStatus.OPEN,
        reason_code="UNIT_OPEN",
        effective_at=NOW + timedelta(seconds=1),
        payload={"status_sequence": opened.status_sequence},
    )
    return opened, (_created_event(pre_open), event)


def _order(
    name: str,
    *,
    side: Side,
    order_type: OrderType = OrderType.LIMIT,
    limit_price: Decimal | None = Decimal("100"),
    accepted_offset: int = 0,
) -> PaperVenueOrder:
    stack = _stack(side=side, order_type=order_type, limit_price=limit_price)
    request = stack.request.model_copy(
        update={
            "client_order_id": name,
            "order_id": uuid5(NAMESPACE_URL, f"order:{name}"),
            "request_hash": portfolio_semantic_hash({"request": name}),
        }
    )
    return PaperVenueOrder.accepted(
        session=_venue_session(),
        request=request,
        venue_order_id=f"venue-{name}",
        accepted_at=NOW + timedelta(seconds=accepted_offset),
    )


def _book(
    orders: tuple[PaperVenueOrder, ...],
) -> tuple[PaperMarketSession, tuple[PaperMarketSessionEvent, ...], PaperOrderBook]:
    market_session, base_events = _open_setup()
    events = list(base_events)
    for order in orders:
        sequence = len(events) + 1
        binding = PaperVenueOrderBinding.create(
            market_session=market_session,
            order=order,
            time_in_force=PaperOrderTimeInForce.DAY,
            priority_sequence=sequence,
        )
        events.append(
            PaperMarketSessionEvent.create(
                market_session_id=market_session.market_session_id,
                sequence=sequence,
                event_type=PaperMarketSessionEventType.ORDER_BOUND,
                previous_status=market_session.status,
                new_status=market_session.status,
                reason_code="UNIT_ORDER_BOUND",
                effective_at=order.accepted_at,
                payload=binding.event_payload(),
            )
        )
    venue_snapshot = PaperVenueSnapshot(
        session=_venue_session(), orders=orders, fills=(), events=()
    )
    value = PaperOrderBook.project(
        market_session=market_session,
        venue_snapshot=venue_snapshot,
        events=tuple(events),
    )
    return market_session, tuple(events), value


def test_market_session_identity_transition_matrix_and_terminal_close() -> None:
    first = _pre_open()
    assert _pre_open() == first
    opened = first.transition(
        PaperMarketSessionStatus.OPEN, effective_at=NOW + timedelta(seconds=1)
    )
    halted = opened.transition(
        PaperMarketSessionStatus.HALTED, effective_at=NOW + timedelta(seconds=2)
    )
    resumed = halted.transition(
        PaperMarketSessionStatus.OPEN, effective_at=NOW + timedelta(seconds=3)
    )
    closed = resumed.transition(
        PaperMarketSessionStatus.CLOSED, effective_at=NOW + timedelta(seconds=4)
    )
    assert closed.market_session_id == first.market_session_id
    assert closed.closed_at == NOW + timedelta(seconds=4)
    with pytest.raises(PaperMarketSessionError) as caught:
        closed.transition(
            PaperMarketSessionStatus.OPEN, effective_at=NOW + timedelta(seconds=5)
        )
    assert caught.value.code is (
        PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_TRANSITION_INVALID
    )


def test_lifecycle_policy_freezes_preopen_halt_tif_and_no_self_match() -> None:
    policy = _policy()
    assert policy.allows_submit(PaperMarketSessionStatus.PRE_OPEN, OrderType.LIMIT)
    assert not policy.allows_submit(PaperMarketSessionStatus.PRE_OPEN, OrderType.MARKET)
    assert policy.halted_cancel_allowed
    assert not policy.halted_submit_allowed
    assert policy.explicit_tif_required
    assert not policy.internal_cross_matching_supported


def test_buy_sell_price_time_priority_is_explicit_and_stable() -> None:
    orders = (
        _order("buy-low", side=Side.BUY, limit_price=Decimal("99")),
        _order(
            "buy-high-late",
            side=Side.BUY,
            limit_price=Decimal("101"),
            accepted_offset=2,
        ),
        _order(
            "buy-high-early",
            side=Side.BUY,
            limit_price=Decimal("101"),
            accepted_offset=1,
        ),
        _order("sell-high", side=Side.SELL, limit_price=Decimal("102")),
        _order("sell-low", side=Side.SELL, limit_price=Decimal("100")),
    )
    market_session, events, book = _book(orders)
    assert tuple(item.venue_order_id for item in book.buy_orders) == (
        "venue-buy-high-early",
        "venue-buy-high-late",
        "venue-buy-low",
    )
    assert tuple(item.venue_order_id for item in book.sell_orders) == (
        "venue-sell-low",
        "venue-sell-high",
    )
    assert (
        PaperOrderBook.project(
            market_session=market_session,
            venue_snapshot=PaperVenueSnapshot(
                session=_venue_session(), orders=orders, fills=(), events=()
            ),
            events=events,
        )
        == book
    )


def test_market_before_limit_and_internal_orders_never_self_match() -> None:
    market = _order(
        "market", side=Side.BUY, order_type=OrderType.MARKET, limit_price=None
    )
    buy = _order("buy", side=Side.BUY, limit_price=Decimal("100"))
    sell = _order("sell", side=Side.SELL, limit_price=Decimal("99"))
    _, _, book = _book((buy, sell, market))
    assert book.ordered_candidates[0].venue_order_id == "venue-market"
    assert {item.venue_order_id for item in book.ordered_candidates} == {
        "venue-market",
        "venue-buy",
        "venue-sell",
    }


def test_partial_remaining_quantity_and_terminal_exclusion() -> None:
    partial = _order("partial", side=Side.BUY).apply_fill(Decimal("3"))
    filled = _order("filled", side=Side.BUY).apply_fill(Decimal("10"))
    cancelled = _order("cancelled", side=Side.SELL).cancel(
        cancelled_at=NOW + timedelta(seconds=3)
    )
    expired = _order("expired", side=Side.SELL).expire(
        expired_at=NOW + timedelta(seconds=3)
    )
    _, _, book = _book((partial, filled, cancelled, expired))
    assert len(book.ordered_candidates) == 1
    assert book.ordered_candidates[0].remaining_quantity == Decimal("7")
    assert partial.status is DurablePaperVenueOrderStatus.PARTIALLY_FILLED
    assert expired.status is DurablePaperVenueOrderStatus.EXPIRED


def test_context_matching_requires_open_compatible_authority_and_no_lookahead() -> None:
    stack = _stack()
    opened, _, book = _book((_order("context", side=Side.BUY),))
    evaluation = PaperMatchingEvaluation.create(
        market_session=opened,
        context=stack.contexts[0],
        orderbook=book,
        model_set_hash=stack.model_set.model_set_hash,
        evaluation_sequence=1,
        evaluated_at=NOW + timedelta(seconds=2),
    )
    assert evaluation.ordered_candidate_ids == ("venue-context",)
    assert not evaluation.internal_cross_matching_supported
    halted = opened.transition(
        PaperMarketSessionStatus.HALTED, effective_at=NOW + timedelta(seconds=2)
    )
    with pytest.raises(PaperMarketSessionError) as caught:
        validate_matching_context(
            market_session=halted,
            context=stack.contexts[0],
            evaluated_at=NOW + timedelta(seconds=3),
        )
    assert (
        caught.value.code is PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_NOT_OPEN
    )
    with pytest.raises(PaperMarketSessionError) as caught:
        validate_matching_context(
            market_session=opened,
            context=stack.contexts[0],
            evaluated_at=NOW - timedelta(seconds=1),
        )
    assert (
        caught.value.code is PaperMarketSessionErrorCode.PAPER_MATCHING_CONTEXT_CONFLICT
    )


def test_context_state_conflict_fails_safe() -> None:
    closed_context = _stack(market_state=PaperMarketState.CLOSED).contexts[0]
    opened, _, _ = _book((_order("conflict", side=Side.BUY),))
    with pytest.raises(PaperMarketSessionError) as caught:
        validate_matching_context(
            market_session=opened,
            context=closed_context,
            evaluated_at=NOW + timedelta(seconds=2),
        )
    assert caught.value.code is (
        PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_CONTEXT_CONFLICT
    )


def test_session_replay_and_orderbook_integrity_are_deterministic() -> None:
    order = _order("replay", side=Side.BUY)
    market_session, events, book = _book((order,))
    replay = PaperMarketSessionIntegrityChecker().validate(
        market_session=market_session, events=events
    )
    assert replay == PaperMarketSessionReplay.replay(
        initial_status=PaperMarketSessionStatus.PRE_OPEN,
        market_session_id=market_session.market_session_id,
        events=events,
    )
    validated = PaperOrderBookIntegrityChecker().validate(
        market_session=market_session,
        venue_snapshot=PaperVenueSnapshot(
            session=_venue_session(), orders=(order,), fills=(), events=()
        ),
        events=events,
    )
    assert validated == book


def test_sequence_priority_and_event_payload_tamper_fail_closed() -> None:
    order = _order("tamper", side=Side.BUY)
    market_session, events, _ = _book((order,))
    bad_sequence = events[-1].model_copy(update={"sequence": 7})
    with pytest.raises(PaperMarketSessionError) as caught:
        PaperMarketSessionReplay.replay(
            initial_status=PaperMarketSessionStatus.PRE_OPEN,
            market_session_id=market_session.market_session_id,
            events=(*events[:-1], bad_sequence),
        )
    assert caught.value.code is (
        PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_EVENT_SEQUENCE_INVALID
    )
    payload = events[-1].model_dump(mode="json")
    payload["payload"] = {"changed": True}
    with pytest.raises(ValidationError):
        PaperMarketSessionEvent.model_validate(payload)


def test_closed_session_integrity_requires_explicit_boundary_action() -> None:
    order = _order("close-integrity", side=Side.BUY)
    opened, events, _ = _book((order,))
    closed = opened.transition(
        PaperMarketSessionStatus.CLOSED, effective_at=NOW + timedelta(hours=8)
    )
    close_event = PaperMarketSessionEvent.create(
        market_session_id=closed.market_session_id,
        sequence=len(events) + 1,
        event_type=PaperMarketSessionEventType.SESSION_TRANSITIONED,
        previous_status=PaperMarketSessionStatus.OPEN,
        new_status=PaperMarketSessionStatus.CLOSED,
        reason_code="UNIT_CLOSE",
        effective_at=NOW + timedelta(hours=8),
        payload={"status_sequence": closed.status_sequence},
    )
    venue_snapshot = PaperVenueSnapshot(
        session=_venue_session(), orders=(order,), fills=(), events=()
    )
    checker = PaperMarketSessionIntegrityChecker()
    with pytest.raises(PaperMarketSessionError) as caught:
        checker.validate_close_completeness(
            market_session=closed,
            events=(*events, close_event),
            venue_snapshot=venue_snapshot,
        )
    assert caught.value.code is (
        PaperMarketSessionErrorCode.PAPER_ORDERBOOK_INTEGRITY_FAILURE
    )


def test_artifacts_have_50_scenarios_reload_and_tamper_fail_closed(
    tmp_path: Path,
) -> None:
    values = create_m5_paper_market_session_artifacts()
    assert len(SCENARIO_NAMES) == 50
    assert values[2].state == "M5_PAPER_ORDERBOOK_SESSION_CONTROL_READY"
    assert values[2].handoff == "READY_FOR_M5_PAPER_RUNTIME_ORCHESTRATION"
    store = M5PaperMarketSessionArtifactStore(tmp_path)
    store.write_all(values)
    assert store.load_all() == values
    path = store.paths()[2]
    path.write_text(path.read_text().replace('"PASS"', '"FAIL"', 1))
    with pytest.raises(M5PaperMarketSessionArtifactError):
        store.load_all()


@pytest.mark.parametrize("fault", required_paper_market_session_faults())
def test_all_required_failure_points_are_deterministic(
    fault: PaperMarketSessionFault,
) -> None:
    enabled = PaperMarketSessionFailureInjector(enabled=frozenset({fault}))
    with pytest.raises(InjectedPaperMarketSessionFault):
        enabled.inject(fault)
    PaperMarketSessionFailureInjector().inject(fault)


def test_required_failure_registry_has_20_points() -> None:
    assert len(required_paper_market_session_faults()) == 20
