"""Deterministic, non-bypassable RiskEngine foundation."""

from __future__ import annotations

from typing import cast

from quantos.core.enums import RiskDecisionType
from quantos.core.models import RiskDecision
from quantos.risk.enums import (
    RiskPolicyStatus,
    RiskReasonCode,
    RiskRuleCategory,
)
from quantos.risk.models import (
    RiskContext,
    RiskEvaluation,
    RiskModificationProposal,
    RiskPolicy,
    RiskRuleIdentity,
    RiskRuleResult,
    deterministic_decision_id,
)
from quantos.risk.rules import RiskRule

ENGINE_AUTHORITY_RULE = RiskRuleIdentity(
    rule_id="risk_engine_authority_gate",
    rule_version="1.0.0",
    name="Risk Engine Authority Gate",
    category=RiskRuleCategory.OPERATIONAL,
)


class RiskEngine:
    """Evaluate ordered rules and cache one result per idempotency identity."""

    def __init__(self, rules: tuple[RiskRule, ...]) -> None:
        identities = tuple(
            (rule.identity.rule_id, rule.identity.rule_version) for rule in rules
        )
        if len(set(identities)) != len(identities):
            raise ValueError("RiskEngine rule identities must be unique")
        self._rules: dict[tuple[str, str], RiskRule] = {
            (rule.identity.rule_id, rule.identity.rule_version): rule for rule in rules
        }
        self._evaluations: dict[str, RiskEvaluation] = {}

    @property
    def evaluation_count(self) -> int:
        return len(self._evaluations)

    def evaluate(self, *, context: RiskContext, policy: RiskPolicy) -> RiskEvaluation:
        cached = self._evaluations.get(context.idempotency.idempotency_key)
        if cached is not None:
            if cached.context_hash == context.context_hash:
                return cached
            return self._authority_reject(
                context,
                RiskReasonCode.IDEMPOTENCY_CONFLICT,
                "An idempotency identity was reused with different risk context.",
            )

        authority_error = self._authority_error(context, policy)
        if authority_error is not None:
            result = self._authority_reject(
                context,
                RiskReasonCode.UNKNOWN_POLICY,
                authority_error,
            )
            self._evaluations[context.idempotency.idempotency_key] = result
            return result

        results = tuple(
            self._evaluate_rule(self._rules[(item.rule_id, item.rule_version)], context)
            for item in policy.rule_registry
        )
        outcome, reason_code, proposal = aggregate_rule_results(results)
        decision_material = {
            "idempotency_key": context.idempotency.idempotency_key,
            "outcome": outcome.value,
            "reason_code": reason_code.value,
            "modification": (
                None if proposal is None else proposal.model_dump(mode="json")
            ),
        }
        decision = RiskDecision(
            risk_decision_id=deterministic_decision_id(decision_material),
            order_intent_id=context.order_intent.order_intent_id,
            decision=outcome,
            timestamp=context.evaluation_timestamp,
            reason=reason_code.value,
            **({} if proposal is None else proposal.model_dump()),
        )
        evaluation = RiskEvaluation.create(
            context=context,
            ordered_rule_results=results,
            final_decision=decision,
        )
        self._evaluations[context.idempotency.idempotency_key] = evaluation
        return evaluation

    def _authority_error(self, context: RiskContext, policy: RiskPolicy) -> str | None:
        if policy.status is not RiskPolicyStatus.TESTING:
            return "M3-01 RiskEngine accepts TESTING policy only."
        if (
            context.policy_id != policy.policy_id
            or context.policy_version != policy.version
            or context.policy_hash != policy.policy_hash
            or context.policy_constraints != policy.constraints
        ):
            return "RiskContext policy authority differs from supplied policy."
        expected = tuple(
            (item.rule_id, item.rule_version) for item in policy.rule_registry
        )
        if any(identity not in self._rules for identity in expected):
            return "RiskPolicy references an unavailable rule identity."
        if any(
            self._rules[identity].identity != item
            for identity, item in zip(expected, policy.rule_registry, strict=True)
        ):
            return "RiskPolicy rule metadata differs from registered rule."
        return None

    @staticmethod
    def _evaluate_rule(rule: RiskRule, context: RiskContext) -> RiskRuleResult:
        try:
            result = rule.evaluate(context)
        except Exception as error:
            return RiskRuleResult(
                rule=rule.identity,
                outcome=RiskDecisionType.REJECT,
                reason_code=RiskReasonCode.RULE_EXCEPTION,
                safe_reason="Risk rule raised an exception; evaluation failed safe.",
                exception_type=type(error).__name__,
            )
        if result.rule != rule.identity:
            return RiskRuleResult(
                rule=rule.identity,
                outcome=RiskDecisionType.REJECT,
                reason_code=RiskReasonCode.RULE_EXCEPTION,
                safe_reason=(
                    "Risk rule returned a mismatched identity; evaluation failed safe."
                ),
                exception_type="RuleIdentityMismatch",
            )
        return result

    @staticmethod
    def _authority_reject(
        context: RiskContext, reason_code: RiskReasonCode, reason: str
    ) -> RiskEvaluation:
        result = RiskRuleResult(
            rule=ENGINE_AUTHORITY_RULE,
            outcome=RiskDecisionType.REJECT,
            reason_code=reason_code,
            safe_reason=reason,
        )
        material = {
            "idempotency_key": context.idempotency.idempotency_key,
            "outcome": RiskDecisionType.REJECT.value,
            "reason_code": reason_code.value,
        }
        decision = RiskDecision(
            risk_decision_id=deterministic_decision_id(material),
            order_intent_id=context.order_intent.order_intent_id,
            decision=RiskDecisionType.REJECT,
            timestamp=context.evaluation_timestamp,
            reason=reason_code.value,
        )
        return RiskEvaluation.create(
            context=context,
            ordered_rule_results=(result,),
            final_decision=decision,
        )


def aggregate_rule_results(
    results: tuple[RiskRuleResult, ...],
) -> tuple[RiskDecisionType, RiskReasonCode, RiskModificationProposal | None]:
    """Apply REJECT > MODIFY > PASS and detect conflicting modifications."""

    if not results:
        raise ValueError("risk aggregation requires at least one rule result")
    rejects = tuple(item for item in results if item.outcome is RiskDecisionType.REJECT)
    if rejects:
        return RiskDecisionType.REJECT, rejects[0].reason_code, None

    modifications = tuple(
        cast(RiskModificationProposal, item.modification)
        for item in results
        if item.outcome is RiskDecisionType.MODIFY
    )
    if not modifications:
        return RiskDecisionType.PASS, RiskReasonCode.PASS, None

    merged: dict[str, object] = {}
    for proposal in modifications:
        for field, value in proposal.model_dump().items():
            if value is None:
                continue
            if field in merged and merged[field] != value:
                return (
                    RiskDecisionType.REJECT,
                    RiskReasonCode.MODIFICATION_CONFLICT,
                    None,
                )
            merged[field] = value
    return (
        RiskDecisionType.MODIFY,
        RiskReasonCode.MODIFY,
        RiskModificationProposal.model_validate(merged),
    )
