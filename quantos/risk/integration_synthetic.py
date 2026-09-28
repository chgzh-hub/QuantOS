"""Fixed synthetic evidence registry for M3-04 core risk integration."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal, cast
from uuid import UUID, uuid5

from quantos.core.enums import (
    OrderIntentType,
    OrderType,
    RiskDecisionType,
    Side,
)
from quantos.core.models import OrderIntent
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.portfolio import (
    PortfolioAccountingState,
    PortfolioMarketContext,
    PortfolioMarketMark,
    PortfolioValuation,
    PortfolioValuationEngine,
    m3_testing_accounting_policy,
    m3_testing_valuation_policy,
)
from quantos.risk.enums import KillSwitch, RiskReasonCode, RiskRuleCategory
from quantos.risk.integration import (
    CoreRiskAuditRecord,
    CoreRiskEngine,
    CoreRiskRule,
    CoreRiskRuleResult,
    IntegratedRiskContext,
    IntegratedRiskPolicy,
    RiskContextBuilder,
    RiskContextBuildError,
    RiskOperationalState,
    integrated_initial_rules,
)
from quantos.risk.models import (
    RiskModificationProposal,
    RiskRuleIdentity,
    RiskTraceability,
)

SYNTHETIC_CORE_RISK_NOW = datetime(2026, 9, 28, 13, tzinfo=timezone.utc)
SYNTHETIC_CORE_RISK_NAMESPACE = UUID("fdb932ec-357c-565c-b759-34dd4e2f967c")
SYNTHETIC_CORE_RISK_FIXTURE_REGISTRY = (
    "valid_target_percent_increase",
    "valid_target_percent_reduce",
    "target_zero_close",
    "attempt_cross_into_short",
    "insufficient_cash",
    "commission_aware_insufficient_cash",
    "exact_repeat",
    "idempotency_identity_conflict",
    "stale_intent_explicit_threshold",
    "fresh_intent",
    "evaluation_time_before_intent",
    "stop_new_orders_active",
    "missing_mark",
    "zero_equity",
    "negative_equity",
    "accounting_valuation_mismatch",
    "policy_hash_mismatch",
    "rule_exception",
    "modify_compatible_merge",
    "modify_conflict",
    "deterministic_replay",
)


class SyntheticCoreRiskOutcome(DomainModel):
    fixture: str
    status: Literal["PASS", "MODIFY", "REJECT", "EXPECTED_FAIL_SAFE"]
    reason_code: str
    context_hash: Sha256Hex | None
    evaluation_hash: Sha256Hex | None
    audit_hash: Sha256Hex | None


class _SyntheticModificationRule(CoreRiskRule):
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
            safe_reason="Synthetic TESTING-only modification.",
            modification=RiskModificationProposal(modified_target_percent=self._target),
        )


class _SyntheticExplodingRule(CoreRiskRule):
    _identity = RiskRuleIdentity(
        rule_id="synthetic_exploding_rule",
        rule_version="1.0.0",
        name="Synthetic Exploding Rule",
        category=RiskRuleCategory.OPERATIONAL,
    )

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(self, context: IntegratedRiskContext) -> CoreRiskRuleResult:
        raise RuntimeError("secret-bearing-message-never-recorded")


def m3_integrated_testing_policy(
    *,
    commission: Decimal = Decimal("0"),
    max_age: Decimal | None = None,
    version: str = "1.0.0",
    rules: tuple[CoreRiskRule, ...] | None = None,
) -> IntegratedRiskPolicy:
    selected = rules or integrated_initial_rules()
    return IntegratedRiskPolicy.create_testing(
        version=version,
        name="M3-04 synthetic integrated risk policy",
        rule_registry=tuple(item.identity for item in selected),
        created_at=SYNTHETIC_CORE_RISK_NOW,
        estimated_commission=commission,
        max_intent_age_seconds=max_age,
    )


def run_synthetic_core_risk_fixture(
    name: str,
) -> SyntheticCoreRiskOutcome:
    if name not in SYNTHETIC_CORE_RISK_FIXTURE_REGISTRY:
        raise ValueError("unknown M3-04 synthetic fixture")
    state = _state(
        cash=(
            Decimal("99")
            if name == "insufficient_cash"
            else Decimal("100")
            if name == "commission_aware_insufficient_cash"
            else Decimal("1000")
        )
    )
    market = _market()
    valuation = _valuation(state, market)
    source = _intent(name=name)
    policy = m3_integrated_testing_policy()
    operational = RiskOperationalState.create()
    evaluation_timestamp = SYNTHETIC_CORE_RISK_NOW
    rules: tuple[CoreRiskRule, ...] = integrated_initial_rules()

    if name == "valid_target_percent_reduce":
        state = _state(cash=Decimal("500"), quantity=Decimal("5"))
        valuation = _valuation(state, market)
        source = _intent(name=name, value=Decimal("0.2"))
    elif name == "target_zero_close":
        state = _state(cash=Decimal("500"), quantity=Decimal("5"))
        valuation = _valuation(state, market)
        source = _intent(name=name, value=Decimal("0"))
    elif name == "attempt_cross_into_short":
        state = _state(cash=Decimal("500"), quantity=Decimal("5"))
        valuation = _valuation(state, market)
        source = _intent(
            name=name,
            intent_type=OrderIntentType.QUANTITY,
            side=Side.SELL,
            value=Decimal("6"),
        )
    elif name == "insufficient_cash":
        source = _intent(
            name=name,
            intent_type=OrderIntentType.TARGET_POSITION,
            value=Decimal("1"),
        )
    elif name == "commission_aware_insufficient_cash":
        source = _intent(
            name=name,
            intent_type=OrderIntentType.TARGET_POSITION,
            value=Decimal("1"),
        )
        policy = m3_integrated_testing_policy(commission=Decimal("1"))
    elif name in {"stale_intent_explicit_threshold", "fresh_intent"}:
        policy = m3_integrated_testing_policy(max_age=Decimal("60"))
        evaluation_timestamp = SYNTHETIC_CORE_RISK_NOW + timedelta(
            seconds=61 if name.startswith("stale") else 60
        )
    elif name == "evaluation_time_before_intent":
        evaluation_timestamp = SYNTHETIC_CORE_RISK_NOW - timedelta(seconds=1)
    elif name == "stop_new_orders_active":
        operational = RiskOperationalState.create(
            active_kill_switches=(KillSwitch.STOP_NEW_ORDERS,)
        )
    elif name == "missing_mark":
        market = _market(include_mark=False)
        valuation = _valuation(state, market)
    elif name == "zero_equity":
        state = _state(cash=Decimal("0"))
        valuation = _valuation(state, market)
    elif name == "negative_equity":
        state = _state(cash=Decimal("0"), quantity=Decimal("-1"), short=True)
        valuation = _valuation(state, market)
    elif name == "accounting_valuation_mismatch":
        valuation = _valuation(_state(cash=Decimal("2000")), market)
    elif name == "policy_hash_mismatch":
        policy = policy.model_copy(update={"policy_hash": "f" * 64})
    elif name == "rule_exception":
        rules = (_SyntheticExplodingRule(),)
        policy = m3_integrated_testing_policy(rules=rules)
    elif name in {"modify_compatible_merge", "modify_conflict"}:
        first = _SyntheticModificationRule("modify_one", "0.5")
        second = _SyntheticModificationRule(
            "modify_two", "0.4" if name == "modify_conflict" else "0.5"
        )
        rules = (first, second)
        policy = m3_integrated_testing_policy(rules=rules)

    try:
        context = _build(
            source=source,
            state=state,
            valuation=valuation,
            market=market,
            policy=policy,
            operational=operational,
            evaluation_timestamp=evaluation_timestamp,
        )
    except RiskContextBuildError as error:
        return SyntheticCoreRiskOutcome(
            fixture=name,
            status="EXPECTED_FAIL_SAFE",
            reason_code=error.code.value,
            context_hash=None,
            evaluation_hash=None,
            audit_hash=None,
        )

    engine = CoreRiskEngine(rules)
    audit_context = context
    first_evaluation = engine.evaluate(context)
    if name == "exact_repeat":
        repeat_evaluation = engine.evaluate(context)
        if first_evaluation is not repeat_evaluation or engine.evaluation_count != 1:
            raise AssertionError("exact technical repeat was not idempotent")
    elif name == "idempotency_identity_conflict":
        changed = _build(
            source=source,
            state=state,
            valuation=valuation,
            market=market,
            policy=policy,
            operational=RiskOperationalState.create(
                active_kill_switches=(KillSwitch.STOP_NEW_ORDERS,)
            ),
            evaluation_timestamp=evaluation_timestamp,
        )
        audit_context = changed
        first_evaluation = engine.evaluate(changed)
    elif name == "deterministic_replay":
        replay = CoreRiskEngine(rules).evaluate(context)
        if replay != first_evaluation:
            raise AssertionError("M3-04 deterministic replay differs")

    audit = CoreRiskAuditRecord.create(
        context=audit_context, evaluation=first_evaluation
    )
    return SyntheticCoreRiskOutcome(
        fixture=name,
        status=cast(
            Literal["PASS", "MODIFY", "REJECT", "EXPECTED_FAIL_SAFE"],
            first_evaluation.final_decision.decision.value.upper(),
        ),
        reason_code=first_evaluation.final_decision.reason,
        context_hash=audit_context.context_hash,
        evaluation_hash=first_evaluation.evaluation_hash,
        audit_hash=audit.audit_hash,
    )


def run_synthetic_core_risk_fixture_registry() -> tuple[SyntheticCoreRiskOutcome, ...]:
    return tuple(
        run_synthetic_core_risk_fixture(name)
        for name in SYNTHETIC_CORE_RISK_FIXTURE_REGISTRY
    )


def _state(
    *,
    cash: Decimal,
    quantity: Decimal = Decimal("0"),
    short: bool = False,
) -> PortfolioAccountingState:
    from quantos.core.enums import PositionSide
    from quantos.core.models import Position
    from quantos.portfolio import AccountingInstrumentIdentity, AccountingPosition

    positions: tuple[AccountingPosition, ...] = ()
    if quantity != 0:
        positions = (
            AccountingPosition(
                instrument=AccountingInstrumentIdentity(
                    instrument_id=uuid5(SYNTHETIC_CORE_RISK_NAMESPACE, "AAA:XNYS"),
                    symbol="AAA",
                    exchange="XNYS",
                    currency="USD",
                ),
                position=Position(
                    symbol="AAA",
                    quantity=quantity,
                    average_price=Decimal("100"),
                    market_price=Decimal("100"),
                    unrealized_pnl=Decimal("0"),
                    realized_pnl=Decimal("0"),
                    position_side=(PositionSide.SHORT if short else PositionSide.LONG),
                ),
            ),
        )
    policy = m3_testing_accounting_policy()
    return PortfolioAccountingState.create_initial(
        portfolio_id=uuid5(SYNTHETIC_CORE_RISK_NAMESPACE, "portfolio"),
        base_currency="USD",
        cash=cash,
        accounting_timestamp=SYNTHETIC_CORE_RISK_NOW,
        policy=policy,
        positions=positions,
    )


def _market(*, include_mark: bool = True) -> PortfolioMarketContext:
    marks: tuple[PortfolioMarketMark, ...] = ()
    if include_mark:
        marks = (
            PortfolioMarketMark.create(
                instrument_id=uuid5(SYNTHETIC_CORE_RISK_NAMESPACE, "AAA:XNYS"),
                symbol="AAA",
                exchange="XNYS",
                currency="USD",
                price=Decimal("100"),
                timestamp=SYNTHETIC_CORE_RISK_NOW,
                source_identity="m3-04-synthetic-approved-mark",
            ),
        )
    return PortfolioMarketContext.create(marks=marks)


def _valuation(
    state: PortfolioAccountingState, market: PortfolioMarketContext
) -> PortfolioValuation:
    return PortfolioValuationEngine().value(
        snapshot=state.to_portfolio_snapshot(),
        cash=state.cash_balance(),
        market_context=market,
        policy=m3_testing_valuation_policy(),
        valuation_timestamp=SYNTHETIC_CORE_RISK_NOW,
    )


def _intent(
    *,
    name: str,
    intent_type: OrderIntentType = OrderIntentType.TARGET_PERCENT,
    side: Side = Side.BUY,
    value: Decimal = Decimal("0.5"),
) -> OrderIntent:
    values: dict[str, object] = {
        "order_intent_id": uuid5(SYNTHETIC_CORE_RISK_NAMESPACE, name),
        "strategy_id": "m3-04-synthetic",
        "symbol": "AAA",
        "side": side,
        "order_type": OrderType.MARKET,
        "intent_type": intent_type,
        "created_at": SYNTHETIC_CORE_RISK_NOW,
    }
    field = {
        OrderIntentType.QUANTITY: "quantity",
        OrderIntentType.TARGET_POSITION: "target_quantity",
        OrderIntentType.TARGET_PERCENT: "target_percent",
    }[intent_type]
    values[field] = value
    return OrderIntent.model_validate(values)


def _build(
    *,
    source: OrderIntent,
    state: PortfolioAccountingState,
    valuation: PortfolioValuation,
    market: PortfolioMarketContext,
    policy: IntegratedRiskPolicy,
    operational: RiskOperationalState,
    evaluation_timestamp: datetime,
) -> IntegratedRiskContext:
    return RiskContextBuilder().build(
        intent=source,
        accounting_state=state,
        valuation=valuation,
        market_context=market,
        policy=policy,
        operational_state=operational,
        evaluation_timestamp=evaluation_timestamp,
        traceability=RiskTraceability(
            correlation_id=uuid5(
                SYNTHETIC_CORE_RISK_NAMESPACE, f"correlation:{source.order_intent_id}"
            ),
            strategy_id=source.strategy_id,
            strategy_version="synthetic-1.0.0",
        ),
    )
