"""M3-01 Portfolio/Risk architecture and policy foundation tests."""

from __future__ import annotations

import inspect
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.core.enums import (
    OrderIntentType,
    OrderType,
    PositionSide,
    RiskDecisionType,
    Side,
)
from quantos.core.models import OrderIntent, PortfolioSnapshot, Position
from quantos.portfolio import (
    PortfolioMathError,
    gross_exposure,
    market_value,
    net_exposure,
    portfolio_equity,
    position_weight,
    value_portfolio,
)
from quantos.research.exceptions import ResearchProtocolError
from quantos.risk import (
    ApprovedMarketContext,
    IntentNormalizationError,
    IntentNormalizationService,
    KillSwitch,
    M3PortfolioRiskArchitectureDecision,
    M3PortfolioRiskFoundationStore,
    M3RiskAuditFoundation,
    M3RiskPolicyFoundation,
    RiskAuditRecord,
    RiskContext,
    RiskEngine,
    RiskModificationProposal,
    RiskPolicy,
    RiskPolicyConstraints,
    RiskReasonCode,
    RiskRule,
    RiskRuleCategory,
    RiskRuleIdentity,
    RiskRuleResult,
    RiskTraceability,
    aggregate_rule_results,
    initial_rules,
    m3_testing_policy,
    traceability_gap_registry,
)

UTC = timezone.utc
NOW = datetime(2026, 9, 27, tzinfo=UTC)
INTENT_ID = UUID("00000000-0000-0000-0000-000000000001")
PORTFOLIO_ID = UUID("00000000-0000-0000-0000-000000000002")
CORRELATION_ID = UUID("00000000-0000-0000-0000-000000000003")


def cash_portfolio(cash: str = "1000") -> PortfolioSnapshot:
    amount = Decimal(cash)
    return PortfolioSnapshot(
        portfolio_id=PORTFOLIO_ID,
        timestamp=NOW,
        cash=amount,
        market_value=Decimal("0"),
        total_equity=amount,
        unrealized_pnl=Decimal("0"),
        realized_pnl=Decimal("0"),
    )


def one_long_portfolio(*, cash: str = "500", quantity: str = "5") -> PortfolioSnapshot:
    position = Position(
        symbol="SYNTH",
        quantity=Decimal(quantity),
        average_price=Decimal("100"),
        market_price=Decimal("100"),
        unrealized_pnl=Decimal("0"),
        realized_pnl=Decimal("0"),
        position_side=PositionSide.LONG,
    )
    market = position.quantity * position.market_price
    return PortfolioSnapshot(
        portfolio_id=PORTFOLIO_ID,
        timestamp=NOW,
        cash=Decimal(cash),
        market_value=market,
        total_equity=Decimal(cash) + market,
        unrealized_pnl=Decimal("0"),
        realized_pnl=Decimal("0"),
        positions=(position,),
    )


def intent(
    *,
    intent_type: OrderIntentType = OrderIntentType.TARGET_PERCENT,
    side: Side = Side.BUY,
    value: Decimal = Decimal("0.5"),
) -> OrderIntent:
    values: dict[str, object] = {
        "order_intent_id": INTENT_ID,
        "strategy_id": "synthetic-strategy",
        "symbol": "SYNTH",
        "side": side,
        "order_type": OrderType.MARKET,
        "intent_type": intent_type,
        "created_at": NOW,
    }
    field = {
        OrderIntentType.QUANTITY: "quantity",
        OrderIntentType.TARGET_POSITION: "target_quantity",
        OrderIntentType.TARGET_PERCENT: "target_percent",
    }[intent_type]
    values[field] = value
    return OrderIntent.model_validate(values)


def policy_for(
    rules: tuple[RiskRule, ...],
    *,
    kill_switches: tuple[KillSwitch, ...] = (),
    created_at: datetime = NOW,
) -> RiskPolicy:
    return RiskPolicy.create_testing(
        version="1.0.0",
        name="synthetic threshold-free policy",
        rule_registry=tuple(rule.identity for rule in rules),
        constraints=RiskPolicyConstraints(
            long_only=True,
            cash_only=True,
            no_leverage=True,
            no_short=True,
            active_kill_switches=kill_switches,
        ),
        created_at=created_at,
    )


def context_for(
    order_intent: OrderIntent,
    portfolio: PortfolioSnapshot,
    policy: RiskPolicy,
    *,
    stale: bool = False,
    prior_keys: tuple[str, ...] = (),
) -> RiskContext:
    market = ApprovedMarketContext.create(
        symbol=order_intent.symbol,
        as_of=NOW,
        reference_price=Decimal("100"),
        source_identity="synthetic-approved-market-context",
    )
    normalized = IntentNormalizationService().normalize(
        intent=order_intent,
        portfolio=portfolio,
        market_context=market,
    )
    return RiskContext.create(
        order_intent=order_intent,
        normalized_intent=normalized,
        portfolio_snapshot=portfolio,
        market_context=market,
        policy=policy,
        evaluation_timestamp=NOW,
        traceability=RiskTraceability(
            correlation_id=CORRELATION_ID,
            strategy_id=order_intent.strategy_id,
            strategy_version="1.0.0",
        ),
        prior_idempotency_keys=prior_keys,
        intent_stale=stale,
    )


class ModificationRule(RiskRule):
    def __init__(self, rule_id: str, target: Decimal) -> None:
        self._identity = RiskRuleIdentity(
            rule_id=rule_id,
            rule_version="1.0.0",
            name=rule_id,
            category=RiskRuleCategory.POSITION_EXPOSURE,
        )
        self._target = target

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(self, context: RiskContext) -> RiskRuleResult:
        return RiskRuleResult(
            rule=self.identity,
            outcome=RiskDecisionType.MODIFY,
            reason_code=RiskReasonCode.MODIFY,
            safe_reason="Synthetic modification fixture.",
            modification=RiskModificationProposal(modified_target_percent=self._target),
        )


class ExplodingRule(RiskRule):
    _identity = RiskRuleIdentity(
        rule_id="exploding_rule",
        rule_version="1.0.0",
        name="Exploding Rule",
        category=RiskRuleCategory.OPERATIONAL,
    )

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(self, context: RiskContext) -> RiskRuleResult:
        raise RuntimeError("secret=must-not-appear")


def test_policy_is_testing_versioned_immutable_hashed_and_ordered() -> None:
    policy = m3_testing_policy()
    assert policy.status.value == "testing"
    assert policy.version == "1.0.0"
    assert policy == m3_testing_policy()
    assert len(policy.policy_hash) == 64
    assert tuple(item.rule_id for item in policy.rule_registry) == (
        "intent_structural_validity",
        "current_policy_long_only",
        "current_policy_no_leverage",
        "kill_switch",
        "duplicate_intent",
        "stale_intent",
    )
    with pytest.raises(ValidationError, match="frozen"):
        policy.name = "changed"


def test_context_is_utc_immutable_and_deterministically_hashed() -> None:
    policy = m3_testing_policy()
    first = context_for(intent(), cash_portfolio(), policy)
    second = context_for(intent(), cash_portfolio(), policy)
    assert first == second
    assert first.evaluation_timestamp.tzinfo is UTC
    assert len(first.context_hash) == 64
    with pytest.raises(ValidationError, match="frozen"):
        first.intent_stale = True


def test_context_rejects_naive_or_pre_intent_time() -> None:
    policy = m3_testing_policy()
    source = intent()
    market = ApprovedMarketContext.create(
        symbol="SYNTH",
        as_of=NOW,
        reference_price=Decimal("100"),
        source_identity="synthetic",
    )
    normalized = IntentNormalizationService().normalize(
        intent=source, portfolio=cash_portfolio(), market_context=market
    )
    portfolio = cash_portfolio()
    traceability = RiskTraceability(
        correlation_id=CORRELATION_ID,
        strategy_id=source.strategy_id,
    )
    with pytest.raises(ValidationError, match="timezone information"):
        RiskContext.create(
            order_intent=source,
            normalized_intent=normalized,
            portfolio_snapshot=portfolio,
            market_context=market,
            policy=policy,
            traceability=traceability,
            evaluation_timestamp=datetime(2026, 9, 27),
        )
    with pytest.raises(ValidationError, match="cannot precede"):
        RiskContext.create(
            order_intent=source,
            normalized_intent=normalized,
            portfolio_snapshot=portfolio,
            market_context=market,
            policy=policy,
            traceability=traceability,
            evaluation_timestamp=NOW - timedelta(seconds=1),
        )


@pytest.mark.parametrize(
    ("intent_type", "side", "value", "expected_delta"),
    [
        (OrderIntentType.QUANTITY, Side.BUY, Decimal("2"), Decimal("2")),
        (
            OrderIntentType.TARGET_POSITION,
            Side.SELL,
            Decimal("3"),
            Decimal("-2"),
        ),
        (
            OrderIntentType.TARGET_PERCENT,
            Side.BUY,
            Decimal("0.8"),
            Decimal("3"),
        ),
    ],
)
def test_normalization_supports_all_intent_types_with_decimal(
    intent_type: OrderIntentType,
    side: Side,
    value: Decimal,
    expected_delta: Decimal,
) -> None:
    source = intent(intent_type=intent_type, side=side, value=value)
    portfolio = one_long_portfolio()
    market = ApprovedMarketContext.create(
        symbol="SYNTH",
        as_of=NOW,
        reference_price=Decimal("100"),
        source_identity="synthetic",
    )
    normalized = IntentNormalizationService().normalize(
        intent=source, portfolio=portfolio, market_context=market
    )
    assert normalized.delta_quantity == expected_delta
    assert isinstance(normalized.delta_quantity, Decimal)


def test_target_percent_zero_equity_fails_safe_without_nan() -> None:
    market = ApprovedMarketContext.create(
        symbol="SYNTH",
        as_of=NOW,
        reference_price=Decimal("100"),
        source_identity="synthetic",
    )
    with pytest.raises(IntentNormalizationError, match="non-zero equity"):
        IntentNormalizationService().normalize(
            intent=intent(), portfolio=cash_portfolio("0"), market_context=market
        )


def test_initial_rules_pass_a_fundable_target() -> None:
    rules = initial_rules()
    policy = policy_for(rules)
    evaluation = RiskEngine(rules).evaluate(
        context=context_for(intent(), cash_portfolio(), policy),
        policy=policy,
    )
    assert evaluation.final_decision.decision is RiskDecisionType.PASS
    assert evaluation.final_decision.reason == RiskReasonCode.PASS.value


def test_no_leverage_rule_rejects_insufficient_cash_without_threshold() -> None:
    rules = initial_rules()
    policy = policy_for(rules)
    source = intent(
        intent_type=OrderIntentType.QUANTITY,
        value=Decimal("20"),
    )
    evaluation = RiskEngine(rules).evaluate(
        context=context_for(source, cash_portfolio(), policy),
        policy=policy,
    )
    assert evaluation.final_decision.decision is RiskDecisionType.REJECT
    assert evaluation.final_decision.reason == RiskReasonCode.LEVERAGE_NOT_ALLOWED


def test_long_only_rule_rejects_resulting_short_position() -> None:
    rules = initial_rules()
    policy = policy_for(rules)
    source = intent(
        intent_type=OrderIntentType.QUANTITY,
        side=Side.SELL,
        value=Decimal("6"),
    )
    evaluation = RiskEngine(rules).evaluate(
        context=context_for(source, one_long_portfolio(), policy),
        policy=policy,
    )
    assert evaluation.final_decision.reason == RiskReasonCode.SHORT_NOT_ALLOWED


@pytest.mark.parametrize(
    ("mode", "reason"),
    [
        ("duplicate", RiskReasonCode.DUPLICATE_INTENT),
        ("stale", RiskReasonCode.STALE_INTENT),
        ("kill", RiskReasonCode.KILL_SWITCH_ACTIVE),
    ],
)
def test_duplicate_stale_and_kill_switch_are_non_executable(
    mode: str, reason: RiskReasonCode
) -> None:
    rules = initial_rules()
    policy = policy_for(
        rules,
        kill_switches=(KillSwitch.STOP_NEW_ORDERS,) if mode == "kill" else (),
    )
    base = context_for(intent(), cash_portfolio(), policy)
    context = context_for(
        intent(),
        cash_portfolio(),
        policy,
        stale=mode == "stale",
        prior_keys=(base.idempotency.idempotency_key,) if mode == "duplicate" else (),
    )
    evaluation = RiskEngine(rules).evaluate(context=context, policy=policy)
    assert evaluation.final_decision.decision is RiskDecisionType.REJECT
    assert evaluation.final_decision.reason == reason.value


def test_modify_and_conflicting_modify_aggregation() -> None:
    first = ModificationRule("modify_one", Decimal("0.5"))
    compatible = ModificationRule("modify_same", Decimal("0.5"))
    conflict = ModificationRule("modify_other", Decimal("0.4"))
    policy = policy_for((first, compatible))
    modified = RiskEngine((first, compatible)).evaluate(
        context=context_for(intent(), cash_portfolio(), policy),
        policy=policy,
    )
    assert modified.final_decision.decision is RiskDecisionType.MODIFY
    assert modified.final_decision.modified_target_percent == Decimal("0.5")

    conflict_policy = policy_for((first, conflict))
    rejected = RiskEngine((first, conflict)).evaluate(
        context=context_for(intent(), cash_portfolio(), conflict_policy),
        policy=conflict_policy,
    )
    assert rejected.final_decision.decision is RiskDecisionType.REJECT
    assert rejected.final_decision.reason == RiskReasonCode.MODIFICATION_CONFLICT


def test_reject_precedence_is_above_modify_and_pass() -> None:
    identity = RiskRuleIdentity(
        rule_id="fixture",
        rule_version="1.0.0",
        name="Fixture",
        category=RiskRuleCategory.ORDER,
    )
    results = (
        RiskRuleResult(
            rule=identity,
            outcome=RiskDecisionType.MODIFY,
            reason_code=RiskReasonCode.MODIFY,
            safe_reason="modify",
            modification=RiskModificationProposal(
                modified_target_percent=Decimal("0.5")
            ),
        ),
        RiskRuleResult(
            rule=identity.model_copy(update={"rule_id": "reject"}),
            outcome=RiskDecisionType.REJECT,
            reason_code=RiskReasonCode.KILL_SWITCH_ACTIVE,
            safe_reason="reject",
        ),
    )
    outcome, reason, proposal = aggregate_rule_results(results)
    assert outcome is RiskDecisionType.REJECT
    assert reason is RiskReasonCode.KILL_SWITCH_ACTIVE
    assert proposal is None


def test_rule_exception_fails_safe_without_sensitive_message() -> None:
    rule = ExplodingRule()
    policy = policy_for((rule,))
    evaluation = RiskEngine((rule,)).evaluate(
        context=context_for(intent(), cash_portfolio(), policy),
        policy=policy,
    )
    result = evaluation.ordered_rule_results[0]
    assert evaluation.final_decision.decision is RiskDecisionType.REJECT
    assert result.reason_code is RiskReasonCode.RULE_EXCEPTION
    assert result.exception_type == "RuntimeError"
    assert "must-not-appear" not in result.model_dump_json()


def test_repeat_evaluation_is_idempotent_and_input_changes_change_key() -> None:
    rules = initial_rules()
    policy = policy_for(rules)
    context = context_for(intent(), cash_portfolio(), policy)
    engine = RiskEngine(rules)
    first = engine.evaluate(context=context, policy=policy)
    second = engine.evaluate(context=context, policy=policy)
    assert first is second
    assert engine.evaluation_count == 1

    changed_policy = policy_for(rules, created_at=NOW + timedelta(seconds=1))
    changed_portfolio = cash_portfolio("2000")
    assert (
        context_for(
            intent(), cash_portfolio(), changed_policy
        ).idempotency.idempotency_key
        != context.idempotency.idempotency_key
    )
    assert (
        context_for(intent(), changed_portfolio, policy).idempotency.idempotency_key
        != context.idempotency.idempotency_key
    )


def test_risk_audit_is_deterministic_and_complete() -> None:
    rules = initial_rules()
    policy = policy_for(rules)
    context = context_for(intent(), cash_portfolio(), policy)
    evaluation = RiskEngine(rules).evaluate(context=context, policy=policy)
    first = RiskAuditRecord.from_evaluation(evaluation, correlation_id=CORRELATION_ID)
    second = RiskAuditRecord.from_evaluation(evaluation, correlation_id=CORRELATION_ID)
    assert first == second
    assert first.evaluation_hash == evaluation.evaluation_hash
    assert first.ordered_rule_identities == tuple(
        item.rule.rule_id for item in evaluation.ordered_rule_results
    )


def test_portfolio_math_is_decimal_and_explicit() -> None:
    portfolio = one_long_portfolio()
    position = portfolio.positions[0]
    assert market_value(portfolio.positions) == Decimal("500")
    assert gross_exposure(portfolio.positions) == Decimal("500")
    assert net_exposure(portfolio.positions) == Decimal("500")
    assert portfolio_equity(
        cash=portfolio.cash, positions=portfolio.positions
    ) == Decimal("1000")
    assert position_weight(position, equity=Decimal("1000")) == Decimal("0.5")
    valuation = value_portfolio(portfolio)
    assert valuation.position_weights[0].weight == Decimal("0.5")
    assert all(
        isinstance(value, Decimal)
        for value in (
            valuation.market_value,
            valuation.equity,
            valuation.gross_exposure,
            valuation.net_exposure,
        )
    )


def test_zero_equity_and_generic_short_semantics_are_explicit() -> None:
    short = Position(
        symbol="SYNTH",
        quantity=Decimal("-1"),
        average_price=Decimal("100"),
        market_price=Decimal("100"),
        unrealized_pnl=Decimal("0"),
        realized_pnl=Decimal("0"),
        position_side=PositionSide.SHORT,
    )
    assert gross_exposure((short,)) == Decimal("100")
    assert net_exposure((short,)) == Decimal("-100")
    with pytest.raises(PortfolioMathError, match="equity is zero"):
        position_weight(short, equity=Decimal("0"))
    zero = PortfolioSnapshot(
        portfolio_id=PORTFOLIO_ID,
        timestamp=NOW,
        cash=Decimal("100"),
        market_value=Decimal("-100"),
        total_equity=Decimal("0"),
        unrealized_pnl=Decimal("0"),
        realized_pnl=Decimal("0"),
        positions=(short,),
    )
    with pytest.raises(PortfolioMathError, match="zero-equity"):
        value_portfolio(zero)


def test_traceability_gap_registry_is_frozen_without_domain_refactor() -> None:
    gaps = traceability_gap_registry()
    assert len(gaps) == 3
    assert any("strategy_version" in item.missing_linkage for item in gaps)
    assert any("risk_decision_id" in item.missing_linkage for item in gaps)
    assert all(item.remediation_stage for item in gaps)


def test_no_broker_provider_research_or_live_dependency() -> None:
    from quantos.risk import engine, rules

    source = inspect.getsource(engine) + inspect.getsource(rules)
    assert "BrokerAdapter" not in source
    assert "DataProvider" not in source
    assert "PAPER" not in source
    assert "LIVE" not in source
    assert "annualized" not in source.casefold()


def test_foundation_artifacts_are_deterministic_reloadable_and_tamper_safe(
    tmp_path: Path,
) -> None:
    architecture = M3PortfolioRiskArchitectureDecision.create()
    policy = M3RiskPolicyFoundation.create(architecture)
    audit = M3RiskAuditFoundation.create(architecture, policy)
    assert architecture == M3PortfolioRiskArchitectureDecision.create()
    assert policy == M3RiskPolicyFoundation.create(architecture)
    assert audit == M3RiskAuditFoundation.create(architecture, policy)
    assert not policy.arbitrary_production_thresholds_defined
    assert set(architecture.zero_production_audit.model_dump().values()) == {0}

    store = M3PortfolioRiskFoundationStore(tmp_path)
    store.write_architecture(architecture)
    store.write_policy(policy)
    store.write_audit(audit)
    assert store.load_architecture() == architecture
    assert store.load_policy() == policy
    assert store.load_audit() == audit

    conflicting = architecture.model_copy(
        update={"research_performance_dependency": True}
    )
    with pytest.raises(ResearchProtocolError, match="identity conflict"):
        store.write_architecture(conflicting)

    payload = json.loads(store.audit_path.read_text(encoding="utf-8"))
    payload["future_2027_access"] = 1
    store.audit_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load_audit()
