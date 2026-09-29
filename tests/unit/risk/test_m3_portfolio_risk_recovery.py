"""M3-07 pure recovery, reconciliation, failure, and artifact tests."""

from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from quantos.portfolio.accounting_models import PortfolioAccountingState
from quantos.portfolio.accounting_synthetic import (
    SYNTHETIC_ACCOUNTING_NOW,
    m3_testing_accounting_policy,
)
from quantos.recovery.artifacts import (
    SYNTHETIC_RECOVERY_SCENARIOS,
    M3RecoveryArtifactStore,
    RecoveryArtifactError,
    create_m3_recovery_artifacts,
)
from quantos.recovery.failure_injection import (
    FailureInjector,
    InjectedRecoveryFault,
    required_fault_registry,
)
from quantos.recovery.models import (
    PortfolioRecoverySnapshot,
    PortfolioRiskReconciliation,
    PortfolioRiskRecoveryPolicy,
    ReconciliationAuthority,
    ReconciliationOutcome,
    RecoveryAction,
    RecoveryEligibilityStatus,
    RecoveryFault,
    RecoveryMode,
    RecoveryPlan,
    RecoveryReadiness,
    RecoveryReadinessStatus,
)
from quantos.risk.authorization_synthetic import synthetic_authorization_bundle
from quantos.risk.limit_synthetic import SYNTHETIC_LIMIT_NOW


def _authority() -> ReconciliationAuthority:
    authorization = synthetic_authorization_bundle("pass").authorization
    return ReconciliationAuthority(
        current_accounting_state_hash=authorization.accounting_state_hash,
        current_valuation_hash=authorization.portfolio_valuation_hash,
        risk_context_accounting_state_hash=authorization.accounting_state_hash,
        risk_context_valuation_hash=authorization.portfolio_valuation_hash,
        effective_policy_hash=authorization.effective_policy_hash,
        operational_state_hash=authorization.operational_state_hash,
    )


def _reconciliation(
    authority: ReconciliationAuthority | None = None,
    *,
    ledger_complete: bool = True,
) -> PortfolioRiskReconciliation:
    authorization = synthetic_authorization_bundle("pass").authorization
    return PortfolioRiskReconciliation.create(
        authorization=authorization,
        durable_accounting_state_hash=authorization.accounting_state_hash,
        durable_valuation_hash=authorization.portfolio_valuation_hash,
        current_authority=authority or _authority(),
        ledger_complete=ledger_complete,
        evaluated_at=SYNTHETIC_LIMIT_NOW,
    )


def test_recovery_snapshot_preserves_economic_identity_across_recovery_time() -> None:
    policy = m3_testing_accounting_policy()
    state = PortfolioAccountingState.create_initial(
        portfolio_id=uuid4(),
        base_currency="USD",
        cash=Decimal("10000"),
        accounting_timestamp=SYNTHETIC_ACCOUNTING_NOW,
        policy=policy,
    )
    first = PortfolioRecoverySnapshot.create(
        state, recovery_timestamp=SYNTHETIC_ACCOUNTING_NOW
    )
    second = PortfolioRecoverySnapshot.create(
        state, recovery_timestamp=SYNTHETIC_ACCOUNTING_NOW + timedelta(hours=1)
    )
    assert (
        first.accounting_state_hash == second.accounting_state_hash == state.state_hash
    )
    assert first.recovery_snapshot_hash != second.recovery_snapshot_hash
    with pytest.raises(ValidationError):
        first.accounting_state_hash = "f" * 64


def test_consistent_authority_is_the_only_executable_reconciliation() -> None:
    value = _reconciliation()
    plan = RecoveryPlan.create(
        value,
        PortfolioRiskRecoveryPolicy.create_testing(created_at=SYNTHETIC_LIMIT_NOW),
    )
    assert value.outcome is ReconciliationOutcome.CONSISTENT
    assert value.executable
    assert plan.executable
    assert plan.required_actions == (RecoveryAction.NO_ACTION,)


@pytest.mark.parametrize(
    ("field", "outcome"),
    [
        (
            "current_accounting_state_hash",
            ReconciliationOutcome.PORTFOLIO_STATE_MISMATCH,
        ),
        (
            "current_valuation_hash",
            ReconciliationOutcome.VALUATION_STATE_MISMATCH,
        ),
        ("effective_policy_hash", ReconciliationOutcome.POLICY_MISMATCH),
        ("operational_state_hash", ReconciliationOutcome.OPERATIONAL_STATE_MISMATCH),
    ],
)
def test_stale_authorities_block_and_require_reevaluation(
    field: str, outcome: ReconciliationOutcome
) -> None:
    changed = _authority().model_copy(update={field: "f" * 64})
    value = _reconciliation(changed)
    plan = RecoveryPlan.create(
        value,
        PortfolioRiskRecoveryPolicy.create_testing(created_at=SYNTHETIC_LIMIT_NOW),
    )
    assert outcome in value.issues
    assert not value.executable
    assert not plan.executable
    assert plan.reevaluation_required
    assert RecoveryAction.BLOCK_EXECUTION in plan.required_actions


def test_incomplete_ledger_requires_manual_review_and_never_silent_repair() -> None:
    value = _reconciliation(ledger_complete=False)
    plan = RecoveryPlan.create(
        value,
        PortfolioRiskRecoveryPolicy.create_testing(created_at=SYNTHETIC_LIMIT_NOW),
    )
    assert value.outcome is ReconciliationOutcome.LEDGER_INCOMPLETE
    assert plan.human_intervention_required
    assert plan.required_actions == (
        RecoveryAction.MANUAL_REVIEW_REQUIRED,
        RecoveryAction.BLOCK_EXECUTION,
    )


@pytest.mark.parametrize(
    ("inputs", "mode", "status", "eligibility"),
    [
        (
            (True, True, True, True, True),
            RecoveryMode.NORMAL,
            RecoveryReadinessStatus.READY,
            RecoveryEligibilityStatus.FUTURE_HANDOFF_ELIGIBLE,
        ),
        (
            (False, True, True, True, True),
            RecoveryMode.BLOCKED,
            RecoveryReadinessStatus.NOT_READY,
            RecoveryEligibilityStatus.AUTHORIZATION_LEDGER_UNAVAILABLE,
        ),
        (
            (True, True, False, True, True),
            RecoveryMode.PORTFOLIO_RECOVERY_DEGRADED,
            RecoveryReadinessStatus.NOT_READY,
            RecoveryEligibilityStatus.RECOVERY_INCOMPLETE,
        ),
        (
            (True, False, True, True, True),
            RecoveryMode.RISK_LEDGER_DEGRADED,
            RecoveryReadinessStatus.NOT_READY,
            RecoveryEligibilityStatus.RECOVERY_INCOMPLETE,
        ),
        (
            (True, True, True, True, False),
            RecoveryMode.BLOCKED,
            RecoveryReadinessStatus.NOT_READY,
            RecoveryEligibilityStatus.RECONCILIATION_REQUIRED,
        ),
    ],
)
def test_readiness_never_confuses_health_with_execution(
    inputs: tuple[bool, bool, bool, bool, bool],
    mode: RecoveryMode,
    status: RecoveryReadinessStatus,
    eligibility: RecoveryEligibilityStatus,
) -> None:
    postgres, redis, portfolio, risk, consistent = inputs
    value = RecoveryReadiness.create(
        postgres_available=postgres,
        redis_available=redis,
        portfolio_recovered=portfolio,
        risk_ledger_recovered=risk,
        reconciliation_consistent=consistent,
        evaluated_at=SYNTHETIC_LIMIT_NOW,
    )
    assert value.health == "healthy"
    assert value.mode is mode
    assert value.readiness is status
    assert value.future_handoff_eligibility is eligibility
    assert value.execution_allowed is False
    assert value.audit_query_available is postgres


def test_failure_registry_is_complete_named_and_deterministic() -> None:
    registry = required_fault_registry()
    assert len(registry) == 15
    assert len(set(registry)) == 15
    fault = RecoveryFault.DB_FAILURE_DURING_TRANSACTION
    injector = FailureInjector(frozenset({fault}))
    with pytest.raises(InjectedRecoveryFault) as error:
        injector.run(fault, lambda: "unreachable")
    assert error.value.fault is fault
    assert FailureInjector().run(fault, lambda: "ok") == "ok"


def test_four_artifacts_are_chained_idempotent_and_tamper_evident(
    tmp_path: Path,
) -> None:
    values = create_m3_recovery_artifacts()
    store = M3RecoveryArtifactStore(tmp_path)
    assert len(SYNTHETIC_RECOVERY_SCENARIOS) == 25
    assert values[1].zero_side_effects.future_2027_access == 0
    assert values[3].state == "M3_PORTFOLIO_RISK_RECOVERY_READY"
    first = store.write_all(values)
    assert store.write_all(values) == first
    assert store.load_all() == values
    first[0].write_text("{}", encoding="utf-8")
    with pytest.raises(RecoveryArtifactError):
        store.load_all()
