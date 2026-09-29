"""M3-06 immutable authorization and eligibility unit tests."""

from __future__ import annotations

import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from quantos.core.enums import RiskDecisionType
from quantos.risk.authorization import (
    AuthorizationEventType,
    AuthorizationExpiryBehavior,
    AuthorizationRevocationReason,
    ExecutionEligibilityStatus,
    RiskAuthorizationEvent,
    RiskAuthorizationPolicy,
    RiskAuthorizationState,
    RiskAuthorizationStatus,
    check_execution_eligibility,
    derive_authorization_state,
)
from quantos.risk.authorization_artifacts import (
    M3ExecutionEligibilityBoundaryDecision,
    M3RiskAuthorizationArtifactStore,
    M3RiskAuthorizationLedgerArchitecture,
    M3RiskAuthorizationPersistenceEvaluation,
    RiskAuthorizationArtifactError,
    zero_risk_authorization_side_effect_audit,
)
from quantos.risk.authorization_synthetic import (
    SYNTHETIC_AUTHORIZATION_FIXTURE_REGISTRY,
    m3_testing_authorization_policy,
    synthetic_authorization_bundle,
)
from quantos.risk.limit_synthetic import SYNTHETIC_LIMIT_NOW


def test_authorization_policy_is_testing_only_immutable_and_deterministic() -> None:
    first = m3_testing_authorization_policy()
    second = m3_testing_authorization_policy()
    assert first == second
    assert first.status.value == "testing"
    assert first.authority == "SYNTHETIC_TEST_ONLY"
    assert first.expiry_behavior is AuthorizationExpiryBehavior.NO_EXPIRY
    assert first.ttl_seconds is None
    assert first.kill_switch_revocation_policy == (
        "KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED"
    )
    with pytest.raises(ValidationError):
        first.ttl_seconds = 60


@pytest.mark.parametrize(
    ("behavior", "ttl"),
    [
        (AuthorizationExpiryBehavior.NO_EXPIRY, 60),
        (AuthorizationExpiryBehavior.FIXED_TTL, None),
        (AuthorizationExpiryBehavior.FIXED_TTL, 0),
    ],
)
def test_authorization_policy_rejects_ambiguous_ttl(
    behavior: AuthorizationExpiryBehavior, ttl: int | None
) -> None:
    with pytest.raises(ValidationError):
        RiskAuthorizationPolicy.create_testing(
            version="1.0.0",
            created_at=SYNTHETIC_LIMIT_NOW,
            expiry_behavior=behavior,
            ttl_seconds=ttl,
        )


@pytest.mark.parametrize(
    ("fixture", "decision", "status", "eligible"),
    [
        ("pass", RiskDecisionType.PASS, RiskAuthorizationStatus.AUTHORIZED, True),
        (
            "modify",
            RiskDecisionType.MODIFY,
            RiskAuthorizationStatus.AUTHORIZED,
            True,
        ),
        (
            "reject",
            RiskDecisionType.REJECT,
            RiskAuthorizationStatus.NOT_AUTHORIZED,
            False,
        ),
        (
            "exception",
            RiskDecisionType.REJECT,
            RiskAuthorizationStatus.NOT_AUTHORIZED,
            False,
        ),
    ],
)
def test_decision_maps_to_authorization_status(
    fixture: str,
    decision: RiskDecisionType,
    status: RiskAuthorizationStatus,
    eligible: bool,
) -> None:
    bundle = synthetic_authorization_bundle(fixture)  # type: ignore[arg-type]
    authorization = bundle.authorization
    assert bundle.evaluation.final_decision.decision is decision
    assert authorization.authorization_status is status
    assert authorization.downstream_eligibility is eligible
    assert authorization.issuance_authority == "SYNTHETIC_TEST_ONLY"


def test_modify_authorization_binds_effective_revalidated_intent() -> None:
    bundle = synthetic_authorization_bundle("modify")
    authorization = bundle.authorization
    assert authorization.effective_intent.order_intent_id == (
        bundle.evaluation.order_intent_id
    )
    assert (
        authorization.effective_intent.target_percent
        == bundle.evaluation.final_decision.modified_target_percent
    )
    assert authorization.effective_intent.target_percent == Decimal("0.60")
    assert authorization.effective_intent_hash != authorization.original_intent_hash
    assert authorization.modification_provenance is not None
    assert bundle.evaluation.revalidation_core_evaluation is not None


def test_exact_authorization_creation_is_semantically_idempotent() -> None:
    assert synthetic_authorization_bundle("pass") == synthetic_authorization_bundle(
        "pass"
    )


def test_authorization_event_is_deterministic_and_machine_typed() -> None:
    authorization = synthetic_authorization_bundle("pass").authorization
    first = RiskAuthorizationEvent.create(
        authorization_id=authorization.authorization_id,
        event_type=AuthorizationEventType.REVOKED,
        reason_code=AuthorizationRevocationReason.POLICY_CHANGED,
        event_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
        authority="governance:test",
    )
    second = RiskAuthorizationEvent.model_validate(first.model_dump())
    assert first == second
    with pytest.raises(ValidationError):
        RiskAuthorizationEvent.create(
            authorization_id=authorization.authorization_id,
            event_type=AuthorizationEventType.REVOKED,
            event_at=SYNTHETIC_LIMIT_NOW,
            authority="governance:test",
        )


def test_eligibility_exact_authority_is_eligible() -> None:
    authorization = synthetic_authorization_bundle("pass").authorization
    state = derive_authorization_state(
        authorization, (), current_time=SYNTHETIC_LIMIT_NOW
    )
    result = check_execution_eligibility(
        authorization,
        state,
        authorization.authority_identity,
        current_time=SYNTHETIC_LIMIT_NOW,
    )
    assert result.status is ExecutionEligibilityStatus.ELIGIBLE


@pytest.mark.parametrize(
    "field",
    [
        "accounting_state_hash",
        "portfolio_valuation_hash",
        "market_context_hash",
        "policy_hash",
        "effective_policy_hash",
        "limit_set_hash",
        "operational_state_hash",
    ],
)
def test_authority_change_requires_reevaluation(field: str) -> None:
    authorization = synthetic_authorization_bundle("pass").authorization
    state = derive_authorization_state(
        authorization, (), current_time=SYNTHETIC_LIMIT_NOW
    )
    changed = authorization.authority_identity.model_copy(update={field: "f" * 64})
    result = check_execution_eligibility(
        authorization, state, changed, current_time=SYNTHETIC_LIMIT_NOW
    )
    assert result.status is ExecutionEligibilityStatus.REEVALUATION_REQUIRED


@pytest.mark.parametrize("field", ["order_intent_id", "effective_intent_hash"])
def test_intent_change_is_authority_mismatch(field: str) -> None:
    authorization = synthetic_authorization_bundle("pass").authorization
    state = derive_authorization_state(
        authorization, (), current_time=SYNTHETIC_LIMIT_NOW
    )
    value = uuid4() if field == "order_intent_id" else "f" * 64
    changed = authorization.authority_identity.model_copy(update={field: value})
    result = check_execution_eligibility(
        authorization, state, changed, current_time=SYNTHETIC_LIMIT_NOW
    )
    assert result.status is ExecutionEligibilityStatus.AUTHORITY_MISMATCH


def test_not_authorized_revoked_expired_and_consumed_are_ineligible() -> None:
    rejected = synthetic_authorization_bundle("reject").authorization
    rejected_state = derive_authorization_state(
        rejected, (), current_time=SYNTHETIC_LIMIT_NOW
    )
    assert (
        check_execution_eligibility(
            rejected,
            rejected_state,
            rejected.authority_identity,
            current_time=SYNTHETIC_LIMIT_NOW,
        ).status
        is ExecutionEligibilityStatus.NOT_AUTHORIZED
    )

    available = synthetic_authorization_bundle("pass").authorization
    consumed_event = RiskAuthorizationEvent.create(
        authorization_id=available.authorization_id,
        event_type=AuthorizationEventType.CONSUMED,
        event_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
        authority="execution:test",
    )
    consumed_state = derive_authorization_state(
        available,
        (consumed_event,),
        current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
    )
    assert (
        check_execution_eligibility(
            available,
            consumed_state,
            available.authority_identity,
            current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
        ).status
        is ExecutionEligibilityStatus.ALREADY_CONSUMED
    )

    revoked_event = RiskAuthorizationEvent.create(
        authorization_id=available.authorization_id,
        event_type=AuthorizationEventType.REVOKED,
        reason_code=AuthorizationRevocationReason.MANUAL_GOVERNANCE_REVOCATION,
        event_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
        authority="governance:test",
    )
    revoked_state = derive_authorization_state(
        available,
        (revoked_event,),
        current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
    )
    assert (
        check_execution_eligibility(
            available,
            revoked_state,
            available.authority_identity,
            current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
        ).status
        is ExecutionEligibilityStatus.REVOKED
    )

    expiring = synthetic_authorization_bundle("pass", ttl_seconds=10).authorization
    expired_state = derive_authorization_state(
        expiring, (), current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=10)
    )
    assert (
        check_execution_eligibility(
            expiring,
            expired_state,
            expiring.authority_identity,
            current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=10),
        ).status
        is ExecutionEligibilityStatus.EXPIRED
    )


def test_illegal_state_transitions_fail_closed() -> None:
    authorization = synthetic_authorization_bundle("pass").authorization
    consumed = RiskAuthorizationEvent.create(
        authorization_id=authorization.authorization_id,
        event_type=AuthorizationEventType.CONSUMED,
        event_at=SYNTHETIC_LIMIT_NOW,
        authority="execution:test",
    )
    revoked = RiskAuthorizationEvent.create(
        authorization_id=authorization.authorization_id,
        event_type=AuthorizationEventType.REVOKED,
        reason_code=AuthorizationRevocationReason.POLICY_CHANGED,
        event_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
        authority="governance:test",
    )
    with pytest.raises(ValueError, match="cannot transition"):
        derive_authorization_state(
            authorization,
            (consumed, revoked),
            current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
        )


def test_fixture_registry_is_fixed() -> None:
    assert SYNTHETIC_AUTHORIZATION_FIXTURE_REGISTRY == (
        "pass",
        "modify",
        "reject",
        "exception",
    )
    assert RiskAuthorizationState.model_fields.keys() == {
        "authorization_id",
        "status",
        "consumption_state",
        "revocation_event_hash",
        "consumption_event_hash",
    }


def _write_artifact_set(root: Path) -> M3RiskAuthorizationArtifactStore:
    architecture = M3RiskAuthorizationLedgerArchitecture.create()
    evaluation = M3RiskAuthorizationPersistenceEvaluation.create(architecture)
    decision = M3ExecutionEligibilityBoundaryDecision.create(
        architecture, evaluation
    )
    store = M3RiskAuthorizationArtifactStore(root)
    store.write_architecture(architecture)
    store.write_evaluation(evaluation)
    store.write_decision(decision)
    return store


def test_artifacts_are_deterministic_reloadable_and_zero_effect() -> None:
    architecture = M3RiskAuthorizationLedgerArchitecture.create()
    evaluation = M3RiskAuthorizationPersistenceEvaluation.create(architecture)
    decision = M3ExecutionEligibilityBoundaryDecision.create(
        architecture, evaluation
    )
    assert architecture == M3RiskAuthorizationLedgerArchitecture.create()
    assert evaluation.zero_side_effect_audit == (
        zero_risk_authorization_side_effect_audit()
    )
    assert evaluation.state == "M3_RISK_AUTHORIZATION_LEDGER_READY"
    assert decision.risk_authorization_is_execution is False
    assert decision.human_authorization == "NOT_GRANTED"
    assert decision.paper_authorization == "NOT_GRANTED"
    assert decision.live_authorization == "NOT_GRANTED"
    assert decision.future_2027_status == "NOT_FETCHED / NOT_OBSERVED"


def test_artifact_store_reload_tamper_and_identity_conflict(tmp_path: Path) -> None:
    store = _write_artifact_set(tmp_path)
    assert store.is_complete()
    assert store.load_evaluation().state == "M3_RISK_AUTHORIZATION_LEDGER_READY"
    payload = json.loads(store.evaluation_path.read_text(encoding="utf-8"))
    payload["state"] = "tampered"
    store.evaluation_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(RiskAuthorizationArtifactError):
        store.load_evaluation()
    with pytest.raises(RiskAuthorizationArtifactError, match="identity conflict"):
        store.write_evaluation(
            M3RiskAuthorizationPersistenceEvaluation.create(
                M3RiskAuthorizationLedgerArchitecture.create()
            )
        )
