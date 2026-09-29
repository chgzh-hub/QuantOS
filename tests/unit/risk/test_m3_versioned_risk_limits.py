"""M3-05 versioned risk limits, rule behavior, and artifact governance."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from quantos.core.enums import RiskDecisionType
from quantos.risk.limit_artifacts import (
    M3RiskLimitArtifactStore,
    M3RiskLimitFrameworkArchitecture,
    M3RiskPolicyVersioningDecision,
    M3VersionedRiskPolicyEvaluation,
    RiskLimitArtifactError,
    zero_risk_limit_side_effect_audit,
)
from quantos.risk.limit_engine import (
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
    RiskPolicyDiff,
)
from quantos.risk.limit_synthetic import (
    SYNTHETIC_LIMIT_FIXTURE_REGISTRY,
    _ExplodingTargetRule,
    build_synthetic_limit_authority,
    p0_no_exposure_limits,
    p1_reject_limits,
    p2_modify_limits,
    run_synthetic_limit_fixture,
    run_synthetic_limit_fixture_registry,
    synthetic_effective_policy,
    synthetic_limit,
    synthetic_limit_set,
)


def test_risk_limit_is_immutable_and_deterministic() -> None:
    first = synthetic_limit(RiskLimitType.MAX_TARGET_PERCENT, "0.60")
    second = synthetic_limit(RiskLimitType.MAX_TARGET_PERCENT, "0.60")
    assert first == second
    assert first.limit_hash == second.limit_hash
    with pytest.raises(ValidationError):
        first.threshold = Decimal("0.50")


@pytest.mark.parametrize(
    ("updates", "message"),
    [
        ({"unit": RiskLimitUnit.NOTIONAL}, "unit or reason"),
        ({"scope": RiskLimitScope.PORTFOLIO}, "INSTRUMENT"),
        ({"scope_identity": None}, "scope identity"),
        ({"threshold": Decimal("1.01")}, "within 0..1"),
        (
            {"net_exposure_semantic": NetExposureSemantic.ABSOLUTE_NET_RATIO},
            "required only",
        ),
    ],
)
def test_risk_limit_validation_is_fail_closed(
    updates: dict[str, object], message: str
) -> None:
    source = synthetic_limit(RiskLimitType.MAX_TARGET_PERCENT, "0.60")
    with pytest.raises(ValidationError, match=message):
        RiskLimit.model_validate({**source.model_dump(), **updates})


def test_modify_and_composition_require_unique_target_cap() -> None:
    source = synthetic_limit(RiskLimitType.MAX_POSITION_WEIGHT, "0.60")
    with pytest.raises(ValidationError, match="only target-percent"):
        RiskLimit.model_validate(
            {**source.model_dump(), "action": RiskLimitAction.MODIFY}
        )
    with pytest.raises(ValidationError, match="upper-bound composition"):
        RiskLimit.model_validate(
            {
                **source.model_dump(),
                "composition": RiskLimitComposition.COMPOSABLE_UPPER_BOUND,
            }
        )


def test_limit_set_preserves_explicit_order_and_unique_names() -> None:
    first = synthetic_limit(RiskLimitType.MAX_TARGET_PERCENT, "0.60", name="first")
    second = synthetic_limit(RiskLimitType.MAX_POSITION_WEIGHT, "0.60", name="second")
    limit_set = synthetic_limit_set((second, first))
    assert tuple(item.name for item in limit_set.limits) == ("second", "first")
    assert limit_set.ordered_limit_identities == (second.identity, first.identity)
    with pytest.raises(ValidationError, match="unique"):
        RiskLimitSet.create_testing(
            version="1.0.0",
            name="duplicate SYNTHETIC_TEST_ONLY",
            limits=(first, first),
            created_at=first.created_at,
        )


def test_policy_diff_reports_threshold_action_scope_and_add_remove() -> None:
    original = synthetic_limit(
        RiskLimitType.MAX_ORDER_NOTIONAL, "600", name="order-cap"
    )
    changed = RiskLimit.create_testing(
        name="order-cap",
        version="2.0.0",
        limit_type=RiskLimitType.MAX_ORDER_NOTIONAL,
        scope=RiskLimitScope.STRATEGY,
        scope_identity="strategy-a",
        threshold=Decimal("500"),
        unit=RiskLimitUnit.NOTIONAL,
        action=RiskLimitAction.REJECT,
        reason_code=RiskLimitReasonCode.ORDER_NOTIONAL_LIMIT_EXCEEDED,
        created_at=original.created_at,
    )
    added = synthetic_limit(RiskLimitType.MAX_TARGET_PERCENT, "0.60", name="target-cap")
    before = synthetic_limit_set((original,), name="before")
    after = synthetic_limit_set((changed, added), version="2.0.0", name="after")
    diff = RiskPolicyDiff.compare(before, after)
    assert diff.added_limits == (added.identity,)
    assert not diff.removed_limits
    assert diff.changed_limits[0].changed_fields == (
        "scope",
        "scope_identity",
        "threshold",
    )


def test_amendment_and_effective_policy_are_append_only_authorities() -> None:
    p0 = p0_no_exposure_limits()
    p1 = p1_reject_limits()
    amendment = p1.amendments[0]
    assert amendment.policy_diff.from_limit_set_hash == p0.limit_set.limit_set_hash
    assert amendment.policy_diff.to_limit_set_hash == p1.limit_set.limit_set_hash
    assert p1.base_policy.policy_hash == p0.base_policy.policy_hash
    assert p1.effective_policy_hash != p0.effective_policy_hash
    with pytest.raises(ValidationError):
        p1.limit_set = p0.limit_set


def test_effective_policy_rejects_wrong_base_or_final_limit_set() -> None:
    p0 = p0_no_exposure_limits()
    p1 = p1_reject_limits()
    amendment = RiskPolicyAmendment.create_testing(
        version="1.1.0",
        base_policy_hash="f" * 64,
        before=p0.limit_set,
        after=p1.limit_set,
        created_at=p1.created_at,
    )
    with pytest.raises(ValidationError, match="base policy"):
        EffectiveRiskPolicy.create_testing(
            version="2.0.0",
            base_policy=p0.base_policy,
            limit_set=p1.limit_set,
            amendments=(amendment,),
            created_at=p1.created_at,
        )
    with pytest.raises(ValidationError, match="effective limit set"):
        EffectiveRiskPolicy.create_testing(
            version="2.0.0",
            base_policy=p0.base_policy,
            limit_set=p0.limit_set,
            amendments=p1.amendments,
            created_at=p1.created_at,
        )


@pytest.mark.parametrize(
    ("fixture", "expected"),
    [
        ("target_under_limit", "PASS"),
        ("target_equal_limit", "PASS"),
        ("target_over_reject", "REJECT"),
        ("target_over_modify", "MODIFY"),
        ("position_weight_under", "PASS"),
        ("position_weight_equal", "PASS"),
        ("position_weight_over", "REJECT"),
        ("gross_exposure_under", "PASS"),
        ("gross_exposure_equal", "PASS"),
        ("gross_exposure_over", "REJECT"),
        ("net_exposure_under", "PASS"),
        ("net_exposure_equal", "PASS"),
        ("net_exposure_over", "REJECT"),
        ("order_notional_under", "PASS"),
        ("order_notional_equal", "PASS"),
        ("order_notional_over", "REJECT"),
        ("position_notional_under", "PASS"),
        ("position_notional_equal", "PASS"),
        ("position_notional_over", "REJECT"),
    ],
)
def test_limit_boundaries(fixture: str, expected: str) -> None:
    assert run_synthetic_limit_fixture(fixture).status == expected


def test_modify_uses_exact_cap_and_one_revalidation() -> None:
    authority = build_synthetic_limit_authority(
        "exact-modification", target=Decimal("0.8")
    )
    evaluation = VersionedRiskEngine().evaluate(
        authority=authority, policy=p2_modify_limits()
    )
    assert evaluation.final_decision.decision is RiskDecisionType.MODIFY
    assert evaluation.final_decision.modified_target_percent == Decimal("0.60")
    assert evaluation.final_decision.order_intent_id == (
        authority.original_context.order_intent.order_intent_id
    )
    assert evaluation.modification_applications == 1
    assert evaluation.revalidation_core_evaluation is not None
    assert evaluation.revalidation_core_evaluation.final_decision.decision is (
        RiskDecisionType.PASS
    )
    assert all(
        result.outcome is RiskDecisionType.PASS
        for result in evaluation.revalidation_limit_results
    )


@pytest.mark.parametrize(
    ("fixture", "status"),
    [
        ("same_field_same_value", "MODIFY"),
        ("modification_conflict", "REJECT"),
        ("composable_upper_bounds", "MODIFY"),
    ],
)
def test_modification_aggregation(fixture: str, status: str) -> None:
    assert run_synthetic_limit_fixture(fixture).status == status


def test_composable_upper_bound_selects_most_restrictive_value() -> None:
    limits = tuple(
        synthetic_limit(
            RiskLimitType.MAX_TARGET_PERCENT,
            value,
            name=f"cap-{value}",
            action=RiskLimitAction.MODIFY,
            composition=RiskLimitComposition.COMPOSABLE_UPPER_BOUND,
        )
        for value in ("0.70", "0.60")
    )
    authority = build_synthetic_limit_authority(
        "composable-detail", target=Decimal("0.8")
    )
    evaluation = VersionedRiskEngine().evaluate(
        authority=authority,
        policy=synthetic_effective_policy(synthetic_limit_set(limits)),
    )
    assert evaluation.final_decision.modified_target_percent == Decimal("0.60")


def test_zero_and_negative_equity_fail_safe_without_fake_ratio() -> None:
    for fixture in ("zero_equity_fail_safe", "negative_equity_fail_safe"):
        outcome = run_synthetic_limit_fixture(fixture)
        assert outcome.status == "REJECT"
        assert outcome.reason_code == RiskLimitReasonCode.INVALID_EXPOSURE_EQUITY


def test_rule_exception_is_sanitized_and_fails_safe() -> None:
    policy = p1_reject_limits()
    context = build_synthetic_limit_authority("exception-detail").original_context
    result = evaluate_limit_rule_safely(
        _ExplodingTargetRule(policy.limit_set.limits[0]), context, evaluation_pass=1
    )
    serialized = result.model_dump_json()
    assert result.outcome is RiskDecisionType.REJECT
    assert result.audit.reason_code is RiskLimitReasonCode.LIMIT_RULE_EXCEPTION
    assert result.exception_type == "RuntimeError"
    assert "sensitive exception detail" not in serialized


def test_hard_rules_cannot_be_rescued_by_limit_modify() -> None:
    kill = run_synthetic_limit_fixture("hard_reject_kill_switch")
    cash = run_synthetic_limit_fixture("cash_hard_reject")
    assert (kill.status, kill.reason_code) == ("REJECT", "KILL_SWITCH_ACTIVE")
    assert (cash.status, cash.reason_code) == ("REJECT", "CASH_INSUFFICIENT")


def test_exact_repeat_is_cached_and_policy_change_invalidates_identity() -> None:
    authority = build_synthetic_limit_authority("cache", target=Decimal("0.5"))
    engine = VersionedRiskEngine()
    first_policy = synthetic_effective_policy(
        synthetic_limit_set(
            (synthetic_limit(RiskLimitType.MAX_TARGET_PERCENT, "0.60"),)
        )
    )
    changed_policy = synthetic_effective_policy(
        synthetic_limit_set(
            (synthetic_limit(RiskLimitType.MAX_TARGET_PERCENT, "0.55"),),
            version="2.0.0",
        )
    )
    first = engine.evaluate(authority=authority, policy=first_policy)
    repeat = engine.evaluate(authority=authority, policy=first_policy)
    changed = engine.evaluate(authority=authority, policy=changed_policy)
    assert repeat is first
    assert engine.evaluation_count == 2
    assert changed.evaluation_hash != first.evaluation_hash
    assert changed.effective_policy_hash != first.effective_policy_hash


def test_limit_audit_preserves_exact_limit_provenance() -> None:
    authority = build_synthetic_limit_authority(
        "audit-provenance", target=Decimal("0.8")
    )
    policy = p2_modify_limits()
    evaluation = VersionedRiskEngine().evaluate(authority=authority, policy=policy)
    audit = VersionedRiskAuditRecord.create(evaluation)
    fact = audit.limit_facts[0]
    limit = policy.limit_set.limits[0]
    assert fact.limit_id == limit.limit_id
    assert fact.limit_version == limit.limit_version
    assert fact.limit_hash == limit.limit_hash
    assert fact.threshold == limit.threshold
    assert fact.scope == limit.scope
    assert fact.action == limit.action
    assert fact.modification is not None


def test_synthetic_registry_is_complete_and_deterministic() -> None:
    first = run_synthetic_limit_fixture_registry()
    second = run_synthetic_limit_fixture_registry()
    assert len(first) >= 21
    assert first == second
    assert tuple(item.fixture for item in first) == SYNTHETIC_LIMIT_FIXTURE_REGISTRY
    assert {item.status for item in first} == {"PASS", "MODIFY", "REJECT"}


def test_p0_p1_p2_are_testing_only_and_have_distinct_identity() -> None:
    policies = (p0_no_exposure_limits(), p1_reject_limits(), p2_modify_limits())
    assert all(policy.authority == "SYNTHETIC_TEST_ONLY" for policy in policies)
    assert all(policy.status.value == "testing" for policy in policies)
    assert len({policy.effective_policy_hash for policy in policies}) == 3


def _write_artifact_set(root: Path) -> M3RiskLimitArtifactStore:
    architecture = M3RiskLimitFrameworkArchitecture.create()
    evaluation = M3VersionedRiskPolicyEvaluation.create(architecture)
    decision = M3RiskPolicyVersioningDecision.create(architecture, evaluation)
    store = M3RiskLimitArtifactStore(root)
    store.write_architecture(architecture)
    store.write_evaluation(evaluation)
    store.write_decision(decision)
    return store


def test_artifacts_reload_with_exact_identity(tmp_path: Path) -> None:
    store = _write_artifact_set(tmp_path)
    assert store.is_complete()
    assert store.load_evaluation().state == ("M3_VERSIONED_RISK_LIMIT_FRAMEWORK_READY")
    assert store.load_decision().production_risk_limit_values_defined == "NO"
    assert store.load_evaluation().zero_side_effect_audit == (
        zero_risk_limit_side_effect_audit()
    )


def test_artifact_tamper_and_identity_conflict_fail_closed(tmp_path: Path) -> None:
    store = _write_artifact_set(tmp_path)
    payload = json.loads(store.evaluation_path.read_text())
    payload["state"] = "tampered"
    store.evaluation_path.write_text(json.dumps(payload))
    with pytest.raises(RiskLimitArtifactError):
        store.load_evaluation()
    with pytest.raises(RiskLimitArtifactError, match="identity conflict"):
        store.write_evaluation(
            M3VersionedRiskPolicyEvaluation.create(
                M3RiskLimitFrameworkArchitecture.create()
            )
        )


def test_no_production_threshold_provider_broker_or_2027_authority() -> None:
    architecture = M3RiskLimitFrameworkArchitecture.create()
    evaluation = M3VersionedRiskPolicyEvaluation.create(architecture)
    decision = M3RiskPolicyVersioningDecision.create(architecture, evaluation)
    assert evaluation.production_risk_limit_values_defined == "NO"
    assert evaluation.zero_side_effect_audit.provider_calls == 0
    assert evaluation.zero_side_effect_audit.broker_calls == 0
    assert evaluation.zero_side_effect_audit.future_2027_access == 0
    assert decision.future_2027_status == "NOT_FETCHED / NOT_OBSERVED"
    assert decision.execution_authorization == "NOT_GRANTED"
    assert architecture.database_migration == "NONE"


def test_risk_context_rebuild_authority_rejects_mismatched_inputs() -> None:
    first = build_synthetic_limit_authority("authority-one")
    second = build_synthetic_limit_authority("authority-two", cash=Decimal("2000"))
    with pytest.raises(ValidationError, match="authority differs"):
        RiskContextRebuildAuthority(
            original_context=first.original_context,
            accounting_state=second.accounting_state,
            valuation=first.valuation,
            market_context=first.market_context,
        )


def test_policy_amendment_hash_is_deterministic() -> None:
    before = p0_no_exposure_limits().limit_set
    after = p1_reject_limits().limit_set
    first = RiskPolicyAmendment.create_testing(
        version="1.1.0",
        base_policy_hash=p0_no_exposure_limits().base_policy.policy_hash,
        before=before,
        after=after,
        created_at=after.created_at,
    )
    second = RiskPolicyAmendment.create_testing(
        version="1.1.0",
        base_policy_hash=p0_no_exposure_limits().base_policy.policy_hash,
        before=before,
        after=after,
        created_at=after.created_at,
    )
    assert first == second
    assert first.amendment_hash == second.amendment_hash
