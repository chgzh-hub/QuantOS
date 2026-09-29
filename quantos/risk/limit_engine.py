"""Deterministic M3-05 exposure-limit rules and one-pass revalidation engine."""

from __future__ import annotations

from abc import ABC, abstractmethod
from decimal import Decimal
from typing import Any, Callable, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.enums import OrderIntentType, RiskDecisionType
from quantos.core.models import OrderIntent, RiskDecision
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.portfolio import (
    PortfolioAccountingState,
    PortfolioMarketContext,
    PortfolioValuation,
)
from quantos.risk.enums import RiskReasonCode, RiskRuleCategory
from quantos.risk.integration import (
    CoreRiskEngine,
    CoreRiskEvaluation,
    IntegratedRiskContext,
    RiskContextBuilder,
    integrated_initial_rules,
)
from quantos.risk.limit_models import (
    EffectiveRiskPolicy,
    NetExposureSemantic,
    RiskLimit,
    RiskLimitAction,
    RiskLimitComposition,
    RiskLimitReasonCode,
    RiskLimitScope,
    RiskLimitType,
    RiskLimitUnit,
)
from quantos.risk.models import (
    RiskModificationProposal,
    RiskRuleIdentity,
    deterministic_decision_id,
    deterministic_hash,
)

EVALUATION_NAMESPACE = UUID("78022324-512e-541e-b1f8-089b4ab1a14a")
AUDIT_NAMESPACE = UUID("ea6c420d-fe29-52bb-80a4-6b636788ff31")
ZERO = Decimal("0")

_Hashed = TypeVar("_Hashed", bound=DomainModel)


class LimitRuleAuditFact(DomainModel):
    limit_id: UUID
    limit_version: NonEmptyStr
    limit_hash: Sha256Hex
    limit_type: RiskLimitType
    measured_value: Decimal | None
    threshold: Decimal
    unit: RiskLimitUnit
    scope: RiskLimitScope
    scope_identity: NonEmptyStr | None
    action: RiskLimitAction
    composition: RiskLimitComposition
    outcome: RiskDecisionType
    reason_code: RiskLimitReasonCode
    modification: RiskModificationProposal | None = None
    evaluation_pass: Literal[1, 2]


class LimitRuleResult(DomainModel):
    rule: RiskRuleIdentity
    audit: LimitRuleAuditFact
    safe_reason: NonEmptyStr
    exception_type: NonEmptyStr | None = None
    sanitized_error_fingerprint: Sha256Hex | None = None

    @property
    def outcome(self) -> RiskDecisionType:
        return self.audit.outcome

    @property
    def modification(self) -> RiskModificationProposal | None:
        return self.audit.modification

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if (self.outcome is RiskDecisionType.MODIFY) != (self.modification is not None):
            raise ValueError("only MODIFY limit result may contain a proposal")
        is_exception = (
            self.audit.reason_code is RiskLimitReasonCode.LIMIT_RULE_EXCEPTION
        )
        if is_exception != (
            self.exception_type is not None
            and self.sanitized_error_fingerprint is not None
        ):
            raise ValueError("limit-rule exception requires sanitized typed evidence")
        return self


class RiskContextRebuildAuthority(DomainModel):
    original_context: IntegratedRiskContext
    accounting_state: PortfolioAccountingState
    valuation: PortfolioValuation
    market_context: PortfolioMarketContext

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        if (
            self.original_context.accounting_state_hash
            != self.accounting_state.state_hash
            or self.original_context.portfolio_valuation_hash
            != self.valuation.valuation_hash
            or self.original_context.market_context_hash
            != self.market_context.context_hash
        ):
            raise ValueError("risk-context rebuild authority differs")
        return self

    def rebuild_target_percent(self, target_percent: Decimal) -> IntegratedRiskContext:
        source = self.original_context.order_intent
        if source.intent_type is not OrderIntentType.TARGET_PERCENT:
            raise ValueError(
                "target-percent modification cannot rewrite another intent type"
            )
        payload = source.model_dump()
        payload["target_percent"] = target_percent
        modified = OrderIntent.model_validate(payload)
        return RiskContextBuilder().build(
            intent=modified,
            accounting_state=self.accounting_state,
            valuation=self.valuation,
            market_context=self.market_context,
            policy=self.original_context.policy,
            operational_state=self.original_context.operational_state,
            evaluation_timestamp=self.original_context.evaluation_timestamp,
            traceability=self.original_context.traceability,
        )


class RiskLimitEvaluationError(ValueError):
    """Expected, machine-safe failure while measuring a canonical risk fact."""

    def __init__(self, code: RiskLimitReasonCode) -> None:
        self.code = code
        super().__init__(code.value)


class RiskLimitRule(ABC):
    def __init__(self, limit: RiskLimit) -> None:
        self.limit = limit
        self._identity = RiskRuleIdentity(
            rule_id=f"risk_limit:{limit.limit_id}",
            rule_version=limit.limit_version,
            name=f"Risk Limit: {limit.name}",
            category=self.category,
        )

    @property
    @abstractmethod
    def category(self) -> RiskRuleCategory: ...

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(
        self, context: IntegratedRiskContext, *, evaluation_pass: Literal[1, 2]
    ) -> LimitRuleResult:
        if not self._applies(context):
            return self._result(
                measured=None,
                outcome=RiskDecisionType.PASS,
                code=RiskLimitReasonCode.PASS,
                reason="Risk limit scope does not apply to this context.",
                evaluation_pass=evaluation_pass,
            )
        measured = self.measure(context)
        if measured <= self.limit.threshold:
            return self._result(
                measured=measured,
                outcome=RiskDecisionType.PASS,
                code=RiskLimitReasonCode.PASS,
                reason="Projected risk fact is at or below the configured limit.",
                evaluation_pass=evaluation_pass,
            )
        if self.limit.action is RiskLimitAction.REJECT:
            return self._result(
                measured=measured,
                outcome=RiskDecisionType.REJECT,
                code=self.limit.reason_code,
                reason="Projected risk fact exceeds an explicit TESTING limit.",
                evaluation_pass=evaluation_pass,
            )
        proposal = self.modification(context)
        if proposal is None:
            return self._result(
                measured=measured,
                outcome=RiskDecisionType.REJECT,
                code=self.limit.reason_code,
                reason="Risk limit cannot determine one unique safe modification.",
                evaluation_pass=evaluation_pass,
            )
        return self._result(
            measured=measured,
            outcome=RiskDecisionType.MODIFY,
            code=self.limit.reason_code,
            reason="Projected risk fact is capped at the explicit TESTING limit.",
            evaluation_pass=evaluation_pass,
            modification=proposal,
        )

    @abstractmethod
    def measure(self, context: IntegratedRiskContext) -> Decimal: ...

    def modification(
        self, context: IntegratedRiskContext
    ) -> RiskModificationProposal | None:
        return None

    def _applies(self, context: IntegratedRiskContext) -> bool:
        if not self.limit.enabled:
            return False
        if self.limit.scope is RiskLimitScope.INSTRUMENT:
            return self.limit.scope_identity == context.projected_facts.symbol
        if self.limit.scope is RiskLimitScope.STRATEGY:
            return self.limit.scope_identity == context.traceability.strategy_id
        return True

    def _result(
        self,
        *,
        measured: Decimal | None,
        outcome: RiskDecisionType,
        code: RiskLimitReasonCode,
        reason: str,
        evaluation_pass: Literal[1, 2],
        modification: RiskModificationProposal | None = None,
    ) -> LimitRuleResult:
        return LimitRuleResult(
            rule=self.identity,
            audit=LimitRuleAuditFact(
                limit_id=self.limit.limit_id,
                limit_version=self.limit.limit_version,
                limit_hash=self.limit.limit_hash,
                limit_type=self.limit.limit_type,
                measured_value=measured,
                threshold=self.limit.threshold,
                unit=self.limit.unit,
                scope=self.limit.scope,
                scope_identity=self.limit.scope_identity,
                action=self.limit.action,
                composition=self.limit.composition,
                outcome=outcome,
                reason_code=code,
                modification=modification,
                evaluation_pass=evaluation_pass,
            ),
            safe_reason=reason,
        )


class MaxTargetPercentRule(RiskLimitRule):
    @property
    def category(self) -> RiskRuleCategory:
        return RiskRuleCategory.POSITION_EXPOSURE

    def measure(self, context: IntegratedRiskContext) -> Decimal:
        return _absolute_projected_weight(context)

    def modification(
        self, context: IntegratedRiskContext
    ) -> RiskModificationProposal | None:
        if context.order_intent.intent_type is not OrderIntentType.TARGET_PERCENT:
            return None
        return RiskModificationProposal(modified_target_percent=self.limit.threshold)


class MaxPositionWeightRule(RiskLimitRule):
    @property
    def category(self) -> RiskRuleCategory:
        return RiskRuleCategory.POSITION_EXPOSURE

    def measure(self, context: IntegratedRiskContext) -> Decimal:
        return _absolute_projected_weight(context)


class MaxGrossExposureRule(RiskLimitRule):
    @property
    def category(self) -> RiskRuleCategory:
        return RiskRuleCategory.PORTFOLIO

    def measure(self, context: IntegratedRiskContext) -> Decimal:
        equity = _positive_projected_equity(context)
        return context.projected_facts.projected_gross_exposure / equity


class MaxNetExposureRule(RiskLimitRule):
    @property
    def category(self) -> RiskRuleCategory:
        return RiskRuleCategory.PORTFOLIO

    def measure(self, context: IntegratedRiskContext) -> Decimal:
        equity = _positive_projected_equity(context)
        ratio = context.projected_facts.projected_net_exposure / equity
        if self.limit.net_exposure_semantic is NetExposureSemantic.ABSOLUTE_NET_RATIO:
            return abs(ratio)
        return ratio


class MaxOrderNotionalRule(RiskLimitRule):
    @property
    def category(self) -> RiskRuleCategory:
        return RiskRuleCategory.ORDER

    def measure(self, context: IntegratedRiskContext) -> Decimal:
        facts = context.projected_facts
        return abs(facts.quantity_delta) * facts.approved_mark


class MaxPositionNotionalRule(RiskLimitRule):
    @property
    def category(self) -> RiskRuleCategory:
        return RiskRuleCategory.POSITION_EXPOSURE

    def measure(self, context: IntegratedRiskContext) -> Decimal:
        return abs(context.projected_facts.projected_market_value)


def build_limit_rule(limit: RiskLimit) -> RiskLimitRule:
    rule_types: dict[RiskLimitType, Callable[[RiskLimit], RiskLimitRule]] = {
        RiskLimitType.MAX_TARGET_PERCENT: MaxTargetPercentRule,
        RiskLimitType.MAX_POSITION_WEIGHT: MaxPositionWeightRule,
        RiskLimitType.MAX_GROSS_EXPOSURE: MaxGrossExposureRule,
        RiskLimitType.MAX_NET_EXPOSURE: MaxNetExposureRule,
        RiskLimitType.MAX_ORDER_NOTIONAL: MaxOrderNotionalRule,
        RiskLimitType.MAX_POSITION_NOTIONAL: MaxPositionNotionalRule,
    }
    return rule_types[limit.limit_type](limit)


def evaluate_limit_rule_safely(
    rule: RiskLimitRule,
    context: IntegratedRiskContext,
    *,
    evaluation_pass: Literal[1, 2],
) -> LimitRuleResult:
    try:
        return rule.evaluate(context, evaluation_pass=evaluation_pass)
    except RiskLimitEvaluationError as error:
        return rule._result(
            measured=None,
            outcome=RiskDecisionType.REJECT,
            code=error.code,
            reason="Canonical exposure ratio is unavailable for non-positive equity.",
            evaluation_pass=evaluation_pass,
        )
    except Exception as error:
        return LimitRuleResult(
            rule=rule.identity,
            audit=LimitRuleAuditFact(
                limit_id=rule.limit.limit_id,
                limit_version=rule.limit.limit_version,
                limit_hash=rule.limit.limit_hash,
                limit_type=rule.limit.limit_type,
                measured_value=None,
                threshold=rule.limit.threshold,
                unit=rule.limit.unit,
                scope=rule.limit.scope,
                scope_identity=rule.limit.scope_identity,
                action=rule.limit.action,
                composition=rule.limit.composition,
                outcome=RiskDecisionType.REJECT,
                reason_code=RiskLimitReasonCode.LIMIT_RULE_EXCEPTION,
                evaluation_pass=evaluation_pass,
            ),
            safe_reason="Risk-limit rule raised an exception; evaluation failed safe.",
            exception_type=type(error).__name__,
            sanitized_error_fingerprint=deterministic_hash(
                {
                    "limit_hash": rule.limit.limit_hash,
                    "rule_id": rule.identity.rule_id,
                    "exception_type": type(error).__name__,
                }
            ),
        )


def aggregate_limit_results(
    results: tuple[LimitRuleResult, ...],
) -> tuple[RiskDecisionType, RiskLimitReasonCode, RiskModificationProposal | None]:
    rejects = tuple(item for item in results if item.outcome is RiskDecisionType.REJECT)
    if rejects:
        return RiskDecisionType.REJECT, rejects[0].audit.reason_code, None
    modifiers = tuple(
        item for item in results if item.outcome is RiskDecisionType.MODIFY
    )
    if not modifiers:
        return RiskDecisionType.PASS, RiskLimitReasonCode.PASS, None
    values = tuple(
        cast(RiskModificationProposal, item.modification).modified_target_percent
        for item in modifiers
    )
    if any(value is None for value in values):
        return RiskDecisionType.REJECT, RiskLimitReasonCode.MODIFICATION_CONFLICT, None
    unique = set(cast(tuple[Decimal, ...], values))
    if len(unique) == 1:
        selected = next(iter(unique))
    elif all(
        item.audit.composition is RiskLimitComposition.COMPOSABLE_UPPER_BOUND
        and item.audit.limit_type is RiskLimitType.MAX_TARGET_PERCENT
        and item.audit.unit is RiskLimitUnit.RATIO
        for item in modifiers
    ):
        selected = min(unique)
    else:
        return RiskDecisionType.REJECT, RiskLimitReasonCode.MODIFICATION_CONFLICT, None
    return (
        RiskDecisionType.MODIFY,
        modifiers[0].audit.reason_code,
        RiskModificationProposal(modified_target_percent=selected),
    )


class VersionedRiskEvaluation(DomainModel):
    evaluation_id: UUID
    order_intent_id: UUID
    original_context_hash: Sha256Hex
    effective_policy_hash: Sha256Hex
    limit_set_hash: Sha256Hex
    idempotency_key: Sha256Hex
    original_core_evaluation: CoreRiskEvaluation
    original_limit_results: tuple[LimitRuleResult, ...]
    applied_modification: RiskModificationProposal | None
    modification_applications: Literal[0, 1]
    modified_context_hash: Sha256Hex | None
    revalidation_core_evaluation: CoreRiskEvaluation | None
    revalidation_limit_results: tuple[LimitRuleResult, ...]
    final_decision: RiskDecision
    evaluation_timestamp: UtcDateTime
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        context: IntegratedRiskContext,
        policy: EffectiveRiskPolicy,
        original_core: CoreRiskEvaluation,
        original_limits: tuple[LimitRuleResult, ...],
        applied_modification: RiskModificationProposal | None,
        modified_context: IntegratedRiskContext | None,
        revalidation_core: CoreRiskEvaluation | None,
        revalidation_limits: tuple[LimitRuleResult, ...],
        final_decision: RiskDecision,
    ) -> VersionedRiskEvaluation:
        idempotency_key = deterministic_hash(
            {
                "context_idempotency_key": context.identity.idempotency_key,
                "effective_policy_hash": policy.effective_policy_hash,
            }
        )
        return _finalize(
            cls,
            {
                "order_intent_id": context.order_intent.order_intent_id,
                "original_context_hash": context.context_hash,
                "effective_policy_hash": policy.effective_policy_hash,
                "limit_set_hash": policy.limit_set.limit_set_hash,
                "idempotency_key": idempotency_key,
                "original_core_evaluation": original_core,
                "original_limit_results": original_limits,
                "applied_modification": applied_modification,
                "modification_applications": 0 if applied_modification is None else 1,
                "modified_context_hash": None
                if modified_context is None
                else modified_context.context_hash,
                "revalidation_core_evaluation": revalidation_core,
                "revalidation_limit_results": revalidation_limits,
                "final_decision": final_decision,
                "evaluation_timestamp": context.evaluation_timestamp,
            },
            "evaluation",
            EVALUATION_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        modified = self.applied_modification is not None
        if modified != (self.modification_applications == 1):
            raise ValueError("modification application count differs")
        if modified != (
            self.modified_context_hash is not None
            and self.revalidation_core_evaluation is not None
        ):
            raise ValueError("modified evaluation requires one revalidation")
        expected = _hash(self, {"evaluation_id", "evaluation_hash"})
        if self.evaluation_hash != expected or self.evaluation_id != uuid5(
            EVALUATION_NAMESPACE, expected
        ):
            raise ValueError("versioned risk evaluation identity differs")
        return self


class VersionedRiskAuditRecord(DomainModel):
    audit_id: UUID
    evaluation_id: UUID
    evaluation_hash: Sha256Hex
    order_intent_id: UUID
    effective_policy_hash: Sha256Hex
    limit_set_hash: Sha256Hex
    limit_facts: tuple[LimitRuleAuditFact, ...]
    final_risk_decision_id: UUID
    final_outcome: RiskDecisionType
    evaluation_timestamp: UtcDateTime
    audit_hash: Sha256Hex

    @classmethod
    def create(cls, evaluation: VersionedRiskEvaluation) -> VersionedRiskAuditRecord:
        facts = tuple(item.audit for item in evaluation.original_limit_results) + tuple(
            item.audit for item in evaluation.revalidation_limit_results
        )
        return _finalize(
            cls,
            {
                "evaluation_id": evaluation.evaluation_id,
                "evaluation_hash": evaluation.evaluation_hash,
                "order_intent_id": evaluation.order_intent_id,
                "effective_policy_hash": evaluation.effective_policy_hash,
                "limit_set_hash": evaluation.limit_set_hash,
                "limit_facts": facts,
                "final_risk_decision_id": evaluation.final_decision.risk_decision_id,
                "final_outcome": evaluation.final_decision.decision,
                "evaluation_timestamp": evaluation.evaluation_timestamp,
            },
            "audit",
            AUDIT_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_audit(self) -> Self:
        expected = _hash(self, {"audit_id", "audit_hash"})
        if self.audit_hash != expected or self.audit_id != uuid5(
            AUDIT_NAMESPACE, expected
        ):
            raise ValueError("versioned risk audit identity differs")
        return self


class VersionedRiskEngine:
    """Evaluate M3-04 hard rules, ordered limits, and one revalidation pass."""

    def __init__(self) -> None:
        self._evaluations: dict[str, VersionedRiskEvaluation] = {}
        self._business_contexts: dict[str, str] = {}

    @property
    def evaluation_count(self) -> int:
        return len(self._evaluations)

    def evaluate(
        self,
        *,
        authority: RiskContextRebuildAuthority,
        policy: EffectiveRiskPolicy,
    ) -> VersionedRiskEvaluation:
        context = authority.original_context
        key = deterministic_hash(
            {
                "context_idempotency_key": context.identity.idempotency_key,
                "effective_policy_hash": policy.effective_policy_hash,
            }
        )
        cached = self._evaluations.get(key)
        if cached is not None:
            return cached
        business_key = deterministic_hash(
            {
                "business_identity_key": context.identity.business_identity_key,
                "effective_policy_hash": policy.effective_policy_hash,
            }
        )
        prior_context = self._business_contexts.get(business_key)
        original_core = CoreRiskEngine(integrated_initial_rules()).evaluate(context)
        if prior_context is not None and prior_context != context.context_hash:
            result = self._terminal(
                context=context,
                policy=policy,
                original_core=original_core,
                original_limits=(),
                outcome=RiskDecisionType.REJECT,
                reason=RiskLimitReasonCode.IDEMPOTENCY_CONFLICT.value,
            )
        elif policy.base_policy.policy_hash != context.policy.policy_hash:
            result = self._terminal(
                context=context,
                policy=policy,
                original_core=original_core,
                original_limits=(),
                outcome=RiskDecisionType.REJECT,
                reason=RiskLimitReasonCode.LIMIT_POLICY_MISMATCH.value,
            )
        elif original_core.final_decision.decision is RiskDecisionType.REJECT:
            result = self._terminal(
                context=context,
                policy=policy,
                original_core=original_core,
                original_limits=(),
                outcome=RiskDecisionType.REJECT,
                reason=original_core.final_decision.reason,
            )
        else:
            original_limits = self._evaluate_limits(context, policy, 1)
            outcome, reason, proposal = aggregate_limit_results(original_limits)
            if outcome is RiskDecisionType.REJECT:
                result = self._terminal(
                    context=context,
                    policy=policy,
                    original_core=original_core,
                    original_limits=original_limits,
                    outcome=outcome,
                    reason=reason.value,
                )
            elif outcome is RiskDecisionType.PASS:
                result = self._terminal(
                    context=context,
                    policy=policy,
                    original_core=original_core,
                    original_limits=original_limits,
                    outcome=RiskDecisionType.PASS,
                    reason=RiskLimitReasonCode.PASS.value,
                )
            else:
                result = self._revalidate(
                    authority=authority,
                    policy=policy,
                    original_core=original_core,
                    original_limits=original_limits,
                    proposal=cast(RiskModificationProposal, proposal),
                )
        self._evaluations[key] = result
        self._business_contexts[business_key] = context.context_hash
        return result

    @staticmethod
    def _evaluate_limits(
        context: IntegratedRiskContext,
        policy: EffectiveRiskPolicy,
        evaluation_pass: Literal[1, 2],
    ) -> tuple[LimitRuleResult, ...]:
        return tuple(
            evaluate_limit_rule_safely(
                build_limit_rule(limit), context, evaluation_pass=evaluation_pass
            )
            for limit in policy.limit_set.limits
            if limit.enabled
        )

    def _revalidate(
        self,
        *,
        authority: RiskContextRebuildAuthority,
        policy: EffectiveRiskPolicy,
        original_core: CoreRiskEvaluation,
        original_limits: tuple[LimitRuleResult, ...],
        proposal: RiskModificationProposal,
    ) -> VersionedRiskEvaluation:
        target = proposal.modified_target_percent
        if target is None:
            return self._terminal(
                context=authority.original_context,
                policy=policy,
                original_core=original_core,
                original_limits=original_limits,
                outcome=RiskDecisionType.REJECT,
                reason=RiskLimitReasonCode.MODIFICATION_REVALIDATION_FAILED.value,
            )
        try:
            modified_context = authority.rebuild_target_percent(target)
        except ValueError:
            return self._terminal(
                context=authority.original_context,
                policy=policy,
                original_core=original_core,
                original_limits=original_limits,
                outcome=RiskDecisionType.REJECT,
                reason=RiskLimitReasonCode.MODIFICATION_REVALIDATION_FAILED.value,
            )
        revalidation_core = CoreRiskEngine(integrated_initial_rules()).evaluate(
            modified_context
        )
        revalidation_limits = self._evaluate_limits(modified_context, policy, 2)
        limit_outcome, _, _ = aggregate_limit_results(revalidation_limits)
        if (
            revalidation_core.final_decision.decision is not RiskDecisionType.PASS
            or limit_outcome is not RiskDecisionType.PASS
        ):
            final_outcome = RiskDecisionType.REJECT
            final_reason = RiskLimitReasonCode.MODIFICATION_REVALIDATION_FAILED.value
            final_proposal = None
        else:
            final_outcome = RiskDecisionType.MODIFY
            final_reason = RiskReasonCode.MODIFY.value
            final_proposal = proposal
        decision = _decision(
            context=authority.original_context,
            policy=policy,
            outcome=final_outcome,
            reason=final_reason,
            proposal=final_proposal,
        )
        return VersionedRiskEvaluation.create(
            context=authority.original_context,
            policy=policy,
            original_core=original_core,
            original_limits=original_limits,
            applied_modification=proposal,
            modified_context=modified_context,
            revalidation_core=revalidation_core,
            revalidation_limits=revalidation_limits,
            final_decision=decision,
        )

    @staticmethod
    def _terminal(
        *,
        context: IntegratedRiskContext,
        policy: EffectiveRiskPolicy,
        original_core: CoreRiskEvaluation,
        original_limits: tuple[LimitRuleResult, ...],
        outcome: RiskDecisionType,
        reason: str,
    ) -> VersionedRiskEvaluation:
        return VersionedRiskEvaluation.create(
            context=context,
            policy=policy,
            original_core=original_core,
            original_limits=original_limits,
            applied_modification=None,
            modified_context=None,
            revalidation_core=None,
            revalidation_limits=(),
            final_decision=_decision(
                context=context,
                policy=policy,
                outcome=outcome,
                reason=reason,
                proposal=None,
            ),
        )


def _positive_projected_equity(context: IntegratedRiskContext) -> Decimal:
    equity = context.projected_facts.projected_equity
    if equity <= ZERO:
        raise RiskLimitEvaluationError(RiskLimitReasonCode.INVALID_EXPOSURE_EQUITY)
    return equity


def _absolute_projected_weight(context: IntegratedRiskContext) -> Decimal:
    _positive_projected_equity(context)
    weight = context.projected_facts.projected_weight
    if weight is None:
        raise RiskLimitEvaluationError(RiskLimitReasonCode.INVALID_EXPOSURE_EQUITY)
    return abs(weight)


def _decision(
    *,
    context: IntegratedRiskContext,
    policy: EffectiveRiskPolicy,
    outcome: RiskDecisionType,
    reason: str,
    proposal: RiskModificationProposal | None,
) -> RiskDecision:
    material = {
        "context_hash": context.context_hash,
        "effective_policy_hash": policy.effective_policy_hash,
        "outcome": outcome.value,
        "reason": reason,
        "modification": None if proposal is None else proposal.model_dump(mode="json"),
    }
    return RiskDecision(
        risk_decision_id=deterministic_decision_id(material),
        order_intent_id=context.order_intent.order_intent_id,
        decision=outcome,
        timestamp=context.evaluation_timestamp,
        reason=reason,
        **({} if proposal is None else proposal.model_dump()),
    )


def _hash(value: DomainModel, exclude: set[str]) -> str:
    return deterministic_hash(value.model_dump(mode="json", exclude=exclude))


def _finalize(
    model: type[_Hashed], values: dict[str, object], prefix: str, namespace: UUID
) -> _Hashed:
    provisional_values: dict[str, Any] = {
        **values,
        f"{prefix}_id": UUID(int=0),
        f"{prefix}_hash": "0" * 64,
    }
    provisional = model.model_construct(**provisional_values)
    value_hash = _hash(
        cast(DomainModel, provisional), {f"{prefix}_id", f"{prefix}_hash"}
    )
    return model.model_validate(
        {
            **values,
            f"{prefix}_id": uuid5(namespace, value_hash),
            f"{prefix}_hash": value_hash,
        }
    )
