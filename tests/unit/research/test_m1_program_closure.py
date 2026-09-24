"""Synthetic governance tests for M1-47 program synthesis and closure."""

from __future__ import annotations

from pathlib import Path

import pytest

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.m1_program_closure_artifacts import (
    M1ResearchProgramClosureStore,
)
from quantos.research.m1_program_closure_models import (
    ANTI_COMBINATION_RULE,
    LEDGER_HASH,
    HypothesisAuthorityRecord,
    HypothesisCode,
    M1ResearchProgramClosure,
    M1ResearchProgramSynthesis,
    authority_records,
)


def artifacts() -> tuple[M1ResearchProgramSynthesis, M1ResearchProgramClosure]:
    synthesis = M1ResearchProgramSynthesis.create()
    return synthesis, M1ResearchProgramClosure.create(synthesis)


def record(hypothesis: HypothesisCode) -> HypothesisAuthorityRecord:
    return next(item for item in authority_records() if item.hypothesis == hypothesis)


def test_ledger_and_all_five_closure_authorities_are_exact() -> None:
    synthesis, _ = artifacts()
    assert synthesis.ledger_hash == LEDGER_HASH
    assert tuple(item.hypothesis for item in synthesis.hypotheses) == (
        "H1",
        "H2",
        "H3",
        "H4",
        "H5",
    )
    assert record("H1").closure_hash == (
        "afcd33caa749a12ae711af83b68294f02efd78ed039d885608ece580c35c1717"
    )
    assert record("H2").closure_hash == (
        "88686b9e90b33952afc0b349fb77ba22b946d3482dc315bfde4db68db931d52e"
    )
    assert record("H3").closure_hash == (
        "2df91cd8a4708d52b0633a1e241f3c3b160b15cb76848827c1eedc694b4c9b97"
    )
    assert record("H4").closure_hash == (
        "ca59c2fbbbe1d769b2814eef4f71cc3fc46add68fc30d0170715ae11cd7239c1"
    )
    assert record("H5").closure_hash == (
        "7a164759adc4995b758160cbb58934aced297058d435c7ca20d9a40f0c50d371"
    )


def test_replicated_class_requires_valid_development_and_validation() -> None:
    replicated = tuple(
        item.hypothesis
        for item in authority_records()
        if item.primary_evidence_class
        == "REPLICATED_ACROSS_DEVELOPMENT_AND_HYPOTHESIS_SPECIFIC_VALIDATION"
    )
    assert replicated == ("H1", "H2", "H4")
    for hypothesis in replicated:
        item = record(hypothesis)
        assert "3_OF_3_SUPPORTED" in item.development_evidence
        assert "3_OF_3_SUPPORTED" in item.validation_evidence


def test_h3_cannot_be_promoted_to_replicated() -> None:
    h3 = record("H3")
    assert h3.primary_evidence_class == (
        "DEVELOPMENT_EVIDENCE_INSUFFICIENT_FOR_VALIDATION"
    )
    assert h3.frozen_candidate == "NONE"
    assert h3.validation_evidence == "NOT_EXECUTED_FOR_EXPOSURE_CONTROL"


def test_h5_cannot_be_promoted_to_replicated() -> None:
    h5 = record("H5")
    assert h5.primary_evidence_class == "DEVELOPMENT_SUPPORTED_ONLY"
    assert h5.additional_evidence_classes == ("VALIDATION_INVALIDATED",)
    assert h5.assembly_status == "RESEARCH_ONLY_NOT_VALIDATED"


def test_engineering_invalidation_is_not_hypothesis_falsification() -> None:
    h5 = record("H5")
    assert "INVALIDATED_BY_ENGINEERING_FAILURE" in h5.validation_evidence
    assert h5.primary_evidence_class != "UNSUPPORTED"


def test_only_replicated_mechanisms_are_assembly_eligible() -> None:
    synthesis, closure = artifacts()
    eligible = tuple(
        item.hypothesis
        for item in synthesis.hypotheses
        if item.assembly_status == "ELIGIBLE_FOR_ASSEMBLY_CONSIDERATION"
    )
    assert eligible == ("H1", "H2", "H4")
    assert len(closure.assembly_eligible_mechanisms) == 3


def test_h3_is_excluded_and_h5_remains_research_only() -> None:
    _, closure = artifacts()
    assert closure.ineligible_mechanisms == ("H3 Exposure Control",)
    assert closure.research_only_mechanisms == ("H5 Economic Carry",)


def test_no_combination_execution_or_additive_validation_assumption() -> None:
    synthesis, _ = artifacts()
    assert synthesis.anti_combination_rule == ANTI_COMBINATION_RULE
    assert synthesis.additive_evidence_assumption_allowed is False
    assert synthesis.m2_input_registry.assembly_protocol_required_before_combination
    assert synthesis.strategy_runs == 0
    assert synthesis.backtests == 0


def test_development_and_validation_contamination_are_exact() -> None:
    synthesis, _ = artifacts()
    development, validation = synthesis.dataset_governance_matrix[:2]
    assert development.period == "2010-2017"
    assert development.current_state == ("MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET")
    assert development.observed_by == (
        "H1",
        "H2",
        "H3",
        "H4",
        "H5 Development",
    )
    assert validation.period == "2018-2021"
    assert validation.current_state == ("MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET")
    assert "H5_FAILED_ATTEMPT_EXPOSED" in validation.observed_by
    assert "H3 NOT_EXECUTED" in validation.observed_by


def test_historical_year_states_and_2027_protection_are_exact() -> None:
    synthesis, closure = artifacts()
    years = {
        item.period: item.current_state for item in synthesis.dataset_governance_matrix
    }
    assert years["2024"] == "OBSERVED / OOS"
    assert years["2025"] == "EVALUATED / STRICT_HOLDOUT_CONSUMED"
    assert years["2026"] == "CONTAMINATED / PARTIALLY_EVALUATED"
    assert years["2027"] == "NOT_FETCHED / NOT_OBSERVED"
    assert closure.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"


def test_invalidated_attempt_registry_preserves_h5_exposure() -> None:
    synthesis, _ = artifacts()
    attempt = synthesis.invalidated_attempt_registry[0]
    assert attempt.hypothesis == "H5"
    assert attempt.exposure_classification == (
        "RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED"
    )
    assert attempt.research_conclusion == "NONE"
    assert attempt.clean_retry_allowed is False


def test_economic_evidence_cannot_change_mechanism_classification() -> None:
    synthesis, _ = artifacts()
    economics = {item.hypothesis: item for item in synthesis.economic_evidence_matrix}
    assert economics["H2"].economic_evidence_state == "ECONOMICALLY_MIXED"
    assert economics["H4"].economic_evidence_state == (
        "ECONOMICALLY_POSITIVE_VS_BASELINE_BUT_BENCHMARK_LAGGING"
    )
    assert record("H2").primary_evidence_class.startswith("REPLICATED_")
    assert record("H4").primary_evidence_class.startswith("REPLICATED_")


def test_fifteen_percent_target_is_aspirational_only() -> None:
    synthesis, _ = artifacts()
    assert synthesis.aspirational_target_classification == (
        "ASPIRATIONAL_RESEARCH_TARGET"
    )


def test_holdout_is_scarce_and_not_an_engineering_retry_resource() -> None:
    synthesis, _ = artifacts()
    assert synthesis.holdout_scarcity_principle == "SCARCE_RESEARCH_RESOURCE"
    assert synthesis.future_2027_policy == (
        "PRESERVE_2027_FOR_FUTURE_PREREGISTERED_STRATEGY_LEVEL_EVALUATION"
    )


def test_program_is_complete_with_zero_active_hypotheses() -> None:
    synthesis, closure = artifacts()
    assert synthesis.active_m1_hypotheses == 0
    assert closure.active_m1_hypotheses == 0
    assert closure.m1_program_state == "M1_RESEARCH_PROGRAM_COMPLETE"


def test_zero_execution_and_no_approval_paper_or_live() -> None:
    synthesis, closure = artifacts()
    counters = (
        synthesis.strategy_runs,
        synthesis.benchmark_runs,
        synthesis.backtests,
        synthesis.replay_runs,
        synthesis.accounting_runs,
        synthesis.metrics_runs,
        synthesis.provider_calls,
        synthesis.snapshot_delta,
        synthesis.strategy_version_delta,
        synthesis.approval_delta,
        synthesis.production_side_effects,
    )
    assert counters == (0,) * 11
    assert closure.strategy_approval is False
    assert closure.paper_authorization is False
    assert closure.live_authorization is False


def test_synthesis_and_closure_are_deterministic() -> None:
    assert artifacts() == artifacts()


def test_store_reload_and_identity_chain(tmp_path: Path) -> None:
    synthesis, closure = artifacts()
    store = M1ResearchProgramClosureStore(tmp_path)
    store.write_synthesis(synthesis)
    store.write_closure(closure)
    assert store.is_complete()
    assert store.load_synthesis() == synthesis
    assert store.load_closure() == closure


def test_store_rejects_tamper_and_identity_conflict(tmp_path: Path) -> None:
    synthesis, _ = artifacts()
    store = M1ResearchProgramClosureStore(tmp_path)
    store.write_synthesis(synthesis)
    payload = store.synthesis_path.read_text().replace(
        "M1-07 Alpha Vantage real-market smoke",
        "tampered provenance",
    )
    store.synthesis_path.write_text(payload)
    with pytest.raises(ResearchProtocolError):
        store.load_synthesis()
    with pytest.raises(ResearchProtocolError):
        store.write_synthesis(synthesis)


def test_m2_handoff_is_not_m2_execution() -> None:
    synthesis, closure = artifacts()
    assert closure.m2_handoff_status == (
        "READY_FOR_M1_FINAL_ENGINEERING_CLOSURE_AND_M2_HANDOFF"
    )
    assert synthesis.m2_input_registry.original_baseline == (
        "simple_trend_filter_target_percent@1.0.0"
    )
    assert synthesis.strategy_runs == 0
