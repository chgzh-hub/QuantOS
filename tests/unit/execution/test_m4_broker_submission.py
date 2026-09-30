"""M4-03 broker-neutral domain, fake adapter, and governance tests."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.core.enums import OrderStatus, OrderType, Side
from quantos.core.models import Order
from quantos.execution.broker_submission import (
    BrokerAdapterCallError,
    BrokerLookupStatus,
    BrokerSubmissionErrorCode,
    BrokerSubmissionPolicy,
    BrokerSubmissionRequest,
    OrderSubmissionBundle,
    SubmissionEventType,
    SubmissionIntegrityChecker,
    SubmissionState,
    create_submission_event,
    create_submission_record,
    evolve_submission_record,
)
from quantos.execution.broker_submission_artifacts import (
    M4BrokerSubmissionArtifactError,
    M4BrokerSubmissionArtifactStore,
    create_m4_broker_submission_artifacts,
)
from quantos.execution.fake_broker import FakeBrokerAdapter, FakeBrokerMode
from quantos.execution.models import ExecutionOrderLink
from quantos.execution.order_lifecycle import OrderLifecycleBundle

NOW = datetime(2026, 9, 30, tzinfo=timezone.utc)


def _request() -> BrokerSubmissionRequest:
    order = Order(
        order_id=UUID("10000000-0000-0000-0000-000000000001"),
        order_intent_id=UUID("11000000-0000-0000-0000-000000000001"),
        strategy_id="synthetic-strategy",
        symbol="AAA",
        side=Side.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("2"),
        filled_quantity=Decimal("0"),
        status=OrderStatus.CREATED,
        limit_price=None,
        created_at=NOW,
        updated_at=NOW,
    )
    link = ExecutionOrderLink.model_construct(
        execution_attempt_id=UUID("20000000-0000-0000-0000-000000000001"),
        execution_request_id=UUID("30000000-0000-0000-0000-000000000001"),
        authorization_id=UUID("40000000-0000-0000-0000-000000000001"),
    )
    bundle = OrderLifecycleBundle.model_construct(current_order=order, link=link)
    adapter = FakeBrokerAdapter(mode=FakeBrokerMode.ACCEPT, clock=NOW)
    policy = BrokerSubmissionPolicy.create_testing(version="1.0.0", created_at=NOW)
    return BrokerSubmissionRequest.create(
        order=bundle, adapter=adapter.identity, policy=policy, created_at=NOW
    )


def test_stable_client_identity_and_replay_tamper_detection() -> None:
    request = _request()
    assert request == _request()
    record = create_submission_record(request)
    first = create_submission_event(
        request=request,
        before=None,
        after=record,
        sequence=1,
        event_type=SubmissionEventType.INTENT_PERSISTED,
        effective_at=NOW,
        reason_code="PERSISTED",
    )
    started = evolve_submission_record(
        record, state=SubmissionState.PENDING, effective_at=NOW, send_attempts=1
    )
    second = create_submission_event(
        request=request,
        before=record,
        after=started,
        sequence=2,
        event_type=SubmissionEventType.SEND_STARTED,
        effective_at=NOW,
        reason_code="SEND_STARTED",
    )
    bundle = OrderSubmissionBundle(
        request=request, record=started, events=(first, second), broker_link=None
    )
    assert SubmissionIntegrityChecker().validate(bundle) == started
    with pytest.raises(Exception):
        SubmissionIntegrityChecker().validate(
            bundle.model_copy(update={"events": (second, first)})
        )
    with pytest.raises(ValidationError):
        BrokerSubmissionRequest.model_validate(
            {**request.model_dump(), "symbol": "BBB"}
        )


def test_fake_broker_accept_reject_and_failure_modes() -> None:
    async def scenario() -> None:
        request = _request()
        accept = FakeBrokerAdapter(mode=FakeBrokerMode.ACCEPT, clock=NOW)
        result = await accept.submit_order(request)
        assert result.status.value == "submitted"
        assert (
            await accept.get_order_status(request.client_order_id)
        ).status is BrokerLookupStatus.FOUND_ACCEPTED
        reject = FakeBrokerAdapter(mode=FakeBrokerMode.REJECT, clock=NOW)
        assert (await reject.submit_order(request)).status.value == "rejected"
        for mode, sent, code in (
            (
                FakeBrokerMode.FAIL_BEFORE_SEND,
                False,
                BrokerSubmissionErrorCode.BROKER_SUBMISSION_FAILED_BEFORE_SEND,
            ),
            (
                FakeBrokerMode.ACCEPT_THEN_ACK_LOSS,
                True,
                BrokerSubmissionErrorCode.BROKER_ACK_LOST,
            ),
            (
                FakeBrokerMode.UNKNOWN_AFTER_SEND,
                True,
                BrokerSubmissionErrorCode.BROKER_SUBMISSION_AMBIGUOUS,
            ),
        ):
            adapter = FakeBrokerAdapter(mode=mode, clock=NOW)
            with pytest.raises(BrokerAdapterCallError) as caught:
                await adapter.submit_order(request)
            assert caught.value.sent is sent and caught.value.code is code

    asyncio.run(scenario())


def test_artifacts_round_trip_scenarios_and_zero_production(tmp_path: Path) -> None:
    values = create_m4_broker_submission_artifacts()
    store = M4BrokerSubmissionArtifactStore(tmp_path / "m4-03")
    store.write_all(values)
    assert store.load_all() == values
    evaluation = values[2]
    assert len(evaluation.scenario_results) == 30
    assert (
        evaluation.real_broker_calls,
        evaluation.trade_creations,
        evaluation.provider_calls,
        evaluation.paper_actions,
        evaluation.live_actions,
        evaluation.future_2027_access,
    ) == (0, 0, 0, 0, 0, 0)
    store.paths()[0].write_text("{}")
    with pytest.raises(M4BrokerSubmissionArtifactError):
        store.load_all()
