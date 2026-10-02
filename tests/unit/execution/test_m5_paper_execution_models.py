"""M5-02 deterministic paper market authority and model tests."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.core.enums import OrderType, Side
from quantos.execution.broker_submission import (
    BrokerAdapterIdentity,
    BrokerSubmissionRequest,
)
from quantos.execution.paper import (
    PaperErrorCode,
    PaperMarketState,
    PaperRandomnessPolicy,
    PaperSimulationError,
)
from quantos.execution.paper_execution_model_artifacts import (
    SCENARIO_NAMES,
    M5PaperExecutionModelArtifactError,
    M5PaperExecutionModelArtifactStore,
    create_m5_paper_execution_model_artifacts,
)
from quantos.execution.paper_execution_models import (
    DeterministicPaperFillModelV2,
    FixedAdverseSlippageSyntheticModel,
    FixedLatencySyntheticModelV2,
    NoSlippageSyntheticModel,
    PaperCommissionModelV2,
    PaperCommissionUnit,
    PaperExecutionModelEngineV2,
    PaperExecutionModelError,
    PaperExecutionModelErrorCode,
    PaperExecutionModelSet,
    PaperExecutionOutcomeV2,
    PaperExecutionPolicyV2,
    PaperExecutionScenarioV2,
    PaperMarketContextSequence,
    PaperMarketContextV2,
    PaperMarketDataAuthority,
    PaperMarketFreshnessPolicy,
    PaperMarketSourceType,
    PaperPriceSourcePolicy,
)

NOW = datetime(2026, 10, 2, 12, tzinfo=timezone.utc)
ZERO_HASH = "0" * 64


@dataclass(frozen=True)
class Stack:
    adapter: BrokerAdapterIdentity
    request: BrokerSubmissionRequest
    freshness: PaperMarketFreshnessPolicy
    authority: PaperMarketDataAuthority
    contexts: tuple[PaperMarketContextV2, ...]
    sequence: PaperMarketContextSequence
    randomness: PaperRandomnessPolicy
    fill: DeterministicPaperFillModelV2
    slippage: NoSlippageSyntheticModel | FixedAdverseSlippageSyntheticModel
    latency: FixedLatencySyntheticModelV2
    commission: PaperCommissionModelV2
    model_set: PaperExecutionModelSet
    policy: PaperExecutionPolicyV2
    scenario: PaperExecutionScenarioV2
    engine: PaperExecutionModelEngineV2


def _request(
    adapter: BrokerAdapterIdentity,
    *,
    side: Side = Side.BUY,
    order_type: OrderType = OrderType.MARKET,
    quantity: Decimal = Decimal("10"),
    limit_price: Decimal | None = None,
) -> BrokerSubmissionRequest:
    return BrokerSubmissionRequest.model_construct(
        submission_request_id=UUID(int=1),
        order_id=UUID(int=2),
        execution_attempt_id=UUID(int=3),
        execution_request_id=UUID(int=4),
        authorization_id=UUID(int=5),
        client_order_id="qos-m5-02-test",
        symbol="AAA",
        side=side,
        order_type=order_type,
        quantity=quantity,
        limit_price=limit_price,
        environment="simulation",
        adapter_identity_hash=adapter.identity_hash,
        submission_policy_hash=ZERO_HASH,
        order_hash=ZERO_HASH,
        created_at=NOW,
        request_hash=ZERO_HASH,
    )


def _stack(
    *,
    source: PaperMarketSourceType = PaperMarketSourceType.SYNTHETIC_QUOTE,
    side: Side = Side.BUY,
    order_type: OrderType = OrderType.MARKET,
    limit_price: Decimal | None = None,
    fractions: tuple[Decimal, ...] = (Decimal("1"),),
    slippage_bps: Decimal = Decimal("0"),
    commission_unit: PaperCommissionUnit = (
        PaperCommissionUnit.ABSOLUTE_CURRENCY_PER_FILL
    ),
    commission_value: Decimal = Decimal("0.25"),
    price_policy: PaperPriceSourcePolicy | None = None,
    market_state: PaperMarketState = PaperMarketState.OPEN,
) -> Stack:
    adapter = BrokerAdapterIdentity.create_paper(
        adapter_id="quantos.paper-broker", version="2.0.0"
    )
    request = _request(
        adapter, side=side, order_type=order_type, limit_price=limit_price
    )
    freshness = PaperMarketFreshnessPolicy.create_testing(
        version="1.0.0", max_age_seconds=300
    )
    authority = PaperMarketDataAuthority.create_testing(
        version="1.0.0",
        source_type=source,
        allowed_instruments=("AAA@XNAS",),
        market_data_schema_identity="paper-market-v2",
        freshness=freshness,
        provenance={"fixture": "unit", "provider_calls": 0},
    )
    contexts = tuple(
        PaperMarketContextV2.create(
            instrument_id="synthetic:AAA:XNAS",
            symbol="AAA",
            exchange="XNAS",
            market_timestamp=NOW + timedelta(seconds=index),
            received_timestamp=NOW + timedelta(seconds=index),
            sequence=index + 1,
            market_state=market_state,
            authority=authority,
            freshness=freshness,
            reference_price=Decimal("100")
            if source is PaperMarketSourceType.SYNTHETIC_REFERENCE_PRICE
            else None,
            bid=Decimal("99")
            if source is PaperMarketSourceType.SYNTHETIC_QUOTE
            else None,
            ask=Decimal("101")
            if source is PaperMarketSourceType.SYNTHETIC_QUOTE
            else None,
            bid_size=Decimal("1000")
            if source is PaperMarketSourceType.SYNTHETIC_QUOTE
            else None,
            ask_size=Decimal("1000")
            if source is PaperMarketSourceType.SYNTHETIC_QUOTE
            else None,
            bar_open=Decimal("100")
            if source is PaperMarketSourceType.SYNTHETIC_BAR
            else None,
            bar_high=Decimal("105")
            if source is PaperMarketSourceType.SYNTHETIC_BAR
            else None,
            bar_low=Decimal("95")
            if source is PaperMarketSourceType.SYNTHETIC_BAR
            else None,
            bar_close=Decimal("102")
            if source is PaperMarketSourceType.SYNTHETIC_BAR
            else None,
            bar_volume=Decimal("10000")
            if source is PaperMarketSourceType.SYNTHETIC_BAR
            else None,
        )
        for index in range(len(fractions))
    )
    sequence = PaperMarketContextSequence.create(contexts)
    randomness = PaperRandomnessPolicy.deterministic(model_version="2.0.0")
    if price_policy is None:
        price_policy = (
            PaperPriceSourcePolicy.CONSERVATIVE_BAR_TOUCH
            if source is PaperMarketSourceType.SYNTHETIC_BAR
            else PaperPriceSourcePolicy.QUOTE_WITH_EXPLICIT_REFERENCE_FALLBACK
        )
    fill = DeterministicPaperFillModelV2(price_source_policy=price_policy)
    slippage: NoSlippageSyntheticModel | FixedAdverseSlippageSyntheticModel
    slippage = (
        NoSlippageSyntheticModel()
        if slippage_bps == 0
        else FixedAdverseSlippageSyntheticModel(bps=slippage_bps)
    )
    latency = FixedLatencySyntheticModelV2(
        submission_ms=10, fill_ms=20, cancellation_ms=30
    )
    commission = PaperCommissionModelV2(unit=commission_unit, value=commission_value)
    model_set = PaperExecutionModelSet.create(
        fill=fill,
        slippage=slippage,
        latency=latency,
        commission=commission,
        randomness=randomness,
        authority=authority,
    )
    policy = PaperExecutionPolicyV2.create_testing(
        version="2.0.0", base_policy_hash=ZERO_HASH, model_set=model_set
    )
    scenario = PaperExecutionScenarioV2.create(
        paper_account_hash=ZERO_HASH,
        venue_identity_hash=ZERO_HASH,
        policy=policy,
        model_set=model_set,
        sequence=sequence,
        randomness=randomness,
        decision_time=contexts[-1].market_timestamp,
        fill_fractions=fractions,
    )
    engine = PaperExecutionModelEngineV2(
        fill_model=fill,
        slippage_model=slippage,
        latency_model=latency,
        commission_model=commission,
        model_set=model_set,
    )
    return Stack(
        adapter,
        request,
        freshness,
        authority,
        contexts,
        sequence,
        randomness,
        fill,
        slippage,
        latency,
        commission,
        model_set,
        policy,
        scenario,
        engine,
    )


def _evaluate(
    stack: Stack, *, index: int = 0, remaining: Decimal = Decimal("10")
) -> PaperExecutionOutcomeV2:
    return stack.engine.evaluate(
        request=stack.request,
        broker_order_id="paper-order-m5-02",
        adapter=stack.adapter,
        context=stack.contexts[index],
        freshness=stack.freshness,
        authority=stack.authority,
        policy=stack.policy,
        scenario=stack.scenario,
        sequence=stack.sequence,
        remaining_quantity=remaining,
        fill_sequence=index + 1,
    )


@pytest.mark.parametrize(
    "side,expected", [(Side.BUY, Decimal("101")), (Side.SELL, Decimal("99"))]
)
def test_market_quote_uses_adverse_side(side: Side, expected: Decimal) -> None:
    result = _evaluate(_stack(side=side))
    assert result.fill is not None
    assert result.fill.fill_price == expected
    assert result.provenance.market_field_used == ("ask" if side is Side.BUY else "bid")


def test_reference_price_requires_explicit_fallback() -> None:
    allowed = _stack(source=PaperMarketSourceType.SYNTHETIC_REFERENCE_PRICE)
    assert _evaluate(allowed).fill is not None
    blocked = _stack(
        source=PaperMarketSourceType.SYNTHETIC_REFERENCE_PRICE,
        price_policy=PaperPriceSourcePolicy.QUOTE_REQUIRED,
    )
    with pytest.raises(PaperExecutionModelError) as caught:
        _evaluate(blocked)
    assert caught.value.code is PaperExecutionModelErrorCode.PAPER_QUOTE_INVALID


@pytest.mark.parametrize(
    "side,limit_price,eligible",
    [
        (Side.BUY, Decimal("101"), True),
        (Side.BUY, Decimal("100"), False),
        (Side.SELL, Decimal("99"), True),
        (Side.SELL, Decimal("100"), False),
    ],
)
def test_limit_quote_eligibility(
    side: Side, limit_price: Decimal, eligible: bool
) -> None:
    result = _evaluate(
        _stack(side=side, order_type=OrderType.LIMIT, limit_price=limit_price)
    )
    assert result.eligible is eligible
    assert (result.fill is not None) is eligible


def test_bar_touch_is_conservative_and_never_invents_fill() -> None:
    result = _evaluate(
        _stack(
            source=PaperMarketSourceType.SYNTHETIC_BAR,
            order_type=OrderType.LIMIT,
            limit_price=Decimal("100"),
        )
    )
    assert not result.eligible
    assert result.reason_code == "POTENTIALLY_EXECUTABLE_NO_FILL"


def test_adverse_slippage_commission_latency_and_limit_protection() -> None:
    stack = _stack(
        slippage_bps=Decimal("10"),
        commission_unit=PaperCommissionUnit.PROPORTIONAL_NOTIONAL_RATE,
        commission_value=Decimal("0.001"),
    )
    result = _evaluate(stack)
    assert result.fill is not None
    assert result.fill.fill_price == Decimal("101.101")
    assert result.fill.commission == Decimal("1.011010")
    assert result.fill.fill_timestamp == NOW + timedelta(milliseconds=30)
    limited = _stack(
        order_type=OrderType.LIMIT,
        limit_price=Decimal("101"),
        slippage_bps=Decimal("10"),
    )
    with pytest.raises(PaperExecutionModelError) as caught:
        _evaluate(limited)
    assert caught.value.code is PaperExecutionModelErrorCode.PAPER_LIMIT_PRICE_VIOLATION


def test_partial_multi_context_and_exact_replay() -> None:
    stack = _stack(fractions=(Decimal("0.3"), Decimal("0.4"), Decimal("0.3")))
    first = _evaluate(stack, index=0, remaining=Decimal("10"))
    second = _evaluate(stack, index=1, remaining=Decimal("7"))
    third = _evaluate(stack, index=2, remaining=Decimal("3"))
    replay = _evaluate(stack, index=0, remaining=Decimal("10"))
    assert [
        item.fill.fill_quantity for item in (first, second, third) if item.fill
    ] == [Decimal("3"), Decimal("4"), Decimal("3")]
    assert replay == first
    assert (
        len({item.fill.broker_fill_id for item in (first, second, third) if item.fill})
        == 3
    )


def test_freshness_future_sequence_and_authority_fail_closed() -> None:
    stale = _stack()
    stale_scenario = PaperExecutionScenarioV2.create(
        paper_account_hash=ZERO_HASH,
        venue_identity_hash=ZERO_HASH,
        policy=stale.policy,
        model_set=stale.model_set,
        sequence=stale.sequence,
        randomness=stale.randomness,
        decision_time=NOW + timedelta(seconds=301),
        fill_fractions=(Decimal("1"),),
    )
    with pytest.raises(PaperExecutionModelError) as caught:
        stale.engine.evaluate(
            request=stale.request,
            broker_order_id="paper-order-m5-02",
            adapter=stale.adapter,
            context=stale.contexts[0],
            freshness=stale.freshness,
            authority=stale.authority,
            policy=stale.policy,
            scenario=stale_scenario,
            sequence=stale.sequence,
            remaining_quantity=Decimal("10"),
            fill_sequence=1,
        )
    assert caught.value.code is PaperExecutionModelErrorCode.PAPER_MARKET_CONTEXT_STALE
    with pytest.raises(ValidationError, match="PAPER_CONTEXT_SEQUENCE_INVALID"):
        PaperMarketContextSequence.create((stale.contexts[0], stale.contexts[0]))


def test_quote_bar_and_time_validation() -> None:
    base = _stack()
    with pytest.raises(ValidationError, match="PAPER_QUOTE_INVALID"):
        PaperMarketContextV2.create(
            instrument_id="synthetic:AAA:XNAS",
            symbol="AAA",
            exchange="XNAS",
            market_timestamp=NOW,
            received_timestamp=NOW,
            sequence=1,
            market_state=PaperMarketState.OPEN,
            authority=base.authority,
            freshness=base.freshness,
            bid=Decimal("102"),
            ask=Decimal("101"),
        )
    bar = _stack(source=PaperMarketSourceType.SYNTHETIC_BAR)
    with pytest.raises(ValidationError, match="PAPER_BAR_INVALID"):
        PaperMarketContextV2.create(
            instrument_id="synthetic:AAA:XNAS",
            symbol="AAA",
            exchange="XNAS",
            market_timestamp=NOW,
            received_timestamp=NOW,
            sequence=1,
            market_state=PaperMarketState.OPEN,
            authority=bar.authority,
            freshness=bar.freshness,
            bar_open=Decimal("100"),
            bar_high=Decimal("99"),
            bar_low=Decimal("95"),
            bar_close=Decimal("101"),
            bar_volume=Decimal("1"),
        )


def test_model_and_context_changes_change_identity() -> None:
    base = _stack()
    changed = _stack(slippage_bps=Decimal("1"))
    seeded = PaperRandomnessPolicy.seeded(
        seed=7, model_version="2.0.0", scenario_identity="m5-02"
    )
    assert base.model_set.model_set_hash != changed.model_set.model_set_hash
    assert base.randomness.randomness_hash != seeded.randomness_hash
    multi = _stack(fractions=(Decimal("0.5"), Decimal("0.5")))
    assert base.contexts[0].context_hash != multi.contexts[1].context_hash


def test_artifacts_have_48_scenarios_reload_and_tamper_fail_closed(
    tmp_path: Path,
) -> None:
    values = create_m5_paper_execution_model_artifacts()
    assert len(SCENARIO_NAMES) == 48
    assert values[2].state == "M5_PAPER_EXECUTION_MODELS_READY"
    assert values[2].handoff == "READY_FOR_M5_PAPER_VENUE_STATE_AND_SESSION"
    store = M5PaperExecutionModelArtifactStore(tmp_path)
    store.write_all(values)
    assert store.load_all() == values
    path = store.paths()[2]
    path.write_text(path.read_text().replace('"PASS"', '"FAIL"', 1))
    with pytest.raises(M5PaperExecutionModelArtifactError):
        store.load_all()


@pytest.mark.parametrize(
    "bid,ask", [(Decimal("0"), Decimal("1")), (Decimal("1"), Decimal("0"))]
)
def test_zero_quote_price_fails_with_quote_taxonomy(bid: Decimal, ask: Decimal) -> None:
    base = _stack()
    with pytest.raises(ValidationError, match="PAPER_QUOTE_INVALID"):
        PaperMarketContextV2.create(
            instrument_id="synthetic:AAA:XNAS",
            symbol="AAA",
            exchange="XNAS",
            market_timestamp=NOW,
            received_timestamp=NOW,
            sequence=1,
            market_state=PaperMarketState.OPEN,
            authority=base.authority,
            freshness=base.freshness,
            bid=bid,
            ask=ask,
        )


@pytest.mark.parametrize(
    "state,code",
    [
        (PaperMarketState.CLOSED, PaperErrorCode.PAPER_MARKET_CLOSED),
        (PaperMarketState.HALTED, PaperErrorCode.PAPER_MARKET_HALTED),
    ],
)
def test_closed_and_halted_never_fill(
    state: PaperMarketState, code: PaperErrorCode
) -> None:
    with pytest.raises(PaperSimulationError) as caught:
        _evaluate(_stack(market_state=state))
    assert caught.value.code is code


def test_later_context_does_not_control_current_fill_and_is_future_blocked() -> None:
    stack = _stack(fractions=(Decimal("0.5"), Decimal("0.5")))
    scenario = PaperExecutionScenarioV2.create(
        paper_account_hash=ZERO_HASH,
        venue_identity_hash=ZERO_HASH,
        policy=stack.policy,
        model_set=stack.model_set,
        sequence=stack.sequence,
        randomness=stack.randomness,
        decision_time=stack.contexts[0].market_timestamp,
        fill_fractions=(Decimal("0.5"), Decimal("0.5")),
    )
    first = stack.engine.evaluate(
        request=stack.request,
        broker_order_id="paper-order-m5-02",
        adapter=stack.adapter,
        context=stack.contexts[0],
        freshness=stack.freshness,
        authority=stack.authority,
        policy=stack.policy,
        scenario=scenario,
        sequence=stack.sequence,
        remaining_quantity=Decimal("10"),
        fill_sequence=1,
    )
    assert first.fill is not None and first.fill.fill_quantity == Decimal("5")
    with pytest.raises(PaperExecutionModelError) as caught:
        stack.engine.evaluate(
            request=stack.request,
            broker_order_id="paper-order-m5-02",
            adapter=stack.adapter,
            context=stack.contexts[1],
            freshness=stack.freshness,
            authority=stack.authority,
            policy=stack.policy,
            scenario=scenario,
            sequence=stack.sequence,
            remaining_quantity=Decimal("5"),
            fill_sequence=2,
        )
    assert (
        caught.value.code
        is PaperExecutionModelErrorCode.PAPER_MARKET_CONTEXT_FROM_FUTURE
    )


def test_invalid_economic_models_fail_closed() -> None:
    with pytest.raises(PaperExecutionModelError) as caught:
        PaperCommissionModelV2(
            unit=PaperCommissionUnit.ABSOLUTE_CURRENCY_PER_FILL,
            value=Decimal("-0.01"),
        )
    assert caught.value.code is PaperExecutionModelErrorCode.PAPER_COMMISSION_INVALID
    slippage = FixedAdverseSlippageSyntheticModel(bps=Decimal("20000"))
    with pytest.raises(PaperExecutionModelError) as caught:
        slippage.apply(side=Side.SELL, raw_price=Decimal("10"))
    assert (
        caught.value.code is PaperExecutionModelErrorCode.PAPER_EXECUTION_PRICE_INVALID
    )


def test_explicit_latency_and_context_price_change_are_auditable() -> None:
    stack = _stack(fractions=(Decimal("0.5"), Decimal("0.5")))
    assert stack.latency.accepted_at(NOW) == NOW + timedelta(milliseconds=10)
    assert stack.latency.cancellation_at(NOW) == NOW + timedelta(milliseconds=30)
    assert stack.contexts[0].context_hash != stack.contexts[1].context_hash
    first = _evaluate(stack, index=0, remaining=Decimal("10"))
    second = _evaluate(stack, index=1, remaining=Decimal("10"))
    assert first.outcome_hash != second.outcome_hash
