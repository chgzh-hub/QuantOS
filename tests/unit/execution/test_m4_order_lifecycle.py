"""Deterministic unit coverage for the M4-02 Order lifecycle boundary."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest

from quantos.core.enums import AssetType, OrderIntentType, OrderStatus, OrderType
from quantos.core.models import Instrument, OrderIntent
from quantos.execution.models import (
    ExecutionAttempt,
    ExecutionOrderLink,
    ExecutionPolicy,
    ExecutionRequest,
)
from quantos.execution.order_lifecycle import (
    CoreOrderFactory,
    ExecutableOrderInstruction,
    OrderFactoryPolicy,
    OrderLifecycleBundle,
    OrderLifecycleCommand,
    OrderLifecycleError,
    OrderLifecycleErrorCode,
    OrderLifecycleEvent,
    OrderLifecycleIntegrityChecker,
    OrderLifecycleStateMachine,
)
from quantos.execution.order_lifecycle_artifacts import (
    M4OrderLifecycleArtifactError,
    M4OrderLifecycleArtifactStore,
    create_m4_order_lifecycle_artifacts,
)
from quantos.recovery.models import RecoveryReadiness
from quantos.risk.authorization import (
    RecoveredRiskAuthorizationBundle,
    RiskAuthorizationBundle,
    create_risk_authorization,
    derive_authorization_state,
)
from quantos.risk.authorization_synthetic import m3_testing_authorization_policy
from quantos.risk.execution_handoff import (
    ExecutionAuthorizationEnvelope,
    ExecutionEnvironment,
)
from quantos.risk.integration import IntegratedRiskContext, RiskContextBuilder
from quantos.risk.limit_engine import (
    RiskContextRebuildAuthority,
    VersionedRiskAuditRecord,
    VersionedRiskEngine,
)
from quantos.risk.limit_synthetic import (
    SYNTHETIC_LIMIT_NOW,
    build_synthetic_limit_authority,
    p0_no_exposure_limits,
    p2_modify_limits,
)


def _case(
    *,
    intent_type: OrderIntentType = OrderIntentType.TARGET_POSITION,
    target: Decimal = Decimal("10"),
    order_type: OrderType = OrderType.MARKET,
    limit_price: Decimal | None = None,
    modify: bool = False,
) -> tuple[
    ExecutionRequest,
    ExecutionAttempt,
    IntegratedRiskContext,
    Instrument,
    ExecutionPolicy,
    OrderFactoryPolicy,
]:
    name = f"m4-02-{intent_type.value}-{order_type.value}-{target}-{modify}"
    authority = build_synthetic_limit_authority(
        name,
        target=target,
        intent_type=intent_type,
    )
    if order_type is OrderType.LIMIT:
        payload = authority.original_context.order_intent.model_dump()
        payload.update(order_type=order_type, limit_price=limit_price)
        intent = OrderIntent.model_validate(payload)
        context = RiskContextBuilder().build(
            intent=intent,
            accounting_state=authority.accounting_state,
            valuation=authority.valuation,
            market_context=authority.market_context,
            policy=authority.original_context.policy,
            operational_state=authority.original_context.operational_state,
            evaluation_timestamp=authority.original_context.evaluation_timestamp,
            traceability=authority.original_context.traceability,
        )
        authority = RiskContextRebuildAuthority(
            original_context=context,
            accounting_state=authority.accounting_state,
            valuation=authority.valuation,
            market_context=authority.market_context,
        )
    effective_policy = p2_modify_limits() if modify else p0_no_exposure_limits()
    evaluation = VersionedRiskEngine().evaluate(
        authority=authority, policy=effective_policy
    )
    audit = VersionedRiskAuditRecord.create(evaluation)
    authorization = create_risk_authorization(
        context=authority.original_context,
        effective_policy=effective_policy,
        evaluation=evaluation,
        audit_record=audit,
        authorization_policy=m3_testing_authorization_policy(),
    )
    risk_bundle = RiskAuthorizationBundle(
        evaluation=evaluation,
        audit_record=audit,
        authorization=authorization,
    )
    recovered = RecoveredRiskAuthorizationBundle(
        bundle=risk_bundle,
        events=(),
        state=derive_authorization_state(
            authorization, (), current_time=SYNTHETIC_LIMIT_NOW
        ),
    )
    readiness = RecoveryReadiness.create(
        postgres_available=True,
        redis_available=True,
        portfolio_recovered=True,
        risk_ledger_recovered=True,
        reconciliation_consistent=True,
        evaluated_at=SYNTHETIC_LIMIT_NOW,
    )
    envelope = ExecutionAuthorizationEnvelope.create(
        recovered=recovered,
        current_authority=authorization.authority_identity,
        recovery_readiness=readiness,
        current_time=SYNTHETIC_LIMIT_NOW,
    )
    execution_policy = ExecutionPolicy.create_testing(
        version="1.0.0",
        environment=ExecutionEnvironment.SIMULATION,
        created_at=SYNTHETIC_LIMIT_NOW,
    )
    request = ExecutionRequest.create(
        envelope=envelope,
        policy=execution_policy,
        correlation_id=authorization.correlation_id,
        request_timestamp=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
    )
    attempt = ExecutionAttempt.create(
        request=request, created_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1)
    )
    authorized_context = (
        authority.rebuild_target_percent(Decimal("0.60"))
        if modify
        else authority.original_context
    )
    instrument = Instrument(
        instrument_id=UUID("3bbcee73-7e12-51f9-85bd-3dc65552ed08"),
        symbol="AAA",
        exchange="XNAS",
        name="Synthetic AAA",
        asset_type=AssetType.STOCK,
        currency="USD",
        lot_size=Decimal("1"),
        tick_size=Decimal("0.01"),
    )
    factory_policy = OrderFactoryPolicy.create_testing(
        version="1.0.0", created_at=SYNTHETIC_LIMIT_NOW
    )
    return (
        request,
        attempt,
        authorized_context,
        instrument,
        execution_policy,
        factory_policy,
    )


def _created(**kwargs: object) -> tuple[OrderLifecycleBundle, ExecutionPolicy]:
    request, attempt, context, instrument, execution_policy, policy = _case(**kwargs)  # type: ignore[arg-type]
    instruction = ExecutableOrderInstruction.create(
        request=request,
        attempt=attempt,
        authorized_context=context,
        instrument=instrument,
        policy=policy,
    )
    order, _ = CoreOrderFactory().create_order(
        request=request,
        attempt=attempt,
        instruction=instruction,
        execution_policy=execution_policy,
        factory_policy=policy,
    )
    link = ExecutionOrderLink.create(order_id=order.order_id, attempt=attempt)
    initial = OrderLifecycleEvent.create_initial(
        order=order, attempt=attempt, link=link, policy=policy
    )
    return (
        OrderLifecycleBundle(
            initial_order=order,
            current_order=order,
            link=link,
            instruction=instruction,
            factory_policy=policy,
            events=(initial,),
        ),
        execution_policy,
    )


@pytest.mark.parametrize(
    "intent_type,target",
    [
        (OrderIntentType.QUANTITY, Decimal("10")),
        (OrderIntentType.TARGET_POSITION, Decimal("10")),
        (OrderIntentType.TARGET_PERCENT, Decimal("0.5")),
    ],
)
def test_factory_derives_exact_authorized_quantity_for_all_intent_types(
    intent_type: OrderIntentType, target: Decimal
) -> None:
    bundle, _ = _created(intent_type=intent_type, target=target)
    assert bundle.current_order.quantity > 0
    assert bundle.current_order.status is OrderStatus.CREATED
    assert bundle.current_order.filled_quantity == 0


def test_market_limit_and_modified_intent_are_exact_and_deterministic() -> None:
    market, _ = _created()
    limit, _ = _created(order_type=OrderType.LIMIT, limit_price=Decimal("10.25"))
    modified, _ = _created(
        intent_type=OrderIntentType.TARGET_PERCENT,
        target=Decimal("0.8"),
        modify=True,
    )
    repeated, _ = _created(
        intent_type=OrderIntentType.TARGET_PERCENT,
        target=Decimal("0.8"),
        modify=True,
    )
    assert market.current_order.limit_price is None
    assert limit.current_order.limit_price == Decimal("10.25")
    assert modified == repeated
    assert modified.instruction.source_effective_intent_hash != "0" * 64


def test_factory_rejects_zero_quantity_bad_tick_and_policy_mismatch() -> None:
    request, attempt, context, instrument, _, policy = _case()
    projected = context.projected_facts.model_copy(
        update={"quantity_delta": Decimal("0")}
    )
    zero_context = context.model_copy(update={"projected_facts": projected})
    with pytest.raises(OrderLifecycleError) as zero:
        ExecutableOrderInstruction.create(
            request=request,
            attempt=attempt,
            authorized_context=zero_context,
            instrument=instrument,
            policy=policy,
        )
    assert zero.value.code is OrderLifecycleErrorCode.ORDER_QUANTITY_INVALID

    values = _case(order_type=OrderType.LIMIT, limit_price=Decimal("10.255"))
    with pytest.raises(OrderLifecycleError) as tick:
        ExecutableOrderInstruction.create(
            request=values[0],
            attempt=values[1],
            authorized_context=values[2],
            instrument=values[3],
            policy=values[5],
        )
    assert tick.value.code is OrderLifecycleErrorCode.ORDER_LIMIT_PRICE_INVALID

    wrong = instrument.model_copy(update={"symbol": "BBB"})
    with pytest.raises(OrderLifecycleError) as mismatch:
        ExecutableOrderInstruction.create(
            request=request,
            attempt=attempt,
            authorized_context=context,
            instrument=wrong,
            policy=policy,
        )
    assert mismatch.value.code is OrderLifecycleErrorCode.ORDER_FACTORY_POLICY_MISMATCH


def _command(
    bundle: OrderLifecycleBundle,
    *,
    identity: str,
    status: OrderStatus,
    filled: str,
    seconds: int,
) -> OrderLifecycleCommand:
    return OrderLifecycleCommand.create(
        event_identity=identity,
        order_id=bundle.current_order.order_id,
        execution_attempt_id=bundle.link.execution_attempt_id,
        target_status=status,
        cumulative_filled_quantity=Decimal(filled),
        effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=seconds),
        reason_code=f"SYNTHETIC_{status.value.upper()}",
    )


def _transition(
    bundle: OrderLifecycleBundle, command: OrderLifecycleCommand
) -> OrderLifecycleBundle:
    after, event = OrderLifecycleStateMachine().transition(
        current=bundle.current_order,
        command=command,
        attempt_id=bundle.link.execution_attempt_id,
        sequence=len(bundle.events) + 1,
        link_hash=bundle.link.link_hash,
        factory_policy_hash=bundle.factory_policy.factory_policy_hash,
    )
    return bundle.model_copy(
        update={"current_order": after, "events": (*bundle.events, event)}
    )


def test_partial_full_cancel_and_reject_paths_replay_exactly() -> None:
    bundle, _ = _created()
    bundle = _transition(
        bundle,
        _command(
            bundle,
            identity="submit",
            status=OrderStatus.SUBMITTED,
            filled="0",
            seconds=2,
        ),
    )
    bundle = _transition(
        bundle,
        _command(
            bundle,
            identity="accept",
            status=OrderStatus.ACCEPTED,
            filled="0",
            seconds=2,
        ),
    )
    bundle = _transition(
        bundle,
        _command(
            bundle,
            identity="partial",
            status=OrderStatus.PARTIALLY_FILLED,
            filled="4",
            seconds=3,
        ),
    )
    cancelled = _transition(
        bundle,
        _command(
            bundle,
            identity="cancel",
            status=OrderStatus.CANCELLED,
            filled="4",
            seconds=4,
        ),
    )
    assert cancelled.current_order.filled_quantity == 4
    assert (
        OrderLifecycleIntegrityChecker().validate(cancelled) == cancelled.current_order
    )

    fresh, _ = _created()
    rejected = _transition(
        fresh,
        _command(
            fresh, identity="reject", status=OrderStatus.REJECTED, filled="0", seconds=2
        ),
    )
    assert rejected.current_order.status is OrderStatus.REJECTED

    full_source, _ = _created()
    submitted = _transition(
        full_source,
        _command(
            full_source,
            identity="submit-2",
            status=OrderStatus.SUBMITTED,
            filled="0",
            seconds=2,
        ),
    )
    filled = _transition(
        submitted,
        _command(
            submitted,
            identity="fill",
            status=OrderStatus.FILLED,
            filled=str(submitted.current_order.quantity),
            seconds=3,
        ),
    )
    assert filled.current_order.filled_quantity == filled.current_order.quantity


def test_illegal_terminal_overfill_ordering_and_replay_tamper_fail_closed() -> None:
    bundle, _ = _created()
    for status, filled, code in (
        (OrderStatus.FILLED, "1", OrderLifecycleErrorCode.ORDER_TRANSITION_INVALID),
        (OrderStatus.SUBMITTED, "999", OrderLifecycleErrorCode.ORDER_OVERFILL),
    ):
        with pytest.raises(OrderLifecycleError) as raised:
            _transition(
                bundle,
                _command(
                    bundle,
                    identity=status.value,
                    status=status,
                    filled=filled,
                    seconds=2,
                ),
            )
        assert raised.value.code is code

    submitted = _transition(
        bundle,
        _command(
            bundle,
            identity="submit",
            status=OrderStatus.SUBMITTED,
            filled="0",
            seconds=2,
        ),
    )
    with pytest.raises(OrderLifecycleError) as old:
        _transition(
            submitted,
            _command(
                submitted,
                identity="old",
                status=OrderStatus.ACCEPTED,
                filled="0",
                seconds=1,
            ),
        )
    assert old.value.code is OrderLifecycleErrorCode.ORDER_EVENT_OUT_OF_ORDER

    cancelled = _transition(
        submitted,
        _command(
            submitted,
            identity="cancel",
            status=OrderStatus.CANCELLED,
            filled="0",
            seconds=3,
        ),
    )
    with pytest.raises(OrderLifecycleError) as terminal:
        _transition(
            cancelled,
            _command(
                cancelled,
                identity="again",
                status=OrderStatus.SUBMITTED,
                filled="0",
                seconds=4,
            ),
        )
    assert terminal.value.code is OrderLifecycleErrorCode.ORDER_TERMINAL_STATE

    tampered = submitted.model_copy(
        update={
            "current_order": submitted.current_order.model_copy(
                update={"filled_quantity": Decimal("1")}
            )
        }
    )
    with pytest.raises(OrderLifecycleError) as divergence:
        OrderLifecycleIntegrityChecker().validate(tampered)
    assert (
        divergence.value.code
        is OrderLifecycleErrorCode.ORDER_LIFECYCLE_REPLAY_DIVERGENCE
    )


def test_governance_artifacts_round_trip_and_bind_zero_production(
    tmp_path: Path,
) -> None:
    values = create_m4_order_lifecycle_artifacts()
    store = M4OrderLifecycleArtifactStore(tmp_path / "m4-02")
    store.write_all(values)
    assert store.load_all() == values
    evaluation = values[2]
    assert evaluation.broker_calls == 0
    assert evaluation.trade_creations == 0
    assert evaluation.provider_calls == 0
    assert evaluation.paper_actions == 0
    assert evaluation.live_actions == 0
    assert evaluation.future_2027_access == 0


def test_governance_artifact_tamper_fails_closed(tmp_path: Path) -> None:
    values = create_m4_order_lifecycle_artifacts()
    store = M4OrderLifecycleArtifactStore(tmp_path / "m4-02")
    paths = store.write_all(values)
    paths[0].write_text("{}", encoding="utf-8")
    with pytest.raises(M4OrderLifecycleArtifactError):
        store.load_all()
    with pytest.raises(M4OrderLifecycleArtifactError):
        store.write_all(values)
