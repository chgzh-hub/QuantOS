"""M3-04 accounting/valuation RiskContext and core rule-engine tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid5

import pytest

from quantos.core.enums import (
    OrderIntentType,
    OrderType,
    PositionSide,
    RiskDecisionType,
    Side,
)
from quantos.core.models import OrderIntent, Position
from quantos.portfolio import (
    AccountingInstrumentIdentity,
    AccountingPosition,
    PortfolioAccountingState,
    PortfolioMarketContext,
    PortfolioMarketMark,
    PortfolioValuation,
    PortfolioValuationEngine,
    m3_testing_accounting_policy,
    m3_testing_valuation_policy,
)
from quantos.risk import RiskModificationProposal, RiskRuleCategory, RiskRuleIdentity
from quantos.risk.enums import KillSwitch, RiskReasonCode
from quantos.risk.integration import (
    CoreRiskAuditRecord,
    CoreRiskEngine,
    CoreRiskEvaluation,
    CoreRiskRule,
    CoreRiskRuleResult,
    InMemoryRiskAuditBundleRepository,
    IntegratedRiskContext,
    IntegratedRiskPolicy,
    IntentStalenessStatus,
    RiskAuditBundle,
    RiskContextBuilder,
    RiskContextBuildError,
    RiskIntegrationErrorCode,
    RiskOperationalState,
    aggregate_core_rule_results,
    integrated_initial_rules,
)
from quantos.risk.integration_artifacts import (
    CoreRiskArtifactError,
    M3CoreRiskArtifactStore,
    M3CoreRiskRuleEngineEvaluation,
    M3RiskAuditPersistenceBoundary,
    M3RiskContextIntegrationArchitecture,
    zero_core_risk_side_effect_audit,
)
from quantos.risk.integration_synthetic import (
    SYNTHETIC_CORE_RISK_FIXTURE_REGISTRY,
    run_synthetic_core_risk_fixture_registry,
)
from quantos.risk.models import RiskTraceability

NOW = datetime(2026, 9, 28, 13, tzinfo=timezone.utc)
NAMESPACE = UUID("00000000-0000-0000-0000-000000003004")
PORTFOLIO_ID = uuid5(NAMESPACE, "portfolio")
INSTRUMENT_ID = uuid5(NAMESPACE, "AAA:XNYS")
CORRELATION_ID = uuid5(NAMESPACE, "correlation")


def integrated_policy(
    *,
    commission: str = "0",
    max_age: str | None = None,
    version: str = "1.0.0",
    rules: tuple[CoreRiskRule, ...] | None = None,
) -> IntegratedRiskPolicy:
    selected = rules or integrated_initial_rules()
    return IntegratedRiskPolicy.create_testing(
        version=version,
        name="M3-04 synthetic testing policy",
        rule_registry=tuple(item.identity for item in selected),
        created_at=NOW,
        estimated_commission=Decimal(commission),
        max_intent_age_seconds=None if max_age is None else Decimal(max_age),
    )


def accounting_state(
    *,
    cash: str = "1000",
    quantity: str = "0",
    average: str = "100",
    side: PositionSide = PositionSide.LONG,
) -> PortfolioAccountingState:
    policy = m3_testing_accounting_policy()
    quantity_value = Decimal(quantity)
    positions: tuple[AccountingPosition, ...] = ()
    if quantity_value != 0:
        positions = (
            AccountingPosition(
                instrument=AccountingInstrumentIdentity(
                    instrument_id=INSTRUMENT_ID,
                    symbol="AAA",
                    exchange="XNYS",
                    currency="USD",
                ),
                position=Position(
                    symbol="AAA",
                    quantity=quantity_value,
                    average_price=Decimal(average),
                    market_price=Decimal(average),
                    unrealized_pnl=Decimal("0"),
                    realized_pnl=Decimal("0"),
                    position_side=side,
                ),
            ),
        )
    return PortfolioAccountingState.create_initial(
        portfolio_id=PORTFOLIO_ID,
        base_currency="USD",
        cash=Decimal(cash),
        accounting_timestamp=NOW,
        policy=policy,
        positions=positions,
    )


def market_context(*, price: str = "100", marks: bool = True) -> PortfolioMarketContext:
    values: tuple[PortfolioMarketMark, ...] = ()
    if marks:
        values = (
            PortfolioMarketMark.create(
                instrument_id=INSTRUMENT_ID,
                symbol="AAA",
                exchange="XNYS",
                currency="USD",
                price=Decimal(price),
                timestamp=NOW,
                source_identity="m3-04-synthetic-approved-mark",
            ),
        )
    return PortfolioMarketContext.create(marks=values)


def valuation_for(
    state: PortfolioAccountingState,
    *,
    market: PortfolioMarketContext | None = None,
) -> PortfolioValuation:
    selected = market or market_context()
    return PortfolioValuationEngine().value(
        snapshot=state.to_portfolio_snapshot(),
        cash=state.cash_balance(),
        market_context=selected,
        policy=m3_testing_valuation_policy(),
        valuation_timestamp=NOW,
    )


def intent(
    *,
    name: str = "intent",
    intent_type: OrderIntentType = OrderIntentType.TARGET_PERCENT,
    side: Side = Side.BUY,
    value: str = "0.5",
    created_at: datetime = NOW,
) -> OrderIntent:
    values: dict[str, object] = {
        "order_intent_id": uuid5(NAMESPACE, name),
        "strategy_id": "m3-04-synthetic",
        "symbol": "AAA",
        "side": side,
        "order_type": OrderType.MARKET,
        "intent_type": intent_type,
        "created_at": created_at,
    }
    field = {
        OrderIntentType.QUANTITY: "quantity",
        OrderIntentType.TARGET_POSITION: "target_quantity",
        OrderIntentType.TARGET_PERCENT: "target_percent",
    }[intent_type]
    values[field] = Decimal(value)
    return OrderIntent.model_validate(values)


def build_context(
    source: OrderIntent,
    state: PortfolioAccountingState,
    *,
    valuation: PortfolioValuation | None = None,
    market: PortfolioMarketContext | None = None,
    policy: IntegratedRiskPolicy | None = None,
    operational: RiskOperationalState | None = None,
    evaluation_timestamp: datetime = NOW,
    correlation_id: UUID = CORRELATION_ID,
) -> IntegratedRiskContext:
    selected_market = market or market_context()
    selected_valuation = valuation or valuation_for(state, market=selected_market)
    return RiskContextBuilder().build(
        intent=source,
        accounting_state=state,
        valuation=selected_valuation,
        market_context=selected_market,
        policy=policy or integrated_policy(),
        operational_state=operational or RiskOperationalState.create(),
        evaluation_timestamp=evaluation_timestamp,
        traceability=RiskTraceability(
            correlation_id=correlation_id,
            strategy_id=source.strategy_id,
            strategy_version="synthetic-1.0.0",
        ),
    )


def evaluate(
    context: IntegratedRiskContext,
    rules: tuple[CoreRiskRule, ...] | None = None,
) -> CoreRiskEvaluation:
    selected = rules or integrated_initial_rules()
    return CoreRiskEngine(selected).evaluate(context)


@pytest.mark.parametrize(
    ("target", "expected_target", "expected_delta"),
    [("0.8", "8", "3"), ("0.2", "2", "-3"), ("0", "0", "-5")],
)
def test_target_percent_normalization_uses_equity_mark_and_accounting_quantity(
    target: str, expected_target: str, expected_delta: str
) -> None:
    state = accounting_state(cash="500", quantity="5")
    context = build_context(intent(value=target), state)
    facts = context.projected_facts
    assert facts.target_quantity == Decimal(expected_target)
    assert facts.quantity_delta == Decimal(expected_delta)
    assert facts.approved_mark == Decimal("100")


@pytest.mark.parametrize(
    ("intent_type", "side", "value", "expected_target"),
    [
        (OrderIntentType.QUANTITY, Side.BUY, "2", "7"),
        (OrderIntentType.QUANTITY, Side.SELL, "2", "3"),
        (OrderIntentType.TARGET_POSITION, Side.SELL, "3", "3"),
    ],
)
def test_quantity_and_target_position_integration(
    intent_type: OrderIntentType, side: Side, value: str, expected_target: str
) -> None:
    state = accounting_state(cash="500", quantity="5")
    context = build_context(
        intent(intent_type=intent_type, side=side, value=value), state
    )
    assert context.projected_facts.target_quantity == Decimal(expected_target)


def test_projected_facts_are_exact_and_do_not_apply_accounting_trade() -> None:
    state = accounting_state(cash="500", quantity="5")
    original_hash = state.state_hash
    context = build_context(
        intent(intent_type=OrderIntentType.TARGET_POSITION, value="7"),
        state,
        policy=integrated_policy(commission="1"),
    )
    facts = context.projected_facts
    assert facts.projected_cash_delta == Decimal("-201")
    assert facts.projected_cash == Decimal("299")
    assert facts.projected_market_value == Decimal("700")
    assert facts.projected_equity == Decimal("999")
    assert state.state_hash == original_hash
    assert state.sequence == 0


@pytest.mark.parametrize(
    ("target", "expected"),
    [("5", RiskDecisionType.PASS), ("0", RiskDecisionType.PASS)],
)
def test_long_only_allows_reduce_and_close(
    target: str, expected: RiskDecisionType
) -> None:
    state = accounting_state(cash="500", quantity="10")
    context = build_context(
        intent(intent_type=OrderIntentType.TARGET_POSITION, value=target), state
    )
    assert evaluate(context).final_decision.decision is expected


@pytest.mark.parametrize(
    ("current", "side", "sell", "reason"),
    [
        ("10", PositionSide.LONG, "15", RiskReasonCode.SHORT_NOT_ALLOWED),
        ("0", PositionSide.LONG, "1", RiskReasonCode.SHORT_NOT_ALLOWED),
    ],
)
def test_long_only_blocks_crossing_or_opening_short(
    current: str, side: PositionSide, sell: str, reason: RiskReasonCode
) -> None:
    state = accounting_state(cash="500", quantity=current, side=side)
    context = build_context(
        intent(
            intent_type=OrderIntentType.QUANTITY,
            side=Side.SELL,
            value=sell,
        ),
        state,
    )
    evaluation = evaluate(context)
    assert evaluation.final_decision.decision is RiskDecisionType.REJECT
    assert evaluation.final_decision.reason == reason.value


def test_cash_sufficiency_and_commission_aware_failure() -> None:
    enough = build_context(
        intent(intent_type=OrderIntentType.TARGET_POSITION, value="1"),
        accounting_state(cash="101"),
        policy=integrated_policy(commission="1"),
    )
    assert evaluate(enough).final_decision.decision is RiskDecisionType.PASS
    no_notional = build_context(
        intent(intent_type=OrderIntentType.TARGET_POSITION, value="1"),
        accounting_state(cash="99"),
    )
    assert evaluate(no_notional).final_decision.reason == "CASH_INSUFFICIENT"
    no_fee = build_context(
        intent(intent_type=OrderIntentType.TARGET_POSITION, value="1"),
        accounting_state(cash="100"),
        policy=integrated_policy(commission="1"),
    )
    assert evaluate(no_fee).final_decision.reason == "CASH_INSUFFICIENT"


def test_exact_repeat_is_same_evaluation_and_changed_context_is_not_reused() -> None:
    state = accounting_state()
    source = intent()
    context = build_context(source, state)
    engine = CoreRiskEngine(integrated_initial_rules())
    first = engine.evaluate(context)
    second = engine.evaluate(context)
    assert first is second
    assert engine.evaluation_count == 1

    changed = build_context(
        source,
        state,
        operational=RiskOperationalState.create(
            active_kill_switches=(KillSwitch.STOP_NEW_ORDERS,)
        ),
    )
    conflict = engine.evaluate(changed)
    assert conflict.final_decision.reason == RiskReasonCode.IDEMPOTENCY_CONFLICT.value
    assert conflict.evaluation_hash != first.evaluation_hash


def test_policy_valuation_operational_and_time_change_identity() -> None:
    source = intent()
    state = accounting_state()
    base = build_context(source, state)
    changed_state = accounting_state(cash="2000")
    policy_context = build_context(
        source, state, policy=integrated_policy(version="2.0.0")
    )
    valuation_context = build_context(source, changed_state)
    operational_context = build_context(
        source,
        state,
        operational=RiskOperationalState.create(
            active_kill_switches=(KillSwitch.STOP_NEW_ORDERS,)
        ),
    )
    time_context = build_context(
        source, state, evaluation_timestamp=NOW + timedelta(seconds=1)
    )
    contexts = (
        base,
        policy_context,
        valuation_context,
        operational_context,
        time_context,
    )
    assert len({item.identity.idempotency_key for item in contexts}) == 5
    engine = CoreRiskEngine(integrated_initial_rules())
    assert engine.evaluate(base).final_decision.decision is RiskDecisionType.PASS
    for changed in contexts[1:]:
        result = engine.evaluate(changed)
        assert result.final_decision.reason == (
            RiskReasonCode.IDEMPOTENCY_CONFLICT.value
        )


def test_business_duplicate_is_distinct_from_technical_repeat() -> None:
    source = intent()
    context = build_context(
        source,
        accounting_state(),
        operational=RiskOperationalState.create(
            duplicate_business_intent_ids=(source.order_intent_id,)
        ),
    )
    assert evaluate(context).final_decision.reason == RiskReasonCode.DUPLICATE_INTENT


def test_staleness_is_explicit_policy_driven_and_timestamp_bound() -> None:
    source = intent(created_at=NOW)
    state = accounting_state()
    unspecified = build_context(source, state)
    assert unspecified.staleness_status is IntentStalenessStatus.POLICY_UNSPECIFIED
    unspecified_result = evaluate(unspecified).ordered_rule_results[-1]
    assert (
        unspecified_result.reason_code
        is RiskIntegrationErrorCode.STALE_POLICY_UNSPECIFIED
    )
    fresh = build_context(
        source,
        state,
        policy=integrated_policy(max_age="60"),
        evaluation_timestamp=NOW + timedelta(seconds=60),
    )
    stale = build_context(
        source,
        state,
        policy=integrated_policy(max_age="60"),
        evaluation_timestamp=NOW + timedelta(seconds=61),
    )
    assert fresh.staleness_status is IntentStalenessStatus.FRESH
    assert stale.staleness_status is IntentStalenessStatus.STALE
    assert evaluate(stale).final_decision.reason == RiskReasonCode.STALE_INTENT
    assert fresh.identity.idempotency_key != stale.identity.idempotency_key


def test_evaluation_time_before_intent_fails_safe() -> None:
    with pytest.raises(RiskContextBuildError) as caught:
        build_context(
            intent(created_at=NOW),
            accounting_state(),
            evaluation_timestamp=NOW - timedelta(seconds=1),
        )
    assert caught.value.code is RiskIntegrationErrorCode.EVALUATION_TIME_BEFORE_INTENT


def test_stop_new_orders_blocks_even_close_without_unregistered_exception() -> None:
    state = accounting_state(cash="0", quantity="5")
    context = build_context(
        intent(intent_type=OrderIntentType.TARGET_POSITION, value="0"),
        state,
        operational=RiskOperationalState.create(
            active_kill_switches=(KillSwitch.STOP_NEW_ORDERS,)
        ),
    )
    assert evaluate(context).final_decision.reason == RiskReasonCode.KILL_SWITCH_ACTIVE


def test_missing_mark_zero_and_negative_equity_fail_safe() -> None:
    empty_market = market_context(marks=False)
    zero_state = accounting_state(cash="0")
    zero_value = valuation_for(zero_state, market=empty_market)
    with pytest.raises(RiskContextBuildError) as missing:
        build_context(
            intent(),
            zero_state,
            valuation=zero_value,
            market=empty_market,
        )
    assert missing.value.code is RiskIntegrationErrorCode.MISSING_MARK

    with pytest.raises(RiskContextBuildError) as zero:
        build_context(intent(), zero_state)
    assert zero.value.code is RiskIntegrationErrorCode.INVALID_EQUITY_FOR_TARGET_PERCENT

    negative_state = accounting_state(cash="0", quantity="-1", side=PositionSide.SHORT)
    negative_value = valuation_for(negative_state)
    assert negative_value.equity == Decimal("-100")
    with pytest.raises(RiskContextBuildError) as negative:
        build_context(intent(), negative_state, valuation=negative_value)
    assert (
        negative.value.code
        is RiskIntegrationErrorCode.INVALID_EQUITY_FOR_TARGET_PERCENT
    )


def test_context_and_policy_mismatch_fail_safe() -> None:
    left = accounting_state(cash="1000")
    right = accounting_state(cash="2000")
    with pytest.raises(RiskContextBuildError) as mismatch:
        build_context(intent(), left, valuation=valuation_for(right))
    assert (
        mismatch.value.code is RiskIntegrationErrorCode.RISK_CONTEXT_IDENTITY_MISMATCH
    )
    valid = integrated_policy()
    tampered = valid.model_copy(update={"policy_hash": "f" * 64})
    with pytest.raises(RiskContextBuildError) as policy_error:
        build_context(intent(), left, policy=tampered)
    assert policy_error.value.code is RiskIntegrationErrorCode.POLICY_AUTHORITY_MISMATCH


class ModificationRule(CoreRiskRule):
    def __init__(self, rule_id: str, target: str) -> None:
        self._identity = RiskRuleIdentity(
            rule_id=rule_id,
            rule_version="1.0.0",
            name=rule_id,
            category=RiskRuleCategory.POSITION_EXPOSURE,
        )
        self._target = Decimal(target)

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(self, context: IntegratedRiskContext) -> CoreRiskRuleResult:
        return CoreRiskRuleResult(
            rule=self.identity,
            outcome=RiskDecisionType.MODIFY,
            reason_code=RiskReasonCode.MODIFY,
            safe_reason="Synthetic compatible modification.",
            modification=RiskModificationProposal(modified_target_percent=self._target),
        )


class ExplodingRule(CoreRiskRule):
    _identity = RiskRuleIdentity(
        rule_id="exploding",
        rule_version="1.0.0",
        name="Exploding",
        category=RiskRuleCategory.OPERATIONAL,
    )

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(self, context: IntegratedRiskContext) -> CoreRiskRuleResult:
        raise RuntimeError("sensitive-payload-must-not-appear")


def test_modify_merge_conflict_and_rule_exception_safety() -> None:
    first = ModificationRule("modify-one", "0.5")
    same = ModificationRule("modify-same", "0.5")
    conflict = ModificationRule("modify-conflict", "0.4")
    source = intent()
    state = accounting_state()
    compatible_policy = integrated_policy(rules=(first, same))
    compatible_context = build_context(source, state, policy=compatible_policy)
    modified = CoreRiskEngine((first, same)).evaluate(compatible_context)
    assert modified.final_decision.decision is RiskDecisionType.MODIFY
    assert modified.final_decision.modified_target_percent == Decimal("0.5")

    conflict_policy = integrated_policy(rules=(first, conflict))
    conflict_context = build_context(
        source,
        state,
        policy=conflict_policy,
        correlation_id=uuid5(NAMESPACE, "conflict"),
    )
    rejected = CoreRiskEngine((first, conflict)).evaluate(conflict_context)
    assert rejected.final_decision.reason == RiskReasonCode.MODIFICATION_CONFLICT

    exploding = ExplodingRule()
    error_context = build_context(
        source,
        state,
        policy=integrated_policy(rules=(exploding,)),
        correlation_id=uuid5(NAMESPACE, "error"),
    )
    failed = CoreRiskEngine((exploding,)).evaluate(error_context)
    result = failed.ordered_rule_results[0]
    assert result.reason_code is RiskReasonCode.RULE_EXCEPTION
    assert result.exception_type == "RuntimeError"
    assert result.sanitized_error_fingerprint is not None
    assert "must-not-appear" not in result.model_dump_json()


def test_aggregation_precedence_is_reject_modify_pass() -> None:
    identity = RiskRuleIdentity(
        rule_id="fixture",
        rule_version="1.0.0",
        name="Fixture",
        category=RiskRuleCategory.ORDER,
    )
    reject = CoreRiskRuleResult(
        rule=identity,
        outcome=RiskDecisionType.REJECT,
        reason_code=RiskReasonCode.KILL_SWITCH_ACTIVE,
        safe_reason="reject",
    )
    modify = CoreRiskRuleResult(
        rule=identity.model_copy(update={"rule_id": "modify"}),
        outcome=RiskDecisionType.MODIFY,
        reason_code=RiskReasonCode.MODIFY,
        safe_reason="modify",
        modification=RiskModificationProposal(modified_target_percent=Decimal("0.5")),
    )
    result = aggregate_core_rule_results((modify, reject))
    assert result == (
        RiskDecisionType.REJECT,
        RiskReasonCode.KILL_SWITCH_ACTIVE,
        None,
    )


def test_audit_record_and_in_memory_boundary_are_deterministic_not_ledger() -> None:
    context = build_context(intent(), accounting_state())
    evaluation = evaluate(context)
    audit = CoreRiskAuditRecord.create(context=context, evaluation=evaluation)
    assert audit == CoreRiskAuditRecord.create(context=context, evaluation=evaluation)
    assert audit.accounting_state_hash == context.accounting_state_hash
    assert audit.portfolio_valuation_hash == context.portfolio_valuation_hash
    assert audit.ordered_rule_identities == tuple(
        item.rule.rule_id for item in evaluation.ordered_rule_results
    )
    bundle = RiskAuditBundle(evaluation=evaluation, audit_record=audit)
    repository = InMemoryRiskAuditBundleRepository()
    assert repository.persist(bundle) == bundle
    assert repository.persist(bundle) == bundle
    assert repository.get(evaluation.evaluation_id) == bundle


def test_end_to_end_is_deterministic_and_stops_at_risk_decision() -> None:
    state = accounting_state(cash="500", quantity="5")
    value = valuation_for(state)
    source = intent(value="0.8")
    context = build_context(source, state, valuation=value)
    left = evaluate(context)
    right = evaluate(context)
    assert left == right
    assert left.final_decision.decision is RiskDecisionType.PASS
    assert left.final_decision.reason == RiskReasonCode.PASS
    audit = CoreRiskAuditRecord.create(context=context, evaluation=left)
    assert (
        len(context.context_hash)
        == len(left.evaluation_hash)
        == len(audit.audit_hash)
        == 64
    )


def test_fixed_synthetic_registry_covers_required_outcomes() -> None:
    outcomes = run_synthetic_core_risk_fixture_registry()
    assert tuple(item.fixture for item in outcomes) == (
        SYNTHETIC_CORE_RISK_FIXTURE_REGISTRY
    )
    assert {item.status for item in outcomes} == {
        "PASS",
        "MODIFY",
        "REJECT",
        "EXPECTED_FAIL_SAFE",
    }


def test_governance_artifacts_are_deterministic_and_safe() -> None:
    architecture = M3RiskContextIntegrationArchitecture.create()
    evaluation = M3CoreRiskRuleEngineEvaluation.create(architecture)
    boundary = M3RiskAuditPersistenceBoundary.create(architecture, evaluation)
    assert architecture == M3RiskContextIntegrationArchitecture.create()
    assert evaluation.state == "M3_CORE_RISK_ENGINE_READY"
    assert evaluation.zero_side_effect_audit == zero_core_risk_side_effect_audit()
    assert boundary.persistent_audit_ledger_ready is False
    assert boundary.database_migration == "NONE"


def test_governance_store_is_append_only_and_reloads(tmp_path: Path) -> None:
    architecture = M3RiskContextIntegrationArchitecture.create()
    evaluation = M3CoreRiskRuleEngineEvaluation.create(architecture)
    boundary = M3RiskAuditPersistenceBoundary.create(architecture, evaluation)
    store = M3CoreRiskArtifactStore(tmp_path / "m3-04")
    store.write_architecture(architecture)
    store.write_evaluation(evaluation)
    store.write_boundary(boundary)
    store.write_boundary(boundary)
    assert store.load_architecture() == architecture
    assert store.load_evaluation() == evaluation
    assert store.load_boundary() == boundary
    assert store.is_complete()


def test_governance_store_tamper_fails_closed(tmp_path: Path) -> None:
    architecture = M3RiskContextIntegrationArchitecture.create()
    store = M3CoreRiskArtifactStore(tmp_path / "m3-04")
    path = store.write_architecture(architecture)
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(CoreRiskArtifactError, match="integrity validation"):
        store.load_architecture()
