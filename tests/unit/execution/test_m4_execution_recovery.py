"""M4-06 execution-wide recovery, replay, readiness, and governance tests."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.execution.execution_recovery_artifacts import (
    SCENARIOS,
    M4ExecutionRecoveryArtifactError,
    M4ExecutionRecoveryArtifactStore,
    create_m4_execution_recovery_artifacts,
)
from quantos.execution.recovery import (
    ExecutionChainFacts,
    ExecutionChainIntegrityChecker,
    ExecutionDegradedMode,
    ExecutionDependencyState,
    ExecutionReadinessEvaluation,
    ExecutionReadinessStatus,
    ExecutionRecoveryAction,
    ExecutionRecoveryAuditRecord,
    ExecutionRecoveryClassification,
    ExecutionRecoveryCoordinator,
    ExecutionRecoveryLookup,
    ExecutionReplayDivergence,
)
from quantos.execution.recovery_failure_injection import (
    ExecutionRecoveryFailureInjector,
    ExecutionRecoveryFault,
    InjectedExecutionRecoveryFault,
    required_execution_recovery_faults,
)

NOW = datetime(2026, 10, 1, tzinfo=timezone.utc)
AUTHORIZATION_ID = UUID("10000000-0000-0000-0000-000000000006")
REQUEST_ID = UUID("20000000-0000-0000-0000-000000000006")
ATTEMPT_ID = UUID("30000000-0000-0000-0000-000000000006")
ORDER_ID = UUID("40000000-0000-0000-0000-000000000006")
TRADE_ID = UUID("50000000-0000-0000-0000-000000000006")
TRANSITION_ID = UUID("60000000-0000-0000-0000-000000000006")


def _facts(**changes: object) -> ExecutionChainFacts:
    values: dict[str, object] = {
        "authorization_id": AUTHORIZATION_ID,
        "authorization_status": "consumed",
        "authorization_hash": "a" * 64,
        "execution_request_id": REQUEST_ID,
        "execution_request_hash": "b" * 64,
        "execution_attempt_id": ATTEMPT_ID,
        "attempt_hash": "c" * 64,
        "order_id": ORDER_ID,
        "order_hash": "d" * 64,
        "order_status": "filled",
        "ordered_quantity": "2",
        "filled_quantity": "2",
        "order_link_hash": "e" * 64,
        "client_order_id": "quantos-client-6",
        "submission_state": "submitted",
        "submission_hash": "f" * 64,
        "broker_order_id": "broker-6",
        "broker_link_hash": "1" * 64,
        "fill_hashes": ("2" * 64,),
        "fill_quantities": ("2",),
        "fill_commissions": ("0.10",),
        "trade_ids": (TRADE_ID,),
        "trade_hashes": ("3" * 64,),
        "trade_quantities": ("2",),
        "trade_commissions": ("0.10",),
        "trade_link_hashes": ("4" * 64,),
        "accounting_transition_ids": (TRANSITION_ID,),
        "accounting_transition_hashes": ("5" * 64,),
        "accounting_state_hash": "6" * 64,
        "lifecycle_hashes": ("7" * 64, "8" * 64),
    }
    values.update(changes)
    return ExecutionChainFacts.create(**values)


@pytest.mark.parametrize(
    "field,value",
    [
        ("authorization_id", AUTHORIZATION_ID),
        ("execution_request_id", REQUEST_ID),
        ("execution_attempt_id", ATTEMPT_ID),
        ("order_id", ORDER_ID),
        ("client_order_id", "quantos-client-6"),
    ],
)
def test_all_recovery_lookup_identities_are_supported(
    field: str, value: object
) -> None:
    lookup = ExecutionRecoveryLookup.model_validate({field: value})
    assert getattr(lookup, field) == value


def test_recovery_lookup_requires_exactly_one_identity() -> None:
    with pytest.raises(ValidationError):
        ExecutionRecoveryLookup()
    with pytest.raises(ValidationError):
        ExecutionRecoveryLookup(authorization_id=AUTHORIZATION_ID, order_id=ORDER_ID)


def test_consistent_chain_produces_no_action_plan() -> None:
    snapshot, plan = ExecutionRecoveryCoordinator().inspect(
        facts=_facts(), inspected_at=NOW
    )
    assert snapshot.classification is ExecutionRecoveryClassification.CONSISTENT
    assert plan.required_actions == (ExecutionRecoveryAction.NO_ACTION,)
    assert plan.execution_allowed and not plan.manual_review_required


def test_consumed_authorization_without_attempt_blocks() -> None:
    facts = ExecutionChainFacts.create(
        authorization_id=AUTHORIZATION_ID,
        authorization_status="consumed",
        authorization_hash="a" * 64,
    )
    snapshot, plan = ExecutionRecoveryCoordinator().inspect(
        facts=facts, inspected_at=NOW
    )
    assert (
        snapshot.classification
        is ExecutionRecoveryClassification.INCOMPLETE_LOCAL_TRANSACTION
    )
    assert ExecutionRecoveryAction.BLOCK_EXECUTION in plan.required_actions


@pytest.mark.parametrize(
    "changes,classification,action",
    [
        (
            {"submission_state": "ambiguous"},
            ExecutionRecoveryClassification.SUBMISSION_RECONCILIATION_REQUIRED,
            ExecutionRecoveryAction.RECONCILE_SUBMISSION,
        ),
        (
            {"cancel_state": "ambiguous", "cancel_hash": "9" * 64},
            ExecutionRecoveryClassification.CANCEL_RECONCILIATION_REQUIRED,
            ExecutionRecoveryAction.RECONCILE_CANCEL,
        ),
        (
            {"trade_quantities": ("1",)},
            ExecutionRecoveryClassification.INTEGRITY_FAILURE,
            ExecutionRecoveryAction.MANUAL_REVIEW_REQUIRED,
        ),
    ],
)
def test_ambiguity_and_integrity_are_classified_fail_closed(
    changes: dict[str, object],
    classification: ExecutionRecoveryClassification,
    action: ExecutionRecoveryAction,
) -> None:
    snapshot, plan = ExecutionRecoveryCoordinator().inspect(
        facts=_facts(**changes), inspected_at=NOW
    )
    assert snapshot.classification is classification
    assert action in plan.required_actions and not plan.execution_allowed


def test_cross_layer_integrity_and_local_replay() -> None:
    checker = ExecutionChainIntegrityChecker()
    assert checker.validate(_facts()) == ()
    assert checker.replay(_facts()) == ()
    inconsistent = _facts(accounting_transition_ids=())
    assert "TRADE_ACCOUNTING_CARDINALITY_MISMATCH" in checker.validate(inconsistent)
    assert ExecutionReplayDivergence.ACCOUNTING_REPLAY_DIVERGENCE in checker.replay(
        inconsistent
    )


def test_snapshot_and_plan_detect_hash_tamper() -> None:
    snapshot, plan = ExecutionRecoveryCoordinator().inspect(
        facts=_facts(), inspected_at=NOW
    )
    for value, key in ((snapshot, "recovery_hash"), (plan, "plan_hash")):
        payload = value.model_dump(mode="json")
        payload[key] = "0" * 64
        with pytest.raises(ValidationError):
            type(value).model_validate(payload)


def test_recovery_audit_is_immutable_and_identity_bound() -> None:
    _, plan = ExecutionRecoveryCoordinator().inspect(facts=_facts(), inspected_at=NOW)
    record = ExecutionRecoveryAuditRecord.create(
        plan=plan,
        issue="CONSISTENT",
        action=ExecutionRecoveryAction.NO_ACTION,
        result="INSPECTED_NO_REPAIR",
        affected_identities=(str(AUTHORIZATION_ID), str(ORDER_ID)),
        timestamp=NOW,
    )
    assert len(record.audit_hash) == 64
    with pytest.raises(ValidationError):
        record.model_copy(update={"result": "rewritten"}).model_validate(
            record.model_copy(update={"result": "rewritten"})
        )


@pytest.mark.parametrize(
    "dependencies,mode",
    [
        (
            ExecutionDependencyState(
                environment_authorized=True, cache_available=False
            ),
            ExecutionDegradedMode.CACHE_DEGRADED,
        ),
        (
            ExecutionDependencyState(
                environment_authorized=True,
                execution_database_available=False,
            ),
            ExecutionDegradedMode.DATABASE_DEGRADED,
        ),
        (
            ExecutionDependencyState(
                environment_authorized=True, adapter_available=False
            ),
            ExecutionDegradedMode.BROKER_ADAPTER_DEGRADED,
        ),
        (
            ExecutionDependencyState(environment_authorized=True, unresolved_fill=True),
            ExecutionDegradedMode.RECONCILIATION_REQUIRED,
        ),
    ],
)
def test_dependency_degradation_is_explicit_and_fail_safe(
    dependencies: ExecutionDependencyState, mode: ExecutionDegradedMode
) -> None:
    evaluation = ExecutionReadinessEvaluation.evaluate(
        dependencies=dependencies, evaluated_at=NOW
    )
    assert evaluation.mode is mode
    if mode is ExecutionDegradedMode.CACHE_DEGRADED:
        assert evaluation.status is ExecutionReadinessStatus.READY
    else:
        assert evaluation.status is ExecutionReadinessStatus.NOT_READY


def test_health_is_separate_and_paper_live_stay_disabled() -> None:
    evaluation = ExecutionReadinessEvaluation.evaluate(
        dependencies=ExecutionDependencyState(), evaluated_at=NOW
    )
    assert evaluation.application_health_may_be_healthy
    assert evaluation.status is ExecutionReadinessStatus.NOT_READY
    assert not evaluation.paper_enabled and not evaluation.live_enabled


def test_failure_injection_registry_is_complete_and_deterministic() -> None:
    assert len(required_execution_recovery_faults()) == 21
    fault = ExecutionRecoveryFault.BROKER_ACCEPTED_BEFORE_LOCAL_ACK
    injector = ExecutionRecoveryFailureInjector(enabled=frozenset({fault}))
    with pytest.raises(InjectedExecutionRecoveryFault) as caught:
        injector.inject(fault)
    assert caught.value.fault is fault
    ExecutionRecoveryFailureInjector().inject(fault)


def test_governance_artifacts_cover_40_plus_scenarios_and_zero_side_effects() -> None:
    architecture, evaluation, decision, foundation = (
        create_m4_execution_recovery_artifacts()
    )
    assert len(SCENARIOS) >= 40
    assert len(evaluation.scenario_results) == len(SCENARIOS)
    assert architecture.source_m4_05_hashes[0].startswith("cc35d622")
    assert evaluation.real_broker_calls == evaluation.provider_calls == 0
    assert evaluation.production_orders == evaluation.production_trades == 0
    assert not decision.paper_enabled and not decision.live_enabled
    assert foundation.state == "M4_EXECUTION_RECOVERY_READY"
    assert foundation.paper_handoff == "READY_FOR_PAPER_BROKER_ENGINEERING"


def test_artifact_store_is_append_only_and_detects_tamper(tmp_path: Path) -> None:
    store = M4ExecutionRecoveryArtifactStore(tmp_path)
    values = create_m4_execution_recovery_artifacts()
    paths = store.write_all(values)
    assert store.load_all() == values
    store.write_all(values)
    paths[0].write_text("{}", encoding="utf-8")
    with pytest.raises(M4ExecutionRecoveryArtifactError):
        store.load_all()
