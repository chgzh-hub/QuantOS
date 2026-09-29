"""Fixed SYNTHETIC_TEST_ONLY evidence for M3-05 risk limits."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal, cast
from uuid import UUID

from quantos.core.enums import OrderIntentType, Side
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.risk.enums import KillSwitch
from quantos.risk.integration import IntegratedRiskPolicy, RiskOperationalState
from quantos.risk.integration_synthetic import (
    _build,
    _intent,
    _market,
    _state,
    _valuation,
    m3_integrated_testing_policy,
)
from quantos.risk.limit_engine import (
    MaxTargetPercentRule,
    RiskContextRebuildAuthority,
    VersionedRiskAuditRecord,
    VersionedRiskEngine,
    evaluate_limit_rule_safely,
)
from quantos.risk.limit_models import (
    EffectiveRiskPolicy,
    NetExposureSemantic,
    RiskLimit,
    RiskLimitAction,
    RiskLimitComposition,
    RiskLimitReasonCode,
    RiskLimitScope,
    RiskLimitSet,
    RiskLimitType,
    RiskLimitUnit,
    RiskPolicyAmendment,
)

SYNTHETIC_LIMIT_NOW = datetime(2026, 9, 29, 13, tzinfo=timezone.utc)
SYNTHETIC_LIMIT_NAMESPACE = UUID("f598df77-d0d9-5f87-b0f9-61a8b1c71a73")
SYNTHETIC_LIMIT_FIXTURE_REGISTRY = (
    "target_under_limit",
    "target_equal_limit",
    "target_over_reject",
    "target_over_modify",
    "modified_target_revalidation",
    "hard_reject_kill_switch",
    "position_weight_under",
    "position_weight_equal",
    "position_weight_over",
    "gross_exposure_under",
    "gross_exposure_equal",
    "gross_exposure_over",
    "net_exposure_under",
    "net_exposure_equal",
    "net_exposure_over",
    "order_notional_under",
    "order_notional_equal",
    "order_notional_over",
    "position_notional_under",
    "position_notional_equal",
    "position_notional_over",
    "zero_equity_fail_safe",
    "negative_equity_fail_safe",
    "same_field_same_value",
    "modification_conflict",
    "composable_upper_bounds",
    "changed_limit_set_identity",
    "exact_repeat",
    "rule_exception_fail_safe",
    "cash_hard_reject",
    "deterministic_replay",
)


class SyntheticLimitOutcome(DomainModel):
    fixture: str
    status: Literal["PASS", "MODIFY", "REJECT"]
    reason_code: str
    effective_policy_hash: Sha256Hex
    evaluation_hash: Sha256Hex | None
    audit_hash: Sha256Hex | None


def synthetic_limit(
    limit_type: RiskLimitType,
    threshold: str,
    *,
    name: str | None = None,
    action: RiskLimitAction = RiskLimitAction.REJECT,
    composition: RiskLimitComposition = RiskLimitComposition.NONE,
) -> RiskLimit:
    scope = (
        RiskLimitScope.PORTFOLIO
        if limit_type
        in {
            RiskLimitType.MAX_GROSS_EXPOSURE,
            RiskLimitType.MAX_NET_EXPOSURE,
        }
        else RiskLimitScope.INSTRUMENT
        if limit_type
        in {
            RiskLimitType.MAX_TARGET_PERCENT,
            RiskLimitType.MAX_POSITION_WEIGHT,
            RiskLimitType.MAX_POSITION_NOTIONAL,
        }
        else RiskLimitScope.GLOBAL
    )
    unit = (
        RiskLimitUnit.NOTIONAL
        if limit_type
        in {
            RiskLimitType.MAX_ORDER_NOTIONAL,
            RiskLimitType.MAX_POSITION_NOTIONAL,
        }
        else RiskLimitUnit.RATIO
    )
    reason = {
        RiskLimitType.MAX_TARGET_PERCENT: (
            RiskLimitReasonCode.TARGET_PERCENT_LIMIT_EXCEEDED
        ),
        RiskLimitType.MAX_POSITION_WEIGHT: (
            RiskLimitReasonCode.POSITION_WEIGHT_LIMIT_EXCEEDED
        ),
        RiskLimitType.MAX_GROSS_EXPOSURE: (
            RiskLimitReasonCode.GROSS_EXPOSURE_LIMIT_EXCEEDED
        ),
        RiskLimitType.MAX_NET_EXPOSURE: RiskLimitReasonCode.NET_EXPOSURE_LIMIT_EXCEEDED,
        RiskLimitType.MAX_ORDER_NOTIONAL: (
            RiskLimitReasonCode.ORDER_NOTIONAL_LIMIT_EXCEEDED
        ),
        RiskLimitType.MAX_POSITION_NOTIONAL: (
            RiskLimitReasonCode.POSITION_NOTIONAL_LIMIT_EXCEEDED
        ),
    }[limit_type]
    return RiskLimit.create_testing(
        name=name or limit_type.value,
        version="1.0.0",
        limit_type=limit_type,
        scope=scope,
        scope_identity="AAA" if scope is RiskLimitScope.INSTRUMENT else None,
        threshold=Decimal(threshold),
        unit=unit,
        action=action,
        composition=composition,
        net_exposure_semantic=(
            NetExposureSemantic.ABSOLUTE_NET_RATIO
            if limit_type is RiskLimitType.MAX_NET_EXPOSURE
            else None
        ),
        reason_code=reason,
        created_at=SYNTHETIC_LIMIT_NOW,
    )


def synthetic_limit_set(
    limits: tuple[RiskLimit, ...], *, version: str = "1.0.0", name: str = "P0"
) -> RiskLimitSet:
    return RiskLimitSet.create_testing(
        version=version,
        name=f"{name} SYNTHETIC_TEST_ONLY",
        limits=limits,
        created_at=SYNTHETIC_LIMIT_NOW,
    )


def synthetic_effective_policy(
    limit_set: RiskLimitSet,
    *,
    before: RiskLimitSet | None = None,
    base_policy: IntegratedRiskPolicy | None = None,
) -> EffectiveRiskPolicy:
    base = base_policy or m3_integrated_testing_policy()
    amendments: tuple[RiskPolicyAmendment, ...] = ()
    if before is not None:
        amendments = (
            RiskPolicyAmendment.create_testing(
                version=limit_set.version,
                base_policy_hash=base.policy_hash,
                before=before,
                after=limit_set,
                created_at=SYNTHETIC_LIMIT_NOW,
            ),
        )
    return EffectiveRiskPolicy.create_testing(
        version=limit_set.version,
        base_policy=base,
        limit_set=limit_set,
        amendments=amendments,
        created_at=SYNTHETIC_LIMIT_NOW,
    )


def p0_no_exposure_limits() -> EffectiveRiskPolicy:
    return synthetic_effective_policy(synthetic_limit_set((), name="P0"))


def p1_reject_limits() -> EffectiveRiskPolicy:
    before = p0_no_exposure_limits().limit_set
    limits = (
        synthetic_limit(RiskLimitType.MAX_TARGET_PERCENT, "0.60"),
        synthetic_limit(RiskLimitType.MAX_POSITION_WEIGHT, "0.60"),
        synthetic_limit(RiskLimitType.MAX_GROSS_EXPOSURE, "0.80"),
        synthetic_limit(RiskLimitType.MAX_NET_EXPOSURE, "0.80"),
        synthetic_limit(RiskLimitType.MAX_ORDER_NOTIONAL, "600"),
        synthetic_limit(RiskLimitType.MAX_POSITION_NOTIONAL, "600"),
    )
    return synthetic_effective_policy(
        synthetic_limit_set(limits, version="1.1.0", name="P1"), before=before
    )


def p2_modify_limits() -> EffectiveRiskPolicy:
    before = p0_no_exposure_limits().limit_set
    limit = synthetic_limit(
        RiskLimitType.MAX_TARGET_PERCENT,
        "0.60",
        action=RiskLimitAction.MODIFY,
    )
    return synthetic_effective_policy(
        synthetic_limit_set((limit,), version="1.2.0", name="P2"), before=before
    )


def build_synthetic_limit_authority(
    name: str,
    *,
    target: Decimal = Decimal("0.5"),
    cash: Decimal = Decimal("1000"),
    quantity: Decimal = Decimal("0"),
    commission: Decimal = Decimal("0"),
    active_kill_switches: tuple[KillSwitch, ...] = (),
    intent_type: OrderIntentType = OrderIntentType.TARGET_PERCENT,
    side: Side = Side.BUY,
) -> RiskContextRebuildAuthority:
    state = _state(cash=cash, quantity=quantity)
    market = _market()
    valuation = _valuation(state, market)
    intent = _intent(name=name, intent_type=intent_type, side=side, value=target)
    context = _build(
        source=intent,
        state=state,
        valuation=valuation,
        market=market,
        policy=m3_integrated_testing_policy(commission=commission),
        operational=RiskOperationalState.create(
            active_kill_switches=active_kill_switches
        ),
        evaluation_timestamp=SYNTHETIC_LIMIT_NOW,
    )
    return RiskContextRebuildAuthority(
        original_context=context,
        accounting_state=state,
        valuation=valuation,
        market_context=market,
    )


def run_synthetic_limit_fixture(name: str) -> SyntheticLimitOutcome:
    if name not in SYNTHETIC_LIMIT_FIXTURE_REGISTRY:
        raise ValueError("unknown M3-05 synthetic fixture")
    if name in {"zero_equity_fail_safe", "negative_equity_fail_safe"}:
        return _run_invalid_equity(name)
    if name == "rule_exception_fail_safe":
        return _run_rule_exception(name)

    target = Decimal("0.5")
    limit_type = RiskLimitType.MAX_TARGET_PERCENT
    threshold = "0.60"
    action = RiskLimitAction.REJECT
    composition = RiskLimitComposition.NONE
    limits: tuple[RiskLimit, ...]
    kill_switches: tuple[KillSwitch, ...] = ()
    cash = Decimal("1000")
    commission = Decimal("0")

    if "equal" in name:
        target = Decimal("0.6")
    elif "over" in name or name in {
        "target_over_modify",
        "modified_target_revalidation",
        "same_field_same_value",
        "modification_conflict",
        "composable_upper_bounds",
    }:
        target = Decimal("0.8")
    if name.startswith("position_weight"):
        limit_type = RiskLimitType.MAX_POSITION_WEIGHT
    elif name.startswith("gross_exposure"):
        limit_type = RiskLimitType.MAX_GROSS_EXPOSURE
    elif name.startswith("net_exposure"):
        limit_type = RiskLimitType.MAX_NET_EXPOSURE
    elif name.startswith("order_notional"):
        limit_type = RiskLimitType.MAX_ORDER_NOTIONAL
        threshold = "600"
    elif name.startswith("position_notional"):
        limit_type = RiskLimitType.MAX_POSITION_NOTIONAL
        threshold = "600"
    if name in {"target_over_modify", "modified_target_revalidation"}:
        action = RiskLimitAction.MODIFY
    if name == "hard_reject_kill_switch":
        target = Decimal("0.8")
        action = RiskLimitAction.MODIFY
        kill_switches = (KillSwitch.STOP_NEW_ORDERS,)
    if name == "cash_hard_reject":
        target = Decimal("1")
        action = RiskLimitAction.MODIFY
        cash = Decimal("100")
        commission = Decimal("1")

    primary = synthetic_limit(
        limit_type,
        threshold,
        action=action,
        composition=composition,
        name=f"{name}-primary",
    )
    limits = (primary,)
    if name == "same_field_same_value":
        limits = (
            synthetic_limit(
                RiskLimitType.MAX_TARGET_PERCENT,
                "0.60",
                name="same-a",
                action=RiskLimitAction.MODIFY,
            ),
            synthetic_limit(
                RiskLimitType.MAX_TARGET_PERCENT,
                "0.60",
                name="same-b",
                action=RiskLimitAction.MODIFY,
            ),
        )
    elif name == "modification_conflict":
        limits = (
            synthetic_limit(
                RiskLimitType.MAX_TARGET_PERCENT,
                "0.60",
                name="conflict-a",
                action=RiskLimitAction.MODIFY,
            ),
            synthetic_limit(
                RiskLimitType.MAX_TARGET_PERCENT,
                "0.50",
                name="conflict-b",
                action=RiskLimitAction.MODIFY,
            ),
        )
    elif name == "composable_upper_bounds":
        limits = tuple(
            synthetic_limit(
                RiskLimitType.MAX_TARGET_PERCENT,
                value,
                name=f"composable-{value}",
                action=RiskLimitAction.MODIFY,
                composition=RiskLimitComposition.COMPOSABLE_UPPER_BOUND,
            )
            for value in ("0.70", "0.60")
        )

    limit_set = synthetic_limit_set(limits, name=name)
    authority = build_synthetic_limit_authority(
        name,
        target=target,
        cash=cash,
        commission=commission,
        active_kill_switches=kill_switches,
    )
    policy = synthetic_effective_policy(
        limit_set, base_policy=authority.original_context.policy
    )
    engine = VersionedRiskEngine()
    evaluation = engine.evaluate(authority=authority, policy=policy)
    if name == "exact_repeat":
        repeat = engine.evaluate(authority=authority, policy=policy)
        if repeat is not evaluation or engine.evaluation_count != 1:
            raise AssertionError("M3-05 exact repeat was not idempotent")
    if name == "deterministic_replay":
        replay = VersionedRiskEngine().evaluate(authority=authority, policy=policy)
        if replay != evaluation:
            raise AssertionError("M3-05 deterministic replay differs")
    if name == "changed_limit_set_identity":
        changed = synthetic_effective_policy(
            synthetic_limit_set(
                (synthetic_limit(RiskLimitType.MAX_TARGET_PERCENT, "0.55"),),
                name="changed-limit-set",
            )
        )
        if changed.effective_policy_hash == policy.effective_policy_hash:
            raise AssertionError("changed limit set retained stale policy identity")
    audit = VersionedRiskAuditRecord.create(evaluation)
    return SyntheticLimitOutcome(
        fixture=name,
        status=cast(
            Literal["PASS", "MODIFY", "REJECT"],
            evaluation.final_decision.decision.value.upper(),
        ),
        reason_code=evaluation.final_decision.reason,
        effective_policy_hash=policy.effective_policy_hash,
        evaluation_hash=evaluation.evaluation_hash,
        audit_hash=audit.audit_hash,
    )


def run_synthetic_limit_fixture_registry() -> tuple[SyntheticLimitOutcome, ...]:
    return tuple(
        run_synthetic_limit_fixture(name) for name in SYNTHETIC_LIMIT_FIXTURE_REGISTRY
    )


def _run_invalid_equity(name: str) -> SyntheticLimitOutcome:
    policy = p1_reject_limits()
    context = build_synthetic_limit_authority(name).original_context
    equity = Decimal("0") if name.startswith("zero") else Decimal("-1")
    invalid_facts = context.projected_facts.model_copy(
        update={"projected_equity": equity, "projected_weight": None}
    )
    invalid = context.model_copy(update={"projected_facts": invalid_facts})
    result = evaluate_limit_rule_safely(
        MaxTargetPercentRule(policy.limit_set.limits[0]), invalid, evaluation_pass=1
    )
    return SyntheticLimitOutcome(
        fixture=name,
        status="REJECT",
        reason_code=result.audit.reason_code.value,
        effective_policy_hash=policy.effective_policy_hash,
        evaluation_hash=None,
        audit_hash=None,
    )


class _ExplodingTargetRule(MaxTargetPercentRule):
    def measure(self, context: object) -> Decimal:
        raise RuntimeError("sensitive exception detail must not escape")


def _run_rule_exception(name: str) -> SyntheticLimitOutcome:
    policy = p1_reject_limits()
    context = build_synthetic_limit_authority(name).original_context
    result = evaluate_limit_rule_safely(
        _ExplodingTargetRule(policy.limit_set.limits[0]), context, evaluation_pass=1
    )
    return SyntheticLimitOutcome(
        fixture=name,
        status="REJECT",
        reason_code=result.audit.reason_code.value,
        effective_policy_hash=policy.effective_policy_hash,
        evaluation_hash=None,
        audit_hash=None,
    )
