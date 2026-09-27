"""Deterministic RiskRule interface and minimal threshold-free rules."""

from __future__ import annotations

from abc import ABC, abstractmethod
from decimal import Decimal

from quantos.core.enums import RiskDecisionType
from quantos.risk.enums import KillSwitch, RiskReasonCode, RiskRuleCategory
from quantos.risk.models import RiskContext, RiskRuleIdentity, RiskRuleResult

ZERO = Decimal("0")


class RiskRule(ABC):
    """A deterministic, side-effect-free machine risk check."""

    @property
    @abstractmethod
    def identity(self) -> RiskRuleIdentity:
        """Return the versioned rule identity registered by RiskPolicy."""

    @abstractmethod
    def evaluate(self, context: RiskContext) -> RiskRuleResult:
        """Evaluate immutable context without submitting or creating an order."""

    def _pass(self, reason: str) -> RiskRuleResult:
        return RiskRuleResult(
            rule=self.identity,
            outcome=RiskDecisionType.PASS,
            reason_code=RiskReasonCode.PASS,
            safe_reason=reason,
        )

    def _reject(self, code: RiskReasonCode, reason: str) -> RiskRuleResult:
        return RiskRuleResult(
            rule=self.identity,
            outcome=RiskDecisionType.REJECT,
            reason_code=code,
            safe_reason=reason,
        )


class IntentStructuralValidityRule(RiskRule):
    _identity = RiskRuleIdentity(
        rule_id="intent_structural_validity",
        rule_version="1.0.0",
        name="Intent Structural Validity",
        category=RiskRuleCategory.ORDER,
    )

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(self, context: RiskContext) -> RiskRuleResult:
        normalized = context.normalized_intent
        if (
            normalized.order_intent_id != context.order_intent.order_intent_id
            or normalized.symbol != context.order_intent.symbol
        ):
            return self._reject(
                RiskReasonCode.INVALID_INTENT,
                "Normalized intent does not match the source intent.",
            )
        if (
            context.market_context.symbol != context.order_intent.symbol
            or not context.symbol_eligible
        ):
            return self._reject(
                RiskReasonCode.INVALID_MARKET_CONTEXT,
                "Approved market context is absent or ineligible.",
            )
        return self._pass("Intent structure and approved market context are valid.")


class CurrentPolicyLongOnlyRule(RiskRule):
    _identity = RiskRuleIdentity(
        rule_id="current_policy_long_only",
        rule_version="1.0.0",
        name="Current Policy Long Only",
        category=RiskRuleCategory.POSITION_EXPOSURE,
    )

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(self, context: RiskContext) -> RiskRuleResult:
        desired = context.normalized_intent.desired_quantity
        if (
            (
                context.policy_constraints.long_only
                or context.policy_constraints.no_short
            )
            and desired is not None
            and desired < ZERO
        ):
            return self._reject(
                RiskReasonCode.SHORT_NOT_ALLOWED,
                "Current policy does not permit a negative resulting position.",
            )
        return self._pass("Resulting position satisfies the current long-only policy.")


class CurrentPolicyNoLeverageRule(RiskRule):
    _identity = RiskRuleIdentity(
        rule_id="current_policy_no_leverage",
        rule_version="1.0.0",
        name="Current Policy No Leverage",
        category=RiskRuleCategory.CAPITAL,
    )

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(self, context: RiskContext) -> RiskRuleResult:
        delta = context.normalized_intent.delta_quantity
        if not (context.policy_constraints.no_leverage and delta > ZERO):
            return self._pass(
                "Intent does not require a current-policy leverage check."
            )
        required_cash = delta * context.normalized_intent.reference_price
        if required_cash > context.portfolio_snapshot.cash:
            return self._reject(
                RiskReasonCode.LEVERAGE_NOT_ALLOWED,
                "Available cash cannot fund the requested positive quantity delta.",
            )
        return self._pass("Available cash funds the requested positive quantity delta.")


class KillSwitchRule(RiskRule):
    _identity = RiskRuleIdentity(
        rule_id="kill_switch",
        rule_version="1.0.0",
        name="Kill Switch",
        category=RiskRuleCategory.OPERATIONAL,
    )

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(self, context: RiskContext) -> RiskRuleResult:
        if KillSwitch.STOP_NEW_ORDERS in (
            context.policy_constraints.active_kill_switches
        ):
            return self._reject(
                RiskReasonCode.KILL_SWITCH_ACTIVE,
                "STOP_NEW_ORDERS is active; new intents are non-executable.",
            )
        return self._pass("STOP_NEW_ORDERS is not active.")


class DuplicateIntentRule(RiskRule):
    _identity = RiskRuleIdentity(
        rule_id="duplicate_intent",
        rule_version="1.0.0",
        name="Duplicate Intent",
        category=RiskRuleCategory.ORDER,
    )

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(self, context: RiskContext) -> RiskRuleResult:
        if context.idempotency.idempotency_key in context.prior_idempotency_keys:
            return self._reject(
                RiskReasonCode.DUPLICATE_INTENT,
                "The same risk idempotency identity was already observed.",
            )
        return self._pass("Risk idempotency identity is not marked as prior.")


class StaleIntentRule(RiskRule):
    _identity = RiskRuleIdentity(
        rule_id="stale_intent",
        rule_version="1.0.0",
        name="Stale Intent",
        category=RiskRuleCategory.ORDER,
    )

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(self, context: RiskContext) -> RiskRuleResult:
        if context.intent_stale:
            return self._reject(
                RiskReasonCode.STALE_INTENT,
                "An explicitly classified stale intent is non-executable.",
            )
        return self._pass("Intent is not classified as stale.")


def initial_rules() -> tuple[RiskRule, ...]:
    return (
        IntentStructuralValidityRule(),
        CurrentPolicyLongOnlyRule(),
        CurrentPolicyNoLeverageRule(),
        KillSwitchRule(),
        DuplicateIntentRule(),
        StaleIntentRule(),
    )
