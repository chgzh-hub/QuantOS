"""Fixed SYNTHETIC_TEST_ONLY authorization bundles for M3-06 evidence."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from quantos.core.enums import RiskDecisionType
from quantos.core.models import RiskDecision
from quantos.risk.authorization import (
    AuthorizationExpiryBehavior,
    RiskAuthorizationBundle,
    RiskAuthorizationPolicy,
    create_risk_authorization,
)
from quantos.risk.integration import CoreRiskEngine, integrated_initial_rules
from quantos.risk.limit_engine import (
    MaxTargetPercentRule,
    VersionedRiskAuditRecord,
    VersionedRiskEngine,
    VersionedRiskEvaluation,
    evaluate_limit_rule_safely,
)
from quantos.risk.limit_models import (
    RiskLimitAction,
    RiskLimitReasonCode,
    RiskLimitType,
)
from quantos.risk.limit_synthetic import (
    SYNTHETIC_LIMIT_NOW,
    build_synthetic_limit_authority,
    p0_no_exposure_limits,
    p2_modify_limits,
    synthetic_effective_policy,
    synthetic_limit,
    synthetic_limit_set,
)
from quantos.risk.models import deterministic_decision_id

SyntheticAuthorizationFixture = Literal["pass", "modify", "reject", "exception"]
SYNTHETIC_AUTHORIZATION_FIXTURE_REGISTRY: tuple[SyntheticAuthorizationFixture, ...] = (
    "pass",
    "modify",
    "reject",
    "exception",
)


class _ExplodingAuthorizationLimitRule(MaxTargetPercentRule):
    def measure(self, context: object) -> Decimal:
        raise RuntimeError("sensitive synthetic detail must not be persisted")


def m3_testing_authorization_policy(
    *, ttl_seconds: int | None = None
) -> RiskAuthorizationPolicy:
    return RiskAuthorizationPolicy.create_testing(
        version="1.0.0" if ttl_seconds is None else "1.1.0",
        created_at=SYNTHETIC_LIMIT_NOW,
        expiry_behavior=(
            AuthorizationExpiryBehavior.NO_EXPIRY
            if ttl_seconds is None
            else AuthorizationExpiryBehavior.FIXED_TTL
        ),
        ttl_seconds=ttl_seconds,
    )


def synthetic_authorization_bundle(
    fixture: SyntheticAuthorizationFixture,
    *,
    ttl_seconds: int | None = None,
) -> RiskAuthorizationBundle:
    if fixture not in SYNTHETIC_AUTHORIZATION_FIXTURE_REGISTRY:
        raise ValueError("unknown M3-06 synthetic authorization fixture")
    target = Decimal("0.8") if fixture != "pass" else Decimal("0.5")
    authority = build_synthetic_limit_authority(f"m3-06-{fixture}", target=target)
    if fixture == "pass":
        effective_policy = p0_no_exposure_limits()
    elif fixture == "modify":
        effective_policy = p2_modify_limits()
    else:
        limit = synthetic_limit(
            RiskLimitType.MAX_TARGET_PERCENT,
            "0.60",
            action=RiskLimitAction.REJECT,
            name=f"m3-06-{fixture}-limit",
        )
        effective_policy = synthetic_effective_policy(
            synthetic_limit_set((limit,), name=f"M3-06-{fixture}"),
            base_policy=authority.original_context.policy,
        )
    if fixture == "exception":
        evaluation = _exception_evaluation(authority, effective_policy)
    else:
        evaluation = VersionedRiskEngine().evaluate(
            authority=authority, policy=effective_policy
        )
    audit = VersionedRiskAuditRecord.create(evaluation)
    authorization = create_risk_authorization(
        context=authority.original_context,
        effective_policy=effective_policy,
        evaluation=evaluation,
        audit_record=audit,
        authorization_policy=m3_testing_authorization_policy(ttl_seconds=ttl_seconds),
    )
    return RiskAuthorizationBundle(
        evaluation=evaluation,
        audit_record=audit,
        authorization=authorization,
    )


def _exception_evaluation(authority: object, policy: object) -> VersionedRiskEvaluation:
    from quantos.risk.limit_engine import RiskContextRebuildAuthority
    from quantos.risk.limit_models import EffectiveRiskPolicy

    typed_authority = RiskContextRebuildAuthority.model_validate(authority)
    typed_policy = EffectiveRiskPolicy.model_validate(policy)
    context = typed_authority.original_context
    original_core = CoreRiskEngine(integrated_initial_rules()).evaluate(context)
    limit = typed_policy.limit_set.limits[0]
    result = evaluate_limit_rule_safely(
        _ExplodingAuthorizationLimitRule(limit), context, evaluation_pass=1
    )
    reason = RiskLimitReasonCode.LIMIT_RULE_EXCEPTION.value
    decision = RiskDecision(
        risk_decision_id=deterministic_decision_id(
            {
                "context_hash": context.context_hash,
                "effective_policy_hash": typed_policy.effective_policy_hash,
                "outcome": RiskDecisionType.REJECT.value,
                "reason": reason,
            }
        ),
        order_intent_id=context.order_intent.order_intent_id,
        decision=RiskDecisionType.REJECT,
        timestamp=context.evaluation_timestamp,
        reason=reason,
    )
    return VersionedRiskEvaluation.create(
        context=context,
        policy=typed_policy,
        original_core=original_core,
        original_limits=(result,),
        applied_modification=None,
        modified_context=None,
        revalidation_core=None,
        revalidation_limits=(),
        final_decision=decision,
    )
