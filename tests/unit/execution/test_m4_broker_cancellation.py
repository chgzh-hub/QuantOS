"""M4-05 cancellation and reconciliation contracts."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.core.enums import OrderStatus
from quantos.execution.broker_cancellation import (
    BrokerCancelPolicy,
    BrokerCancelRequest,
    BrokerOrderState,
    BrokerOrderStatusReport,
    CancelErrorCode,
    CancelProcessingError,
    CancelResultStatus,
    CancelState,
    OrderCancelRecord,
    ReconciliationAction,
    ReconciliationOutcome,
    create_cancel_record,
    evolve_cancel_record,
    reconcile_facts,
    validate_fill_cancel_boundary,
)
from quantos.execution.broker_cancellation_artifacts import (
    M4CancellationArtifactError,
    M4CancellationArtifactStore,
    create_m4_cancellation_artifacts,
)
from quantos.execution.broker_submission import OrderSubmissionBundle
from quantos.execution.fake_cancellation_broker import (
    FakeBrokerCancellationAdapter,
    FakeCancelMode,
)

NOW = datetime(2026, 10, 1, tzinfo=timezone.utc)
IDS = [UUID(f"{i}0000000-0000-0000-0000-000000000005") for i in range(1, 6)]


def _request(
    mode: FakeCancelMode = FakeCancelMode.CANCEL_ACCEPT, *, local: bool = False
) -> tuple[BrokerCancelRequest, FakeBrokerCancellationAdapter, BrokerCancelPolicy]:
    adapter = FakeBrokerCancellationAdapter(mode=mode, clock=NOW)
    policy = BrokerCancelPolicy.create_testing(
        version="1.0.0", adapter=adapter.identity, created_at=NOW
    )
    submission = (
        None
        if local
        else cast(
            OrderSubmissionBundle,
            SimpleNamespace(
                broker_link=SimpleNamespace(broker_order_id="broker-5"),
                record=SimpleNamespace(
                    broker_order_id="broker-5",
                    client_order_id="client-5",
                    submission_record_id=IDS[4],
                ),
            ),
        )
    )
    request = BrokerCancelRequest.create(
        order_id=IDS[0],
        execution_attempt_id=IDS[1],
        execution_request_id=IDS[2],
        authorization_id=IDS[3],
        adapter=adapter.identity,
        policy=policy,
        created_at=NOW,
        submission=submission,
    )
    return request, adapter, policy


def _ambiguous() -> tuple[
    BrokerCancelRequest,
    OrderCancelRecord,
    FakeBrokerCancellationAdapter,
    BrokerCancelPolicy,
]:
    request, adapter, policy = _request()
    record = evolve_cancel_record(
        create_cancel_record(request, local_only=False),
        state=CancelState.AMBIGUOUS,
        at=NOW,
        send_attempts=1,
    )
    return request, record, adapter, policy


def _report(
    request: BrokerCancelRequest,
    state: BrokerOrderState,
    quantity: Decimal | None = None,
) -> BrokerOrderStatusReport:
    return BrokerOrderStatusReport.create(
        client_order_id=request.client_order_id or "missing",
        broker_order_id=request.broker_order_id or "missing",
        state=state,
        cumulative_filled_quantity=quantity,
        cancel_effective_at=NOW if state is BrokerOrderState.CANCELLED else None,
        observed_at=NOW,
        adapter_identity_hash=request.adapter_identity_hash,
    )


def test_identity_policy_and_local_semantics() -> None:
    a, _, p = _request()
    b, _, p2 = _request()
    local, adapter, _ = _request(local=True)
    assert a == b and p == p2
    assert (
        local.local_only
        and create_cancel_record(local, local_only=True).state is CancelState.NOT_NEEDED
    )
    assert adapter.cancel_calls == 0


@pytest.mark.parametrize(
    "mode,status,code,sent",
    [
        (FakeCancelMode.CANCEL_ACCEPT, CancelResultStatus.CANCELLED, None, None),
        (FakeCancelMode.CANCEL_REJECT, CancelResultStatus.REJECTED, None, None),
        (
            FakeCancelMode.CANCEL_FAIL_BEFORE_SEND,
            None,
            CancelErrorCode.CANCEL_FAILED_BEFORE_SEND,
            False,
        ),
        (
            FakeCancelMode.CANCEL_ACCEPT_THEN_ACK_LOSS,
            None,
            CancelErrorCode.CANCEL_AMBIGUOUS,
            True,
        ),
        (FakeCancelMode.CANCEL_UNKNOWN, None, CancelErrorCode.CANCEL_AMBIGUOUS, True),
    ],
)
def test_fake_outcomes(mode, status, code, sent):  # type: ignore[no-untyped-def]
    request, adapter, _ = _request(mode)

    async def run() -> None:
        if code is None:
            result = await adapter.cancel_order(request)
            assert result.status is status
        else:
            with pytest.raises(CancelProcessingError) as caught:
                await adapter.cancel_order(request)
            assert caught.value.code is code and getattr(caught.value, "sent") is sent

    asyncio.run(run())


@pytest.mark.parametrize(
    "state,local,lqty,bqty,outcome,action",
    [
        (
            BrokerOrderState.CANCELLED,
            OrderStatus.SUBMITTED,
            "0",
            None,
            ReconciliationOutcome.LOCAL_BEHIND_BROKER,
            ReconciliationAction.APPLY_CANCEL_TRANSITION,
        ),
        (
            BrokerOrderState.CANCELLED,
            OrderStatus.CANCELLED,
            "0",
            None,
            ReconciliationOutcome.CONSISTENT,
            ReconciliationAction.NO_ACTION,
        ),
        (
            BrokerOrderState.FILLED,
            OrderStatus.SUBMITTED,
            "0",
            "10",
            ReconciliationOutcome.FILL_RECONCILIATION_REQUIRED,
            ReconciliationAction.FETCH_MISSING_FILLS,
        ),
        (
            BrokerOrderState.FILLED,
            OrderStatus.FILLED,
            "10",
            "10",
            ReconciliationOutcome.CONSISTENT,
            ReconciliationAction.NO_ACTION,
        ),
        (
            BrokerOrderState.PARTIALLY_FILLED,
            OrderStatus.SUBMITTED,
            "0",
            "3",
            ReconciliationOutcome.FILL_RECONCILIATION_REQUIRED,
            ReconciliationAction.FETCH_MISSING_FILLS,
        ),
        (
            BrokerOrderState.PARTIALLY_FILLED,
            OrderStatus.PARTIALLY_FILLED,
            "3",
            "3",
            ReconciliationOutcome.CONSISTENT,
            ReconciliationAction.NO_ACTION,
        ),
        (
            BrokerOrderState.OPEN,
            OrderStatus.SUBMITTED,
            "0",
            None,
            ReconciliationOutcome.CANCEL_RECONCILIATION_REQUIRED,
            ReconciliationAction.RECONCILE_CANCEL,
        ),
        (
            BrokerOrderState.OPEN,
            OrderStatus.CANCELLED,
            "0",
            None,
            ReconciliationOutcome.BROKER_BEHIND_LOCAL,
            ReconciliationAction.MANUAL_REVIEW_REQUIRED,
        ),
        (
            BrokerOrderState.REJECTED,
            OrderStatus.SUBMITTED,
            "0",
            None,
            ReconciliationOutcome.ORDER_STATE_DIVERGENCE,
            ReconciliationAction.MANUAL_REVIEW_REQUIRED,
        ),
        (
            BrokerOrderState.NOT_FOUND,
            OrderStatus.SUBMITTED,
            "0",
            None,
            ReconciliationOutcome.UNKNOWN,
            ReconciliationAction.BLOCK_ORDER_ACTIONS,
        ),
        (
            BrokerOrderState.UNKNOWN,
            OrderStatus.SUBMITTED,
            "0",
            None,
            ReconciliationOutcome.UNKNOWN,
            ReconciliationAction.BLOCK_ORDER_ACTIONS,
        ),
    ],
)
def test_mapping(state, local, lqty, bqty, outcome, action):  # type: ignore[no-untyped-def]
    request, record, _, _ = _ambiguous()
    fact = reconcile_facts(
        request=request,
        record=record,
        local_status=local,
        local_filled=Decimal(lqty),
        report=_report(request, state, None if bqty is None else Decimal(bqty)),
        sequence=1,
    )
    assert fact.outcome is outcome and fact.required_action is action


def test_fill_boundary_semantics() -> None:
    request, _, _, _ = _ambiguous()
    cancelled = evolve_cancel_record(
        create_cancel_record(request, local_only=False),
        state=CancelState.CANCELLED,
        at=NOW,
        send_attempts=1,
        cancel_effective_at=NOW,
    )
    assert validate_fill_cancel_boundary(
        cancel=cancelled, fill_timestamp=NOW - timedelta(microseconds=1)
    )
    assert validate_fill_cancel_boundary(cancel=cancelled, fill_timestamp=NOW)
    with pytest.raises(CancelProcessingError) as caught:
        validate_fill_cancel_boundary(
            cancel=cancelled, fill_timestamp=NOW + timedelta(microseconds=1)
        )
    assert caught.value.code is CancelErrorCode.POST_CANCEL_FILL_RECONCILIATION_REQUIRED
    with pytest.raises(CancelProcessingError):
        validate_fill_cancel_boundary(cancel=_ambiguous()[1], fill_timestamp=NOW)


def test_tamper_fails_closed() -> None:
    request, record, _, _ = _ambiguous()
    report = _report(request, BrokerOrderState.OPEN)
    with pytest.raises(ValidationError):
        BrokerCancelRequest.model_validate(
            {**request.model_dump(), "order_id": UUID(int=9)}
        )
    with pytest.raises(ValidationError):
        type(record).model_validate({**record.model_dump(), "send_attempts": 0})
    with pytest.raises(ValidationError):
        BrokerOrderStatusReport.model_validate(
            {**report.model_dump(), "state": BrokerOrderState.UNKNOWN}
        )


def test_artifacts(tmp_path: Path) -> None:
    values = create_m4_cancellation_artifacts()
    store = M4CancellationArtifactStore(tmp_path / "m4-05")
    store.write_all(values)
    assert store.load_all() == values and len(values[2].scenario_results) == 34
    assert (
        values[2].real_broker_calls,
        values[2].production_trades,
        values[2].paper_actions,
        values[2].live_actions,
        values[2].provider_calls,
        values[2].future_2027_access,
    ) == (0, 0, 0, 0, 0, 0)
    store.paths()[0].write_text("{}")
    with pytest.raises(M4CancellationArtifactError):
        store.load_all()
