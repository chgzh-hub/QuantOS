"""M3-08 closure and future execution-handoff contract tests."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from quantos.recovery.models import RecoveryMode, RecoveryReadiness
from quantos.risk.authorization import (
    AuthorizationEventType,
    AuthorizationRevocationReason,
    RecoveredRiskAuthorizationBundle,
    RiskAuthorizationEvent,
    derive_authorization_state,
)
from quantos.risk.authorization_synthetic import synthetic_authorization_bundle
from quantos.risk.execution_handoff import (
    ExecutionAuthorizationEnvelope,
    ExecutionEnvironment,
    ExecutionHandoffError,
    ExecutionHandoffStatus,
)
from quantos.risk.execution_handoff_artifacts import (
    M3ExecutionHandoffArtifactError,
    M3ExecutionHandoffArtifactStore,
    create_m3_execution_handoff_artifacts,
)
from quantos.risk.limit_synthetic import SYNTHETIC_LIMIT_NOW


def _recovered(
    fixture: str = "pass",
    *,
    events: tuple[RiskAuthorizationEvent, ...] = (),
    ttl_seconds: int | None = None,
    current_time: datetime = SYNTHETIC_LIMIT_NOW,
) -> RecoveredRiskAuthorizationBundle:
    bundle = synthetic_authorization_bundle(fixture, ttl_seconds=ttl_seconds)  # type: ignore[arg-type]
    return RecoveredRiskAuthorizationBundle(
        bundle=bundle,
        events=events,
        state=derive_authorization_state(
            bundle.authorization, events, current_time=current_time
        ),
    )


def _readiness(*, redis_available: bool = True) -> RecoveryReadiness:
    return RecoveryReadiness.create(
        postgres_available=True,
        redis_available=redis_available,
        portfolio_recovered=True,
        risk_ledger_recovered=True,
        reconciliation_consistent=True,
        evaluated_at=SYNTHETIC_LIMIT_NOW,
    )


def _envelope(
    recovered: RecoveredRiskAuthorizationBundle,
    *,
    durable_ledger_available: bool = True,
    readiness: RecoveryReadiness | None = None,
    current_time: datetime = SYNTHETIC_LIMIT_NOW,
) -> ExecutionAuthorizationEnvelope:
    return ExecutionAuthorizationEnvelope.create(
        recovered=recovered,
        current_authority=recovered.bundle.authorization.authority_identity,
        recovery_readiness=readiness or _readiness(),
        current_time=current_time,
        durable_ledger_available=durable_ledger_available,
    )


def test_pass_authorization_produces_deterministic_non_executing_envelope() -> None:
    recovered = _recovered()
    first = _envelope(recovered)
    second = _envelope(recovered)
    authorization = recovered.bundle.authorization
    assert first == second
    assert first.authorization_id == authorization.authorization_id
    assert first.risk_evaluation_hash == authorization.evaluation_hash
    assert first.risk_audit_hash == authorization.audit_hash
    assert first.execution_environment is ExecutionEnvironment.DISABLED
    assert first.execution_permitted is False
    assert first.single_use_consumption_required
    assert first.current_authority_recheck_required


def test_modify_envelope_binds_only_effective_intent_and_provenance() -> None:
    recovered = _recovered("modify")
    envelope = _envelope(recovered)
    authorization = recovered.bundle.authorization
    assert envelope.original_intent_hash == authorization.original_intent_hash
    assert envelope.effective_intent_hash == authorization.effective_intent_hash
    assert envelope.effective_intent == authorization.effective_intent
    assert envelope.modification_provenance is not None
    assert envelope.original_intent_hash != envelope.effective_intent_hash


def test_reject_cannot_create_execution_envelope() -> None:
    with pytest.raises(ExecutionHandoffError) as error:
        _envelope(_recovered("reject"))
    assert error.value.status is ExecutionHandoffStatus.NOT_AUTHORIZED


def test_consumed_authorization_cannot_create_execution_envelope() -> None:
    authorization = synthetic_authorization_bundle("pass").authorization
    event = RiskAuthorizationEvent.create(
        authorization_id=authorization.authorization_id,
        event_type=AuthorizationEventType.CONSUMED,
        event_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
        authority="execution:test",
    )
    recovered = _recovered(
        events=(event,), current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1)
    )
    with pytest.raises(ExecutionHandoffError) as error:
        _envelope(recovered, current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1))
    assert error.value.status is ExecutionHandoffStatus.ALREADY_CONSUMED


def test_revoked_authorization_cannot_create_execution_envelope() -> None:
    authorization = synthetic_authorization_bundle("pass").authorization
    event = RiskAuthorizationEvent.create(
        authorization_id=authorization.authorization_id,
        event_type=AuthorizationEventType.REVOKED,
        reason_code=AuthorizationRevocationReason.POLICY_CHANGED,
        event_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
        authority="governance:test",
    )
    recovered = _recovered(
        events=(event,), current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1)
    )
    with pytest.raises(ExecutionHandoffError) as error:
        _envelope(recovered, current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1))
    assert error.value.status is ExecutionHandoffStatus.REVOKED


def test_expired_authorization_cannot_create_execution_envelope() -> None:
    current_time = SYNTHETIC_LIMIT_NOW + timedelta(seconds=10)
    recovered = _recovered(ttl_seconds=10, current_time=current_time)
    with pytest.raises(ExecutionHandoffError) as error:
        _envelope(recovered, current_time=current_time)
    assert error.value.status is ExecutionHandoffStatus.EXPIRED


def test_authority_mismatch_requires_reevaluation_and_blocks() -> None:
    recovered = _recovered()
    changed = recovered.bundle.authorization.authority_identity.model_copy(
        update={"accounting_state_hash": "f" * 64}
    )
    with pytest.raises(ExecutionHandoffError) as error:
        ExecutionAuthorizationEnvelope.create(
            recovered=recovered,
            current_authority=changed,
            recovery_readiness=_readiness(),
            current_time=SYNTHETIC_LIMIT_NOW,
        )
    assert error.value.status is ExecutionHandoffStatus.AUTHORITY_MISMATCH


def test_cache_only_pass_and_ledger_unavailable_are_blocked() -> None:
    with pytest.raises(ExecutionHandoffError) as error:
        _envelope(_recovered(), durable_ledger_available=False)
    assert error.value.status is ExecutionHandoffStatus.LEDGER_UNAVAILABLE


def test_recovery_degraded_blocks_handoff_even_with_durable_pass() -> None:
    readiness = _readiness(redis_available=False)
    assert readiness.mode is RecoveryMode.RISK_LEDGER_DEGRADED
    with pytest.raises(ExecutionHandoffError) as error:
        _envelope(_recovered(), readiness=readiness)
    assert error.value.status is ExecutionHandoffStatus.RECOVERY_NOT_READY


def test_envelope_is_immutable_and_tamper_evident() -> None:
    envelope = _envelope(_recovered())
    with pytest.raises(ValidationError):
        envelope.envelope_hash = "f" * 64
    payload = envelope.model_dump(mode="json")
    payload["accounting_state_hash"] = "f" * 64
    with pytest.raises(ValidationError):
        ExecutionAuthorizationEnvelope.model_validate(payload)


def test_closure_handoff_decision_and_gaps_are_deterministic() -> None:
    first = create_m3_execution_handoff_artifacts()
    second = create_m3_execution_handoff_artifacts()
    assert first == second
    closure, handoff, decision, gaps = first
    assert closure.m3_final_state == "M3_PORTFOLIO_RISK_ENGINEERING_COMPLETE"
    assert closure.migration == "NONE"
    assert handoff.m4_readiness == "READY_FOR_M4_EXECUTION_ENGINEERING"
    assert handoff.current_execution_environment == "DISABLED"
    assert not decision.in_memory_pass_is_authority
    assert decision.durable_authorization_required
    assert decision.authorization_single_use
    assert len(gaps.gaps) >= 3
    assert all(not item.resolved for item in gaps.gaps)


def test_artifact_store_reload_idempotency_tamper_and_identity_conflict(
    tmp_path: Path,
) -> None:
    values = create_m3_execution_handoff_artifacts()
    store = M3ExecutionHandoffArtifactStore(tmp_path)
    paths = store.write_all(values)
    assert store.write_all(values) == paths
    assert store.load_all() == values
    paths[1].write_text("{}", encoding="utf-8")
    with pytest.raises(M3ExecutionHandoffArtifactError):
        store.load_all()
    with pytest.raises(M3ExecutionHandoffArtifactError):
        store.write_all(values)


def test_zero_execution_and_environment_authorization_audit() -> None:
    closure, handoff, decision, _ = create_m3_execution_handoff_artifacts()
    assert closure.zero_execution_audit.model_dump() == {
        "production_order_intents": 0,
        "production_risk_decisions": 0,
        "production_orders": 0,
        "production_trades": 0,
        "broker_calls": 0,
        "provider_calls": 0,
        "paper_actions": 0,
        "live_actions": 0,
        "strategy_approvals": 0,
        "research_access": 0,
        "future_2027_access": 0,
    }
    assert handoff.human_authorization == "NOT_GRANTED"
    assert handoff.paper_authorization == "NOT_GRANTED"
    assert handoff.live_authorization == "NOT_GRANTED"
    assert decision.execution_side_effects_enabled is False
