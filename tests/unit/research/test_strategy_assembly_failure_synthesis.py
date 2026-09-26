"""Synthetic M2-06 failure synthesis and redesign tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.strategy_assembly_development_failure_models import (
    StrategyAssemblyDevelopmentExposureAudit,
    StrategyAssemblyDevelopmentFailedAttempt,
    StrategyAssemblyDevelopmentRecoveryDecision,
)
from quantos.research.strategy_assembly_failure_synthesis_artifacts import (
    StrategyAssemblyFailureSynthesisStore,
)
from quantos.research.strategy_assembly_failure_synthesis_models import (
    StrategyAssemblyDevelopmentFailureSynthesis,
    StrategyAssemblyNewResearchDesign,
    candidate_registry,
    dataset_governance,
    engineering_only_use_can_create_research_support,
)


def artifacts() -> tuple[
    StrategyAssemblyDevelopmentFailureSynthesis,
    StrategyAssemblyNewResearchDesign,
]:
    failed = StrategyAssemblyDevelopmentFailedAttempt.create()
    exposure = StrategyAssemblyDevelopmentExposureAudit.create(failed)
    recovery = StrategyAssemblyDevelopmentRecoveryDecision.create(failed, exposure)
    synthesis = StrategyAssemblyDevelopmentFailureSynthesis.create(
        failed, exposure, recovery
    )
    return synthesis, StrategyAssemblyNewResearchDesign.create(synthesis)


def test_cycle_closes_without_empirical_candidate_or_clean_retry() -> None:
    synthesis, _ = artifacts()
    assert synthesis.empirically_selected_assembly_candidate == "NONE"
    assert synthesis.clean_retry_state == "NOT_ELIGIBLE_FOR_CLEAN_RETRY"
    assert synthesis.current_cycle_closure.endswith(
        "CLOSED_WITHOUT_VALID_EMPIRICAL_SELECTION"
    )
    assert synthesis.empirical_evidence_state.endswith(
        "INVALIDATED_BY_UNCERTAIN_EXPOSURE"
    )


def test_architecture_and_individual_evidence_are_not_assembly_validation() -> None:
    synthesis, _ = artifacts()
    assert synthesis.architecture == "H4_THEN_H1_THEN_H2"
    assert synthesis.architecture_evidence_role == "ARCHITECTURE_SEMANTIC_DECISION"
    assert synthesis.assembled_architecture_empirically_validated is False
    assert synthesis.individually_replicated_mechanisms == ("H1", "H2", "H4")
    assert synthesis.individual_evidence_combination_rule.startswith(
        "VALIDATED_COMPONENTS"
    )


def test_all_historical_dataset_states_are_exact_and_not_relabelled() -> None:
    datasets = dataset_governance()
    assert tuple(item.period for item in datasets) == (
        "2010-2017",
        "2018-2021",
        "2022",
        "2023",
        "2024",
        "2025",
        "2026",
        "2027",
    )
    states = {item.period: item.authoritative_state for item in datasets}
    assert states["2010-2017"] == "MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET"
    assert states["2018-2021"] == "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"
    assert states["2024"] == "OBSERVED / OOS"
    assert states["2025"] == "EVALUATED / STRICT_HOLDOUT_CONSUMED"
    assert states["2026"] == "CONTAMINATED / PARTIALLY_EVALUATED"
    assert states["2027"] == "NOT_FETCHED / NOT_OBSERVED"
    assert all(not item.clean_assembly_research_allowed for item in datasets)
    assert all(not item.holdout_relabel_allowed for item in datasets)


def test_engineering_may_continue_but_cannot_create_research_support() -> None:
    synthesis, design = artifacts()
    assert (
        synthesis.engineering_track_state
        == "MAY_CONTINUE_WITHOUT_PERFORMANCE_EVIDENCE"
    )
    assert synthesis.research_track_state.startswith("BLOCKED_PENDING")
    assert design.engineering_continuation.startswith("MAY_CONTINUE")
    assert design.engineering_use_can_create_research_support is False
    assert not engineering_only_use_can_create_research_support(
        engineering_only=True, new_preregistered_evidence=True
    )


def test_c4_is_only_maximal_engineering_integration_reference() -> None:
    _, design = artifacts()
    c4 = candidate_registry()[-1]
    assert c4.configuration == "C4"
    assert c4.research_state == "NOT_EVALUATED_VALIDLY"
    assert c4.engineering_state == "ENGINEERING_REFERENCE_ONLY"
    assert c4.research_supported is False
    assert c4.performance_justification_allowed is False
    assert design.structural_engineering_reference == "C4"
    assert design.structural_reference_basis == "MAXIMAL_INTEGRATION_SURFACE_REFERENCE"
    assert design.structural_reference_performance_basis is False


def test_c0_through_c4_registry_has_no_research_ranking() -> None:
    synthesis, design = artifacts()
    registry = synthesis.candidate_registry
    assert tuple(item.configuration for item in registry) == (
        "C0",
        "C1",
        "C2",
        "C3",
        "C4",
    )
    assert all(not item.research_supported for item in registry)
    assert all(not item.performance_justification_allowed for item in registry)
    assert synthesis.no_research_ranking is True
    assert design.research_ranking_allowed is False


def test_future_research_requires_new_preregistration() -> None:
    _, design = artifacts()
    assert len(design.allowed_future_research_paths) == 3
    assert design.future_preregistration_requirements == (
        "universe",
        "source",
        "period",
        "hypothesis",
        "candidate_identity",
        "evaluation_criterion",
    )
    assert design.promotion_requirement == (
        "NEW_PREREGISTERED_EMPIRICAL_RESEARCH_CYCLE_REQUIRED"
    )
    assert len(design.prohibited_data_reuse) == 5


def test_2027_and_validation_are_protected() -> None:
    synthesis, design = artifacts()
    assert design.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert design.year_2027_decision.startswith("DO_NOT_CONSUME_2027")
    assert synthesis.zero_execution.validation_performance_accesses == 0
    assert synthesis.zero_execution.future_2027_accesses == 0


def test_zero_execution_gate_is_complete() -> None:
    synthesis, design = artifacts()
    assert synthesis.zero_execution == design.zero_execution
    assert set(synthesis.zero_execution.model_dump().values()) == {0}
    assert design.h3_h5_allowed is False
    assert design.parameter_tuning_allowed is False
    assert design.architecture_reorder_allowed is False


def test_artifacts_are_deterministic() -> None:
    first = artifacts()
    second = artifacts()
    assert first == second
    assert first[0].synthesis_hash == second[0].synthesis_hash
    assert first[1].design_hash == second[1].design_hash


def test_append_only_store_reloads_artifacts(tmp_path: Path) -> None:
    synthesis, design = artifacts()
    store = StrategyAssemblyFailureSynthesisStore(tmp_path)
    store.write_synthesis(synthesis)
    store.write_design(design)
    assert store.is_complete()
    assert store.load_synthesis() == synthesis
    assert store.load_design() == design


def test_tamper_and_identity_conflict_are_rejected(tmp_path: Path) -> None:
    synthesis, _ = artifacts()
    store = StrategyAssemblyFailureSynthesisStore(tmp_path)
    store.write_synthesis(synthesis)
    store.synthesis_path.write_text(
        store.synthesis_path.read_text().replace(
            "CLOSED_WITHOUT_VALID_EMPIRICAL_SELECTION",
            "CLOSED_WITH_EMPIRICAL_SELECTION",
        )
    )
    with pytest.raises(ResearchProtocolError):
        store.load_synthesis()
    with pytest.raises(ResearchProtocolError):
        store.write_synthesis(synthesis)
