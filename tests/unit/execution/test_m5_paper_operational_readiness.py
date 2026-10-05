"""M5-06 operational readiness, governance, runbook, and artifact tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.execution.paper_operational_artifacts import (
    SCENARIO_NAMES,
    M5PaperOperationalArtifactError,
    M5PaperOperationalArtifactStore,
    create_m5_paper_operational_artifacts,
)
from quantos.execution.paper_operational_failure_injection import (
    InjectedPaperOperationalFault,
    PaperOperationalFailureInjector,
    PaperOperationalFault,
    required_paper_operational_faults,
)
from quantos.execution.paper_operational_readiness_service import (
    PaperActivationDryRun,
    PaperActivationGate,
    PaperOperationalInputs,
    PaperOperationalReadinessService,
    PaperOperatorControlService,
    PaperShutdownChecklist,
    PaperStartupChecklist,
)
from quantos.execution.paper_operations import (
    PaperActivationGateDecision,
    PaperAlertSeverity,
    PaperAuthorityBundle,
    PaperEmergencyStopPlan,
    PaperGovernanceApprovalStatus,
    PaperGovernanceState,
    PaperHealthSnapshot,
    PaperHealthStatus,
    PaperIncidentCategory,
    PaperIncidentLifecycle,
    PaperOperationalAlert,
    PaperOperationalIncident,
    PaperOperationalMetrics,
    PaperOperationalReadinessEvaluation,
    PaperOperationalReadinessStatus,
    PaperOperationalSnapshot,
    PaperOperatorCommand,
    PaperOperatorControl,
    PaperOperatorResult,
)
from quantos.risk.enums import KillSwitch

NOW = datetime(2031, 1, 2, 12, tzinfo=UTC)
RUNTIME_ID = UUID("11111111-1111-5111-8111-111111111111")


def _authorities(seed: str = "1") -> PaperAuthorityBundle:
    values = tuple(str((int(seed) + offset) % 10) * 64 for offset in range(6))
    return PaperAuthorityBundle(
        account_hash=values[0],
        venue_hash=values[1],
        execution_policy_hash=values[2],
        model_set_hash=values[3],
        market_authority_hash=values[4],
        runtime_policy_hash=values[5],
    )


def _governance(
    status: PaperGovernanceApprovalStatus = (
        PaperGovernanceApprovalStatus.NOT_AUTHORIZED
    ),
    *,
    authorities: PaperAuthorityBundle | None = None,
) -> PaperGovernanceState:
    approved = status is PaperGovernanceApprovalStatus.APPROVED
    return PaperGovernanceState.create(
        version="1.0.0",
        approval_status=status,
        authorities=authorities or _authorities(),
        effective_from=NOW if approved else None,
        expires_at=NOW + timedelta(days=30) if approved else None,
        human_approver_reference="operator:opaque-1" if approved else None,
    )


def _inputs(**changes: object) -> PaperOperationalInputs:
    values: dict[str, object] = {
        "database_available": True,
        "migrations_current": True,
        "risk_ready": True,
        "authorization_ledger_ready": True,
        "execution_ready": True,
        "execution_recovery_ready": True,
        "venue_ready": True,
        "venue_recovery_ready": True,
        "market_session_ready": True,
        "runtime_ready": True,
        "runtime_recovery_ready": True,
        "market_authority_valid": True,
        "model_authority_valid": True,
        "reconciliation_clean": True,
        "kill_switch_state_known": True,
        "cache_available": True,
        "adapter_available": True,
        "account_identity_valid": True,
        "authority_matches_governance": True,
        "active_kill_switches": (),
    }
    values.update(changes)
    return PaperOperationalInputs.model_validate(values)


def _readiness(
    *,
    inputs: PaperOperationalInputs | None = None,
    governance: PaperGovernanceState | None = None,
    authorities: PaperAuthorityBundle | None = None,
) -> PaperOperationalReadinessEvaluation:
    actual_authorities = authorities or _authorities()
    actual_governance = governance or _governance(authorities=actual_authorities)
    return PaperOperationalReadinessService().evaluate(
        inputs=inputs or _inputs(),
        authorities=actual_authorities,
        governance=actual_governance,
    )


def test_health_readiness_and_authorization_are_separate() -> None:
    health = PaperHealthSnapshot.create(
        process=PaperHealthStatus.HEALTHY,
        database=PaperHealthStatus.HEALTHY,
        cache=PaperHealthStatus.HEALTHY,
        adapter=PaperHealthStatus.HEALTHY,
    )
    readiness = _readiness()
    assert health.process is PaperHealthStatus.HEALTHY
    assert readiness.status is PaperOperationalReadinessStatus.NOT_AUTHORIZED
    assert not readiness.paper_activation_authorized
    assert not readiness.paper_enabled
    assert not readiness.live_enabled


@pytest.mark.parametrize(
    ("changes", "expected"),
    (
        ({"database_available": False}, PaperOperationalReadinessStatus.BLOCKED),
        ({"cache_available": False}, PaperOperationalReadinessStatus.DEGRADED),
        ({"adapter_available": False}, PaperOperationalReadinessStatus.BLOCKED),
        (
            {"reconciliation_clean": False},
            PaperOperationalReadinessStatus.RECONCILIATION_REQUIRED,
        ),
        (
            {"runtime_recovery_ready": False},
            PaperOperationalReadinessStatus.RECOVERY_REQUIRED,
        ),
        (
            {"kill_switch_state_known": False},
            PaperOperationalReadinessStatus.BLOCKED,
        ),
    ),
)
def test_readiness_aggregation_fails_safe(
    changes: dict[str, object], expected: PaperOperationalReadinessStatus
) -> None:
    assert _readiness(inputs=_inputs(**changes)).status is expected


def test_approved_shape_reaches_review_but_never_activates() -> None:
    authorities = _authorities()
    governance = _governance(
        PaperGovernanceApprovalStatus.APPROVED, authorities=authorities
    )
    readiness = _readiness(governance=governance, authorities=authorities)
    assert readiness.status is (
        PaperOperationalReadinessStatus.READY_FOR_PAPER_ACTIVATION_REVIEW
    )
    review = PaperActivationGate().evaluate(
        readiness=readiness,
        governance=governance,
        requested_authorities=authorities,
        actual_activation_requested=False,
    )
    actual = PaperActivationGate().evaluate(
        readiness=readiness,
        governance=governance,
        requested_authorities=authorities,
        actual_activation_requested=True,
    )
    assert review.decision is PaperActivationGateDecision.REVIEW_REQUIRED
    assert actual.decision is PaperActivationGateDecision.DENIED
    assert not actual.actual_activation_performed


def test_authority_change_invalidates_approved_shape() -> None:
    approved = _authorities()
    changed = _authorities("7")
    governance = _governance(
        PaperGovernanceApprovalStatus.APPROVED, authorities=approved
    )
    readiness = _readiness(
        inputs=_inputs(authority_matches_governance=False),
        governance=governance,
        authorities=changed,
    )
    assert readiness.status is PaperOperationalReadinessStatus.BLOCKED
    assert "governance authority mismatch" in readiness.blockers


@pytest.mark.parametrize(
    "status",
    (
        PaperGovernanceApprovalStatus.SUSPENDED,
        PaperGovernanceApprovalStatus.REVOKED,
        PaperGovernanceApprovalStatus.EXPIRED,
    ),
)
def test_nonapproved_governance_shapes_remain_unauthorized(
    status: PaperGovernanceApprovalStatus,
) -> None:
    assert _readiness(governance=_governance(status)).status is (
        PaperOperationalReadinessStatus.NOT_AUTHORIZED
    )


def test_no_environment_or_test_auto_approval() -> None:
    with pytest.raises(ValueError):
        PaperGovernanceState.create(
            version="1",
            approval_status=PaperGovernanceApprovalStatus.APPROVED,
            authorities=_authorities(),
        )


def test_stop_new_orders_blocks_but_cancel_uses_formal_path() -> None:
    readiness = _readiness(
        inputs=_inputs(active_kill_switches=(KillSwitch.STOP_NEW_ORDERS,))
    )
    plan = PaperEmergencyStopPlan.create(
        active_kill_switches=(
            KillSwitch.STOP_NEW_ORDERS,
            KillSwitch.CANCEL_OPEN_ORDERS,
            KillSwitch.CLOSE_POSITIONS,
        )
    )
    assert readiness.status is PaperOperationalReadinessStatus.BLOCKED
    assert plan.cancellation_via_formal_path
    assert plan.close_positions_automation_status == (
        "PAPER_CLOSE_POSITIONS_AUTOMATION_NOT_IMPLEMENTED"
    )
    assert not plan.deletes_economic_facts


def test_operator_control_is_typed_idempotent_and_audited() -> None:
    control = PaperOperatorControl.create(
        operator_id="operator:opaque-1",
        command=PaperOperatorCommand.REQUEST_STOP,
        target_runtime_id=RUNTIME_ID,
        target_session_id=None,
        requested_at=NOW,
        authority_snapshot_hash=_authorities().authority_hash,
        reason="controlled stop",
    )
    invoked: list[PaperOperatorControl] = []
    service = PaperOperatorControlService()
    first = service.route(control, readiness=_readiness(), invoke=invoked.append)
    duplicate = service.route(control, readiness=_readiness(), invoke=invoked.append)
    assert first.result is PaperOperatorResult.ACCEPTED_FOR_FORMAL_SERVICE
    assert duplicate.result is PaperOperatorResult.DUPLICATE
    assert first.direct_persistence_mutation is False
    assert len(invoked) == 1


def test_start_operator_request_is_blocked_without_authorization() -> None:
    control = PaperOperatorControl.create(
        operator_id="operator:opaque-2",
        command=PaperOperatorCommand.REQUEST_START,
        target_runtime_id=RUNTIME_ID,
        target_session_id=None,
        requested_at=NOW,
        authority_snapshot_hash=_authorities().authority_hash,
        reason="request startup",
    )
    result = PaperOperatorControlService().route(control, readiness=_readiness())
    assert result.result is PaperOperatorResult.BLOCKED


def test_operational_snapshot_metrics_are_nonnegative_and_hashed() -> None:
    metrics = PaperOperationalMetrics(
        open_orders=2,
        pending_events=1,
        blocked_events=0,
        reconciliation_count=0,
        recovery_required_count=0,
        fills=3,
        trades=3,
        rejected_submissions=0,
        ambiguous_operations=0,
    )
    first = PaperOperationalSnapshot.create(
        captured_at=NOW,
        readiness_hash=_readiness().evaluation_hash,
        governance_hash=_governance().governance_hash,
        runtime_status="STOPPED",
        venue_status="OPEN",
        market_session_status="CLOSED",
        accounting_sequence=3,
        active_kill_switches=(),
        database_status=PaperHealthStatus.HEALTHY,
        cache_status=PaperHealthStatus.HEALTHY,
        adapter_status=PaperHealthStatus.HEALTHY,
        metrics=metrics,
    )
    assert first == PaperOperationalSnapshot.model_validate(first.model_dump())
    invalid = metrics.model_dump()
    invalid["open_orders"] = -1
    with pytest.raises(ValidationError):
        PaperOperationalMetrics.model_validate(invalid)


def test_critical_alert_and_incident_block_execution() -> None:
    alert = PaperOperationalAlert.create(
        severity=PaperAlertSeverity.CRITICAL,
        category=PaperIncidentCategory.DATABASE,
        reason_code="DATABASE_UNAVAILABLE",
        affected_identity_hashes=(_authorities().authority_hash,),
        execution_blocked=True,
    )
    incident = PaperOperationalIncident.create(
        severity=PaperAlertSeverity.CRITICAL,
        category=PaperIncidentCategory.INTEGRITY,
        lifecycle=PaperIncidentLifecycle.OPEN,
        affected_identity_hashes=(_authorities().authority_hash,),
        detected_at=NOW,
        execution_allowed=False,
        required_action="preserve facts and inspect integrity",
    )
    assert alert.execution_blocked
    assert not incident.execution_allowed


def test_startup_checklist_is_executable_and_activation_stays_false() -> None:
    authorities = _authorities()
    governance = _governance(authorities=authorities)
    readiness = _readiness(governance=governance, authorities=authorities)
    gate = PaperActivationGate().evaluate(
        readiness=readiness,
        governance=governance,
        requested_authorities=authorities,
        actual_activation_requested=False,
    )
    result = PaperStartupChecklist().evaluate(
        inputs=_inputs(), readiness=readiness, gate=gate
    )
    assert len(result.checks) == 13
    assert not result.activation_allowed
    assert "governance blocked" in result.blockers


def test_shutdown_does_not_cancel_open_orders() -> None:
    result = PaperShutdownChecklist().evaluate(
        intake_stopped=True,
        processing_events_classified=True,
        checkpoint_persisted=True,
        open_orders_inspected=True,
        ambiguous_operations_inspected=True,
        recovery_inspected=True,
        market_session_decision_recorded=True,
        final_integrity_valid=True,
        runtime_stopped=True,
        open_orders_remain=True,
    )
    assert len(result.checks) == 10
    assert not result.auto_cancel_orders
    assert result.durable_facts_preserved
    assert result.warnings


def test_dry_run_can_be_technically_positive_without_activation() -> None:
    authorities = _authorities()
    governance = _governance(
        PaperGovernanceApprovalStatus.APPROVED, authorities=authorities
    )
    readiness = _readiness(governance=governance, authorities=authorities)
    result = PaperActivationDryRun().evaluate(
        readiness=readiness,
        governance=governance,
        requested_authorities=authorities,
    )
    assert result.would_allow_activation
    assert not result.actual_activation_performed
    assert not result.paper_enabled
    assert not result.live_enabled


@pytest.mark.parametrize("fault", required_paper_operational_faults())
def test_all_required_operational_faults_are_named_and_injectable(
    fault: PaperOperationalFault,
) -> None:
    injector = PaperOperationalFailureInjector(enabled=frozenset({fault}))
    with pytest.raises(InjectedPaperOperationalFault) as raised:
        injector.inject(fault)
    assert raised.value.fault is fault


def test_scenario_registry_and_artifact_authority_chain(tmp_path: Path) -> None:
    artifacts = create_m5_paper_operational_artifacts()
    architecture, decision, evaluation, foundation = artifacts
    assert len(SCENARIO_NAMES) == 56
    assert len(evaluation.scenario_results) == 56
    assert evaluation.state == "M5_PAPER_OPERATIONAL_READINESS_READY"
    assert evaluation.handoff == "READY_FOR_M5_PAPER_ENGINEERING_CLOSURE"
    assert evaluation.zero_side_effects.paper_activations == 0
    assert decision.paper_activation_authorized is False
    assert len(decision.activation_prerequisites) == 16
    assert foundation.direct_database_operator_actions is False
    store = M5PaperOperationalArtifactStore(tmp_path)
    store.write_all(artifacts)
    assert store.load_all() == artifacts
    store.write_all(artifacts)


def test_artifact_tamper_and_partial_set_fail_closed(tmp_path: Path) -> None:
    artifacts = create_m5_paper_operational_artifacts()
    store = M5PaperOperationalArtifactStore(tmp_path)
    store.write_all(artifacts)
    store.paths()[1].write_text("{}")
    with pytest.raises(M5PaperOperationalArtifactError):
        store.load_all()
    other = M5PaperOperationalArtifactStore(tmp_path / "partial")
    other.root.mkdir()
    other.paths()[0].write_text("{}")
    with pytest.raises(M5PaperOperationalArtifactError):
        other.write_all(artifacts)
