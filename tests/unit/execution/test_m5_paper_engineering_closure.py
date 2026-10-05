"""M5-07 Paper engineering closure and activation-handoff audits."""

from pathlib import Path

import pytest
from pydantic import BaseModel

from quantos.execution.paper_artifacts import create_m5_paper_foundation_artifacts
from quantos.execution.paper_engineering_closure_artifacts import (
    BLOCKERS,
    M5_AUTHORITIES,
    M5BlockerClassification,
    M5PaperClosureArtifactError,
    M5PaperClosureArtifactStore,
    create_m5_paper_closure_artifacts,
)
from quantos.execution.paper_execution_model_artifacts import (
    create_m5_paper_execution_model_artifacts,
)
from quantos.execution.paper_market_session_artifacts import (
    create_m5_paper_market_session_artifacts,
)
from quantos.execution.paper_operational_artifacts import (
    create_m5_paper_operational_artifacts,
)
from quantos.execution.paper_runtime_artifacts import (
    create_m5_paper_runtime_artifacts,
)
from quantos.execution.paper_venue_artifacts import (
    create_m5_paper_venue_artifacts,
)


def _last_hash(value: BaseModel) -> str:
    data = value.model_dump(mode="json")
    return next(
        item
        for key, item in reversed(tuple(data.items()))
        if key.endswith("_hash") and isinstance(item, str)
    )


def test_all_m5_authority_hashes_states_and_handoffs_match() -> None:
    creators = (
        create_m5_paper_foundation_artifacts,
        create_m5_paper_execution_model_artifacts,
        create_m5_paper_venue_artifacts,
        create_m5_paper_market_session_artifacts,
        create_m5_paper_runtime_artifacts,
        create_m5_paper_operational_artifacts,
    )
    for authority, create in zip(M5_AUTHORITIES, creators, strict=True):
        artifacts = create()
        assert tuple(_last_hash(value) for value in artifacts) == (
            authority.artifact_hashes
        )
        evaluation = artifacts[2]
        assert evaluation.model_dump()["state"] == authority.state
        assert evaluation.model_dump()["handoff"] == authority.handoff


def test_closure_freezes_complete_architecture_without_duplicate_stack() -> None:
    closure, _, _, _, _ = create_m5_paper_closure_artifacts()
    assert closure.state == "M5_PAPER_ENGINEERING_COMPLETE"
    assert closure.overall == "M5_ENGINEERING_COMPLETE_READY_FOR_ACTIVATION_REVIEW"
    assert "RiskAuthorization" in closure.architecture_chain
    assert "core Order" in closure.architecture_chain
    assert "core Trade" in closure.architecture_chain
    assert all("PaperRiskEngine" not in item for item in closure.architecture_chain)
    assert not closure.paper_activation_authorized
    assert not closure.paper_enabled
    assert not closure.live_enabled


def test_blocker_registry_classifies_paper_feature_live_and_information() -> None:
    _, _, _, registry, _ = create_m5_paper_closure_artifacts()
    assert registry.blockers == BLOCKERS
    classifications = {item.classification for item in registry.blockers}
    assert classifications == set(M5BlockerClassification)
    by_code = {item.code: item.classification for item in registry.blockers}
    assert by_code["PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL"] is (
        M5BlockerClassification.BLOCKS_PAPER_ACTIVATION
    )
    assert by_code["EXTERNAL_PAPER_BROKER_NOT_CONNECTED"] is (
        M5BlockerClassification.NON_BLOCKING_FOR_PAPER
    )
    assert by_code["REAL_BROKER_SEMANTICS_UNVALIDATED"] is (
        M5BlockerClassification.BLOCKS_LIVE_ONLY
    )


def test_scope_is_day_market_limit_internal_and_requires_allowlist() -> None:
    _, _, scope, _, _ = create_m5_paper_closure_artifacts()
    assert scope.instrument_allowlist_required
    assert not scope.instrument_allowlist_selected
    assert scope.allowed_order_types == ("MARKET", "LIMIT")
    assert scope.allowed_tif == ("DAY",)
    assert scope.gtc_status == "NON_BLOCKING_IF_PAPER_ACTIVATION_SCOPE_DAY_ONLY"
    assert scope.venue == "INTERNAL_DURABLE_PAPER_VENUE"
    assert scope.operational_market_data_required
    assert not scope.automated_close_positions_allowed
    assert not scope.live_allowed


def test_handoff_requires_human_governance_and_has_no_activation() -> None:
    closure, handoff, _, _, _ = create_m5_paper_closure_artifacts()
    assert handoff.closure_hash == closure.closure_hash
    assert handoff.handoff == "READY_FOR_PAPER_ACTIVATION_MILESTONE"
    assert handoff.governance_requirement == "EXPLICIT_IMMUTABLE_HUMAN_APPROVAL"
    assert handoff.market_data_requirement == (
        "OPERATIONAL_NON_SYNTHETIC_AUTHORITY_REQUIRED"
    )
    assert not handoff.automatic_activation
    assert not handoff.activation_authority_present


def test_traceability_retains_core_gaps_without_blocking_review() -> None:
    _, _, _, _, traceability = create_m5_paper_closure_artifacts()
    assert traceability.application_level_links_sufficient_for_review
    assert not traceability.core_gaps_resolved
    assert traceability.retained_core_gaps
    assert traceability.activation_assessment == (
        "NON_BLOCKING_WITH_EXPLICIT_APPLICATION_LEVEL_TRACEABILITY"
    )


def test_readiness_matrix_and_unresolved_gaps_are_explicit() -> None:
    closure, _, _, _, _ = create_m5_paper_closure_artifacts()
    matrix = {item.dimension: item.state for item in closure.readiness_matrix}
    assert matrix["Market Session / Orderbook"] == "COMPLETE_WITH_GTC_GAP"
    assert matrix["Operational Market Feed"] == "NOT_CONFIGURED"
    assert matrix["PAPER Authorization"] == "NO"
    assert matrix["LIVE"] == "DISABLED"
    assert "PAPER_CLOSE_POSITIONS_AUTOMATION_NOT_IMPLEMENTED" in (
        closure.unresolved_gaps
    )


def test_zero_side_effects_and_migration_none() -> None:
    closure, _, _, _, _ = create_m5_paper_closure_artifacts()
    assert closure.migration_head == "0018_paper_runtime"
    assert not closure.migration_added
    assert closure.zero_side_effects.model_dump() == {
        "paper_activations": 0,
        "live_activations": 0,
        "real_broker_calls": 0,
        "provider_calls": 0,
        "research_access": 0,
        "future_2027_access": 0,
    }


def test_artifacts_reload_deterministically(tmp_path: Path) -> None:
    artifacts = create_m5_paper_closure_artifacts()
    store = M5PaperClosureArtifactStore(tmp_path)
    store.write_all(artifacts)
    assert store.load_all() == artifacts
    store.write_all(artifacts)


def test_artifact_tamper_and_partial_set_fail_closed(tmp_path: Path) -> None:
    artifacts = create_m5_paper_closure_artifacts()
    store = M5PaperClosureArtifactStore(tmp_path)
    store.write_all(artifacts)
    store.paths()[1].write_text("{}")
    with pytest.raises(M5PaperClosureArtifactError):
        store.load_all()
    other = M5PaperClosureArtifactStore(tmp_path / "partial")
    other.root.mkdir()
    other.paths()[0].write_text("{}")
    with pytest.raises(M5PaperClosureArtifactError):
        other.write_all(artifacts)
