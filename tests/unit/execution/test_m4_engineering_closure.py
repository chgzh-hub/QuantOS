"""M4-07 execution engineering closure and PAPER handoff tests."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from quantos.execution.artifacts import create_m4_execution_artifacts
from quantos.execution.broker_cancellation_artifacts import (
    create_m4_cancellation_artifacts,
)
from quantos.execution.broker_fill_artifacts import create_m4_broker_fill_artifacts
from quantos.execution.broker_submission_artifacts import (
    create_m4_broker_submission_artifacts,
)
from quantos.execution.closure_artifacts import (
    APPLICATION_TRACE,
    M4_AUTHORITIES,
    M4_READINESS_MATRIX,
    PAPER_ACTIVATION_PREREQUISITES,
    REAL_BROKER_GAPS,
    M4ClosureArtifactError,
    M4ClosureArtifactStore,
    M4ExecutionEngineeringClosure,
    create_m4_closure_artifacts,
)
from quantos.execution.execution_recovery_artifacts import (
    create_m4_execution_recovery_artifacts,
)
from quantos.execution.order_lifecycle_artifacts import (
    create_m4_order_lifecycle_artifacts,
)


def _hashes(values: tuple[object, ...]) -> tuple[str, ...]:
    result: list[str] = []
    for value in values:
        payload = value.model_dump(mode="json")  # type: ignore[attr-defined]
        candidates = [
            item
            for key, item in payload.items()
            if key.endswith("_hash") and not key.startswith(("source_", "upstream_"))
        ]
        result.append(candidates[-1])
    return tuple(result)


def test_all_m4_authorities_and_migration_chain_are_frozen() -> None:
    current = (
        _hashes(create_m4_execution_artifacts()),
        _hashes(create_m4_order_lifecycle_artifacts()),
        _hashes(create_m4_broker_submission_artifacts()),
        _hashes(create_m4_broker_fill_artifacts()),
        _hashes(create_m4_cancellation_artifacts()),
        _hashes(create_m4_execution_recovery_artifacts()),
    )
    assert tuple(value.artifact_hashes for value in M4_AUTHORITIES) == current
    assert tuple(value.migration for value in M4_AUTHORITIES) == (
        "0010_execution_foundation",
        "0011_order_lifecycle",
        "0012_broker_submission_foundation",
        "0013_fill_trade_foundation",
        "0014_cancel_reconciliation",
        "0015_execution_recovery",
    )


def test_closure_freezes_broker_neutral_chain_and_zero_side_effects() -> None:
    closure, *_ = create_m4_closure_artifacts()
    assert closure.state == "M4_EXECUTION_ENGINEERING_COMPLETE"
    assert closure.overall == "M4_ENGINEERING_COMPLETE_READY_FOR_PAPER_LAYER"
    assert closure.broker_neutral and closure.durable_authorization_only
    assert closure.single_use_authorization
    assert closure.core_order_reused and closure.core_trade_reused
    assert closure.migration_head == "0015_execution_recovery"
    assert not closure.migration_added
    assert closure.readiness_matrix == M4_READINESS_MATRIX
    assert set(closure.zero_side_effects.model_dump().values()) == {0}
    assert not closure.paper_enabled and not closure.live_enabled


def test_paper_handoff_reuses_m3_m4_and_forbids_duplicate_stack() -> None:
    _, handoff, *_ = create_m4_closure_artifacts()
    assert handoff.readiness == "READY_FOR_M5_PAPER_TRADING_ENGINEERING"
    assert set(handoff.adapter_contract) == {
        "submit_order",
        "get_order_status",
        "cancel_order",
        "M4 strong BrokerFillEvent contract",
    }
    assert "RiskAuthorization" in handoff.reuse_requirements
    assert "core Order" in handoff.reuse_requirements
    assert "core Trade" in handoff.reuse_requirements
    assert "PortfolioAccountingEngine" in handoff.reuse_requirements
    assert "PaperExecutionEngine" in handoff.forbidden_duplicate_stack
    assert "PaperRiskEngine" in handoff.forbidden_duplicate_stack
    assert handoff.adapter_externalization == "VENUE_OUTCOMES_ONLY_NO_DOMAIN_MUTATION"
    assert not handoff.paper_enabled and not handoff.live_enabled


def test_paper_policy_and_market_fill_requirements_are_frozen_without_values() -> None:
    _, handoff, *_ = create_m4_closure_artifacts()
    requirements = set(handoff.paper_execution_policy_requirements)
    assert {
        "adapter identity",
        "PAPER environment",
        "fill model identity",
        "latency model identity",
        "commission model identity",
        "slippage and execution assumptions",
        "cancellation semantics",
        "immutable policy hash",
    } <= requirements
    assert handoff.paper_account_identity == "OPAQUE_NON_CREDENTIAL_IDENTITY_REQUIRED"
    assert handoff.market_data_boundary == "EXPLICIT_PAPER_MARKET_AUTHORITY_REQUIRED"
    assert handoff.fill_model_requirement == "VERSIONED_REPRODUCIBLE_MODEL_REQUIRED"


def test_paper_governance_requires_separate_versioned_activation() -> None:
    _, _, decision, *_ = create_m4_closure_artifacts()
    assert decision.activation_prerequisites == PAPER_ACTIVATION_PREREQUISITES
    assert not decision.paper_enabled_now
    assert not decision.environment_variable_escalation_allowed
    assert decision.explicit_versioned_authority_required
    assert decision.activation_separate_from_implementation
    assert decision.live_authorization_separate
    assert decision.no_invented_paper_economics
    assert (
        decision.deterministic_randomness_requirement
        == "EXPLICIT_SEED_MODEL_VERSION_AND_SCENARIO_IDENTITY"
    )


def test_real_broker_registry_retains_all_unknowns() -> None:
    *_, registry, _ = create_m4_closure_artifacts()
    assert registry.integration_status == "NOT_STARTED"
    assert registry.identity_status == "UNVALIDATED"
    assert registry.credential_status == "ABSENT"
    assert registry.live_readiness == "NOT_EVALUATED"
    assert registry.gaps == REAL_BROKER_GAPS and len(registry.gaps) >= 12
    assert "broker-neutral protocol behavior" in registry.fake_broker_validated
    assert "real API behavior" in registry.remains_unknown


def test_traceability_closure_retains_core_gaps_as_non_blocking() -> None:
    *_, traceability = create_m4_closure_artifacts()
    assert traceability.application_trace == APPLICATION_TRACE
    assert traceability.application_linkage_sufficient_for_paper_engineering
    assert not traceability.core_gaps_fully_resolved
    assert len(traceability.gaps) == 5
    assert all(not gap.fully_resolved for gap in traceability.gaps)
    assert all(
        gap.paper_engineering_impact == "NON_BLOCKING_FOR_PAPER_ENGINEERING"
        for gap in traceability.gaps
    )
    statuses = {gap.gap: gap.status for gap in traceability.gaps}
    assert statuses["ExecutionRequest identity"] == "RESOLVED_AT_EXECUTION_FOUNDATION"
    assert statuses["core Order authorization/risk fields"].endswith(
        "CORE_FIELD_ABSENT"
    )


def test_m5_initial_module_boundary_is_exact_and_does_not_enable_paper() -> None:
    _, handoff, *_ = create_m4_closure_artifacts()
    assert handoff.initial_module_boundaries == (
        "PaperBrokerAdapter",
        "PaperAccount",
        "PaperExecutionPolicy",
        "PaperFillModel",
        "PaperLatencyModel",
        "PaperCommissionModel",
        "PaperMarketContext",
        "PaperExecutionScenario",
        "PaperReadinessService",
        "PaperGovernanceActivation",
    )
    assert not handoff.paper_enabled


def test_artifacts_are_deterministic_reloadable_and_tamper_evident(
    tmp_path: Path,
) -> None:
    values = create_m4_closure_artifacts()
    assert values == create_m4_closure_artifacts()
    store = M4ClosureArtifactStore(tmp_path)
    paths = store.write_all(values)
    assert store.load_all() == values
    store.write_all(values)
    paths[-1].write_text("{}", encoding="utf-8")
    with pytest.raises(M4ClosureArtifactError):
        store.load_all()


def test_authority_mismatch_and_hash_tamper_fail_closed() -> None:
    closure, *_ = create_m4_closure_artifacts()
    payload = closure.model_dump(mode="json")
    payload["closure_hash"] = "0" * 64
    with pytest.raises(ValidationError):
        M4ExecutionEngineeringClosure.model_validate(payload)
    payload = closure.model_dump(mode="json")
    payload["authorities"][0]["artifact_hashes"][0] = "0" * 64
    with pytest.raises(ValidationError):
        M4ExecutionEngineeringClosure.model_validate(payload)
