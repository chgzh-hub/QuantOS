"""M5-01 deterministic paper-broker foundation tests."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.core.enums import OrderStatus, OrderType, Side
from quantos.core.models import Order
from quantos.execution.broker_submission import (
    BrokerAdapter,
    BrokerSubmissionPolicy,
    BrokerSubmissionRequest,
    BrokerSubmissionStatus,
)
from quantos.execution.fake_broker import FakeBrokerAdapter, FakeBrokerMode
from quantos.execution.models import ExecutionOrderLink
from quantos.execution.order_lifecycle import OrderLifecycleBundle
from quantos.execution.paper import (
    DeterministicPaperFillModelV1,
    FixedCommissionSyntheticTestModel,
    PaperAccount,
    PaperBrokerAdapter,
    PaperErrorCode,
    PaperExecutionPolicy,
    PaperExecutionScenario,
    PaperFillBehavior,
    PaperMarketContext,
    PaperMarketState,
    PaperRandomnessMode,
    PaperRandomnessPolicy,
    PaperSimulationError,
    PaperSubmissionBehavior,
    PaperVenueIdentity,
    ZeroLatencySyntheticTestModel,
)
from quantos.execution.paper_artifacts import (
    SCENARIO_NAMES,
    M5PaperArtifactError,
    M5PaperArtifactStore,
    M5PaperBrokerArchitecture,
    create_m5_paper_foundation_artifacts,
)
from quantos.risk.execution_handoff import ExecutionEnvironment

NOW = datetime(2026, 10, 2, tzinfo=timezone.utc)


class _PaperFixture(NamedTuple):
    venue: PaperVenueIdentity
    account: PaperAccount
    fill: DeterministicPaperFillModelV1
    latency: ZeroLatencySyntheticTestModel
    commission: FixedCommissionSyntheticTestModel
    randomness: PaperRandomnessPolicy
    policy: PaperExecutionPolicy
    scenario: PaperExecutionScenario
    adapter: PaperBrokerAdapter
    order: Order
    request: BrokerSubmissionRequest


def _build(
    *,
    submission: PaperSubmissionBehavior = PaperSubmissionBehavior.ACCEPT,
    fill_behavior: PaperFillBehavior = PaperFillBehavior.FULL_FILL,
    fractions: tuple[Decimal, ...] = (Decimal("1"),),
    commission: Decimal = Decimal("0"),
    fill_version: str = "1.0.0",
    randomness: PaperRandomnessPolicy | None = None,
) -> _PaperFixture:
    venue = PaperVenueIdentity.create(
        venue_name="Synthetic Venue",
        adapter_id="quantos.paper-broker",
        adapter_version="1.0.0",
    )
    account = PaperAccount.create(
        venue=venue,
        base_currency="USD",
        account_label="opaque-test-account",
        created_at=NOW,
    )
    fill = DeterministicPaperFillModelV1(version=fill_version)
    latency = ZeroLatencySyntheticTestModel()
    fee = FixedCommissionSyntheticTestModel(per_fill=commission)
    random_policy = randomness or PaperRandomnessPolicy.deterministic()
    policy = PaperExecutionPolicy.create_testing(
        version="1.0.0",
        venue=venue,
        fill_model=fill.identity,
        latency_model=latency.identity,
        commission_model=fee.identity,
        randomness=random_policy,
        market_context_policy_identity="explicit-synthetic-context-v1",
        cancellation_semantics_identity="synthetic-cancel-v1",
    )
    scenario = PaperExecutionScenario.create(
        account=account,
        venue=venue,
        policy=policy,
        fill_model=fill.identity,
        latency_model=latency.identity,
        commission_model=fee.identity,
        randomness=random_policy,
        market_context_authority="m5-01-test-context",
        submission_behavior=submission,
        fill_behavior=fill_behavior,
        fill_fractions=fractions,
        fixture_timestamp=NOW,
    )
    adapter = PaperBrokerAdapter(
        venue=venue,
        account=account,
        policy=policy,
        scenario=scenario,
        fill_model=fill,
        latency_model=latency,
        commission_model=fee,
        randomness=random_policy,
    )
    order = Order(
        order_id=UUID("10000000-0000-0000-0000-000000000005"),
        order_intent_id=UUID("11000000-0000-0000-0000-000000000005"),
        strategy_id="synthetic-strategy",
        symbol="AAA",
        side=Side.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("4"),
        filled_quantity=Decimal("0"),
        status=OrderStatus.CREATED,
        created_at=NOW,
        updated_at=NOW,
    )
    link = ExecutionOrderLink.model_construct(
        execution_attempt_id=UUID("20000000-0000-0000-0000-000000000005"),
        execution_request_id=UUID("30000000-0000-0000-0000-000000000005"),
        authorization_id=UUID("40000000-0000-0000-0000-000000000005"),
    )
    bundle = OrderLifecycleBundle.model_construct(current_order=order, link=link)
    submission_policy = BrokerSubmissionPolicy.create_testing(
        version="1.0.0", created_at=NOW
    )
    request = BrokerSubmissionRequest.create(
        order=bundle,
        adapter=adapter.identity,
        policy=submission_policy,
        created_at=NOW,
    )
    return _PaperFixture(
        venue=venue,
        account=account,
        fill=fill,
        latency=latency,
        commission=fee,
        randomness=random_policy,
        policy=policy,
        scenario=scenario,
        adapter=adapter,
        order=order,
        request=request,
    )


def _context(
    *,
    state: PaperMarketState = PaperMarketState.OPEN,
    price: Decimal | None = Decimal("10"),
    bid: Decimal | None = None,
    ask: Decimal | None = None,
    timestamp: datetime = NOW,
) -> PaperMarketContext:
    return PaperMarketContext.create(
        instrument_identity="synthetic:AAA:XNAS",
        symbol="AAA",
        exchange="XNAS",
        timestamp=timestamp,
        market_state=state,
        reference_price=price,
        bid=bid,
        ask=ask,
        source_identity="m5-01-test-context",
    )


async def _exercise_contract(
    adapter: BrokerAdapter, request: BrokerSubmissionRequest
) -> tuple[str, str]:
    result = await adapter.submit_order(request)
    lookup = await adapter.get_order_status(request.client_order_id)
    assert result.broker_order_id is not None
    return result.broker_order_id, lookup.status.value


def test_models_are_frozen_deterministic_and_simulation_only() -> None:
    first = _build()
    second = _build()
    venue, account, *_rest, policy, scenario, adapter, order, _request = first
    assert venue == second[0] and account == second[1]
    assert policy == second[6] and scenario == second[7]
    assert venue.environment is ExecutionEnvironment.SIMULATION
    assert adapter.identity.authority == ("DETERMINISTIC_PAPER_BROKER_ENGINEERING_ONLY")
    assert account.authority == "OPAQUE_IDENTITY_ONLY_NOT_CASH_AUTHORITY"
    fields = set(PaperAccount.model_fields)
    assert "balance" not in fields
    assert not ({"api_key", "token", "password", "credential"} & fields)
    with pytest.raises(ValidationError):
        account.account_label = "changed"
    assert order.status is OrderStatus.CREATED and order.filled_quantity == 0


def test_fake_and_paper_adapters_satisfy_the_same_contract() -> None:
    async def scenario() -> None:
        *_, paper, _order, request = _build()
        paper_result = await _exercise_contract(paper, request)
        fake = FakeBrokerAdapter(mode=FakeBrokerMode.ACCEPT, clock=NOW)
        fake_request = request.model_copy(
            update={"adapter_identity_hash": fake.identity.identity_hash}
        )
        paper_broker_id, paper_lookup = paper_result
        fake_broker_id, fake_lookup = await _exercise_contract(fake, fake_request)
        assert paper_broker_id.startswith("paper-")
        assert fake_broker_id.startswith("fake-")
        assert paper_lookup == fake_lookup == "found_accepted"

    asyncio.run(scenario())


def test_stable_submission_retry_reject_and_conflict() -> None:
    async def scenario() -> None:
        *_, adapter, _order, request = _build()
        first = await adapter.submit_order(request)
        replay = await adapter.submit_order(request)
        assert first == replay and adapter.submit_calls == 2
        assert first.status is BrokerSubmissionStatus.SUBMITTED
        different = request.model_copy(update={"request_hash": "f" * 64})
        with pytest.raises(PaperSimulationError) as conflict:
            await adapter.submit_order(different)
        assert conflict.value.code is PaperErrorCode.PAPER_ADAPTER_STATE_CONFLICT

        *_, reject, _reject_order, reject_request = _build(
            submission=PaperSubmissionBehavior.REJECT,
            fill_behavior=PaperFillBehavior.NO_FILL,
            fractions=(),
        )
        result = await reject.submit_order(reject_request)
        repeat_reject = await reject.submit_order(reject_request)
        rejected_lookup = await reject.get_order_status(reject_request.client_order_id)
        assert result == repeat_reject
        assert result.status is BrokerSubmissionStatus.REJECTED
        assert result.broker_order_id is None
        assert rejected_lookup.status.value == "found_rejected"

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("behavior", "fractions", "expected_quantities"),
    [
        (PaperFillBehavior.FULL_FILL, (Decimal("1"),), (Decimal("4"),)),
        (PaperFillBehavior.NO_FILL, (), ()),
        (
            PaperFillBehavior.PARTIAL_FILL,
            (Decimal("0.25"),),
            (Decimal("1"),),
        ),
        (
            PaperFillBehavior.MULTI_PARTIAL_FILL,
            (Decimal("0.25"), Decimal("0.25"), Decimal("0.5")),
            (Decimal("1"), Decimal("1"), Decimal("2")),
        ),
    ],
)
def test_deterministic_fill_shapes_and_strong_identities(
    behavior: PaperFillBehavior,
    fractions: tuple[Decimal, ...],
    expected_quantities: tuple[Decimal, ...],
) -> None:
    async def scenario() -> None:
        *_, adapter, order, request = _build(
            fill_behavior=behavior, fractions=fractions
        )
        result = await adapter.submit_order(request)
        batch = adapter.generate_fills(request=request, context=_context())
        replay = adapter.generate_fills(request=request, context=_context())
        assert result.broker_order_id == batch.broker_order_id
        assert batch == replay
        assert tuple(fill.fill_quantity for fill in batch.fills) == expected_quantities
        assert tuple(fill.broker_sequence for fill in batch.fills) == tuple(
            range(1, len(batch.fills) + 1)
        )
        assert len({fill.broker_fill_id for fill in batch.fills}) == len(batch.fills)
        assert all(
            fill.adapter_id == adapter.identity.adapter_id for fill in batch.fills
        )
        assert order.status is OrderStatus.CREATED and order.filled_quantity == 0
        if batch.fills:
            audit = adapter.create_audit(request=request, batch=batch)
            assert audit.deterministic_result_hash

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("state", "code"),
    [
        (PaperMarketState.CLOSED, PaperErrorCode.PAPER_MARKET_CLOSED),
        (PaperMarketState.HALTED, PaperErrorCode.PAPER_MARKET_HALTED),
    ],
)
def test_closed_and_halted_markets_fail_safe(
    state: PaperMarketState, code: PaperErrorCode
) -> None:
    async def scenario() -> None:
        *_, adapter, _order, request = _build()
        await adapter.submit_order(request)
        with pytest.raises(PaperSimulationError) as caught:
            adapter.generate_fills(request=request, context=_context(state=state))
        assert caught.value.code is code

    asyncio.run(scenario())


def test_missing_price_bid_ask_and_explicit_market_authority() -> None:
    async def missing() -> None:
        *_, adapter, _order, request = _build()
        await adapter.submit_order(request)
        with pytest.raises(PaperSimulationError) as caught:
            adapter.generate_fills(request=request, context=_context(price=None))
        assert caught.value.code is PaperErrorCode.PAPER_REFERENCE_PRICE_INVALID

    asyncio.run(missing())
    context = _context(bid=Decimal("9.99"), ask=Decimal("10.01"))
    assert context.bid == Decimal("9.99") and context.ask == Decimal("10.01")
    with pytest.raises(ValidationError):
        _context(bid=Decimal("10.02"), ask=Decimal("10.01"))


def test_commission_is_explicit_and_flows_only_on_fill_fact() -> None:
    async def scenario(amount: Decimal) -> Decimal:
        *_, adapter, _order, request = _build(commission=amount)
        await adapter.submit_order(request)
        batch = adapter.generate_fills(request=request, context=_context())
        return batch.fills[0].commission

    assert asyncio.run(scenario(Decimal("0"))) == Decimal("0")
    assert asyncio.run(scenario(Decimal("1.25"))) == Decimal("1.25")


def test_replay_and_changed_model_context_seed_change_identity() -> None:
    first = _build()
    assert first[7].scenario_hash == _build()[7].scenario_hash
    changed_model = _build(fill_version="1.0.1")
    assert first[2].identity.identity_hash != changed_model[2].identity.identity_hash
    assert first[7].scenario_hash != changed_model[7].scenario_hash
    seeded = PaperRandomnessPolicy.seeded(
        seed=7, model_version="1.0.0", scenario_identity="seeded-fixture"
    )
    changed_seed = _build(randomness=seeded)
    assert changed_seed[5].mode is PaperRandomnessMode.SEEDED
    assert first[7].scenario_hash != changed_seed[7].scenario_hash
    assert (
        _context().context_hash
        != _context(timestamp=NOW + timedelta(seconds=1)).context_hash
    )


def test_market_context_replay_conflict_fails_closed() -> None:
    async def scenario() -> None:
        *_, adapter, _order, request = _build()
        await adapter.submit_order(request)
        adapter.generate_fills(request=request, context=_context())
        with pytest.raises(PaperSimulationError) as caught:
            adapter.generate_fills(
                request=request,
                context=_context(timestamp=NOW + timedelta(seconds=1)),
            )
        assert caught.value.code is (PaperErrorCode.PAPER_SCENARIO_IDENTITY_CONFLICT)

    asyncio.run(scenario())


def test_error_taxonomy_is_complete() -> None:
    assert {item.value for item in PaperErrorCode} == {
        "PAPER_POLICY_MISMATCH",
        "PAPER_ACCOUNT_MISMATCH",
        "PAPER_VENUE_MISMATCH",
        "PAPER_MARKET_CONTEXT_MISSING",
        "PAPER_MARKET_CLOSED",
        "PAPER_MARKET_HALTED",
        "PAPER_REFERENCE_PRICE_INVALID",
        "PAPER_FILL_MODEL_MISMATCH",
        "PAPER_LATENCY_MODEL_MISMATCH",
        "PAPER_COMMISSION_MODEL_MISMATCH",
        "PAPER_SCENARIO_IDENTITY_CONFLICT",
        "PAPER_RANDOMNESS_POLICY_INVALID",
        "PAPER_ENVIRONMENT_NOT_AUTHORIZED",
        "PAPER_ADAPTER_STATE_CONFLICT",
    }


def test_artifacts_scenarios_reload_tamper_and_authority(tmp_path: Path) -> None:
    values = create_m5_paper_foundation_artifacts()
    assert values == create_m5_paper_foundation_artifacts()
    architecture, decision, evaluation, foundation = values
    assert architecture.m4_handoff_hash == (
        "f91d06ee2f65b7d907901691ec33c82c52dfaeaf7d1b1bc4871630b34378fb75"
    )
    assert len(evaluation.scenario_results) == len(SCENARIO_NAMES) == 30
    assert set(evaluation.zero_side_effects.model_dump().values()) == {0}
    assert evaluation.state == "M5_PAPER_BROKER_FOUNDATION_READY"
    assert evaluation.handoff == "READY_FOR_M5_PAPER_MARKET_EXECUTION_MODELS"
    assert not architecture.paper_enabled and not decision.paper_enabled
    assert not evaluation.paper_enabled and not evaluation.live_enabled
    assert foundation.explicit_fixture_clock
    store = M5PaperArtifactStore(tmp_path)
    paths = store.write_all(values)
    assert store.load_all() == values
    store.write_all(values)
    paths[-1].write_text("{}")
    with pytest.raises(M5PaperArtifactError):
        store.load_all()


def test_artifact_authority_and_hash_tamper_fail_closed() -> None:
    architecture, *_ = create_m5_paper_foundation_artifacts()
    payload = architecture.model_dump(mode="json")
    payload["m4_handoff_hash"] = "0" * 64
    with pytest.raises(ValidationError):
        M5PaperBrokerArchitecture.model_validate(payload)
    payload = architecture.model_dump(mode="json")
    payload["architecture_hash"] = "0" * 64
    with pytest.raises(ValidationError):
        M5PaperBrokerArchitecture.model_validate(payload)
