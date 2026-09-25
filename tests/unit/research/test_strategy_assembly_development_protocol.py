"""Synthetic governance tests for the immutable M2-02 protocol."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.m1_engineering_closure_models import M1ToM2Handoff
from quantos.research.m1_program_closure_models import (
    M1ResearchProgramClosure,
    M1ResearchProgramSynthesis,
)
from quantos.research.strategy_assembly_architecture_models import (
    StrategyAssemblyArchitectureDecision,
    StrategyAssemblySemanticSpecification,
)
from quantos.research.strategy_assembly_development_protocol_artifacts import (
    StrategyAssemblyDevelopmentProtocolStore,
)
from quantos.research.strategy_assembly_development_protocol_models import (
    AssemblyCandidateAssessment,
    StrategyAssemblyDevelopmentProtocol,
    comparison_matrix,
    select_next_stage_candidate,
)


def protocol() -> StrategyAssemblyDevelopmentProtocol:
    synthesis = M1ResearchProgramSynthesis.create()
    closure = M1ResearchProgramClosure.create(synthesis)
    handoff = M1ToM2Handoff.create(synthesis, closure)
    decision = StrategyAssemblyArchitectureDecision.create()
    specification = StrategyAssemblySemanticSpecification.create(handoff, decision)
    return StrategyAssemblyDevelopmentProtocol.create(handoff, decision, specification)


def assessments(
    c2: bool, c3: bool, c4: bool
) -> tuple[AssemblyCandidateAssessment, ...]:
    return (
        AssemblyCandidateAssessment(configuration="C2", interaction_acceptable=c2),
        AssemblyCandidateAssessment(configuration="C3", interaction_acceptable=c3),
        AssemblyCandidateAssessment(configuration="C4", interaction_acceptable=c4),
    )


def test_exact_configuration_registry_and_frozen_parameters() -> None:
    value = protocol()
    assert tuple((item.code, item.name) for item in value.configurations) == (
        ("C0", "BASELINE"),
        ("C1", "H4_ONLY"),
        ("C2", "H4_PLUS_H1"),
        ("C3", "H4_PLUS_H2"),
        ("C4", "H4_PLUS_H1_PLUS_H2"),
    )
    assert tuple(item.enabled_mechanisms for item in value.configurations) == (
        (),
        ("H4",),
        ("H4", "H1"),
        ("H4", "H2"),
        ("H4", "H1", "H2"),
    )
    assert {
        (
            item.h1_confirmation_bars,
            item.h2_minimum_holding_bars,
            item.h4_hysteresis_band_bps,
        )
        for item in value.configurations
    } == {
        (None, None, None),
        (None, None, 25),
        (2, None, 25),
        (None, 2, 25),
        (2, 2, 25),
    }


def test_h3_h5_and_non_architecture_combinations_are_excluded() -> None:
    value = protocol()
    assert tuple(item.split()[0] for item in value.eligible_mechanisms) == (
        "H1", "H2", "H4"
    )
    assert all("H3" not in item.enabled_mechanisms for item in value.configurations)
    assert all("H5" not in item.enabled_mechanisms for item in value.configurations)
    assert len(value.excluded_conceptual_combinations) == 3


def test_configuration_hashes_are_deterministic_distinct_and_bound() -> None:
    first = protocol()
    second = protocol()
    first_hashes = tuple(item.configuration_hash for item in first.configurations)
    assert first_hashes == tuple(
        item.configuration_hash for item in second.configurations
    )
    assert len(set(first_hashes)) == 5
    assert all(
        item.layer_order == ("H4", "H1", "H2")
        and item.baseline_identity == "simple_trend_filter_target_percent@1.0.0"
        for item in first.configurations
    )


def test_questions_diagnostics_and_metrics_are_frozen() -> None:
    value = protocol()
    assert tuple(item.question_id for item in value.interaction_questions) == (
        "Q1",
        "Q2",
        "Q3",
        "Q4",
    )
    assert "execution cost" in value.primary_diagnostics
    assert "target/state desync count" in value.integrity_metrics
    assert value.integrity_anomaly_required_value == 0
    assert value.economic_metrics_classification == "DESCRIPTIVE_ONLY"
    assert "Sharpe" in value.economic_metrics


def test_comparison_matrix_is_exact_and_not_result_driven() -> None:
    value = protocol()
    assert comparison_matrix() == value.comparison_matrix
    assert tuple(
        (item.candidate, item.comparator) for item in value.comparison_matrix
    ) == (
        ("C1", "C0"),
        ("C2", "C1"),
        ("C3", "C1"),
        ("C4", "C1"),
        ("C4", "C2"),
        ("C4", "C3"),
    )
    assert value.result_driven_comparators_allowed is False


@pytest.mark.parametrize(
    ("candidate_assessments", "warning", "expected"),
    (
        (assessments(True, True, True), False, "C4"),
        (assessments(True, True, True), True, "ASSEMBLY_REDESIGN_REQUIRED"),
        (assessments(True, True, False), False, "ASSEMBLY_REDESIGN_REQUIRED"),
        (assessments(True, False, False), False, "C2"),
        (assessments(False, True, False), False, "C3"),
        (assessments(False, False, False), False, "NONE"),
    ),
)
def test_selection_rule(
    candidate_assessments: tuple[AssemblyCandidateAssessment, ...],
    warning: bool,
    expected: str,
) -> None:
    assert (
        select_next_stage_candidate(
            candidate_assessments, c4_redundancy_warning=warning
        )
        == expected
    )


def test_selection_rejects_incomplete_assessments() -> None:
    with pytest.raises(ValueError, match="exactly C2, C3, and C4"):
        select_next_stage_candidate(
            assessments(True, True, True)[:2], c4_redundancy_warning=False
        )


def test_dataset_and_future_matrix_governance() -> None:
    value = protocol()
    assert value.development_dataset.period == "2010-2017"
    assert (
        value.development_dataset.classification
        == "MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET"
    )
    assert value.validation_dataset.period == "2018-2021"
    assert value.development_dataset.access_authorized_in_m2_02 is False
    assert value.validation_dataset.access_authorized_in_m2_02 is False
    assert value.instruments == ("SPY", "QQQ", "IWM")
    assert (
        value.future_formal_strategy_runs,
        value.future_replay_runs,
        value.future_expected_backtest_delta,
        value.future_new_benchmark_runs,
    ) == (15, 15, 30, 0)


def test_no_grid_no_rescue_and_zero_execution_gate() -> None:
    value = protocol()
    assert value.no_grid_search_rule
    assert value.no_rescue_rule
    assert value.parameter_tuning_allowed is False
    assert value.architecture_reorder_allowed is False
    assert value.future_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert (
        value.strategy_runs,
        value.backtests,
        value.replay_runs,
        value.metrics_runs,
        value.provider_calls,
        value.snapshot_delta,
        value.approval_delta,
        value.paper_live_delta,
        value.future_2027_access,
    ) == (0, 0, 0, 0, 0, 0, 0, 0, 0)


def test_protocol_identity_is_deterministic_and_reloadable(tmp_path: Path) -> None:
    first = protocol()
    second = protocol()
    assert first.protocol_id == second.protocol_id
    assert first.protocol_hash == second.protocol_hash
    store = StrategyAssemblyDevelopmentProtocolStore(tmp_path)
    store.write(first)
    store.write(first)
    assert store.load() == first


def test_protocol_tamper_fails_closed(tmp_path: Path) -> None:
    store = StrategyAssemblyDevelopmentProtocolStore(tmp_path)
    store.write(protocol())
    payload = json.loads(store.protocol_path.read_text())
    payload["future_2027_access"] = 1
    store.protocol_path.write_text(json.dumps(payload))
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load()


def test_protocol_identity_conflict_fails_closed(tmp_path: Path) -> None:
    store = StrategyAssemblyDevelopmentProtocolStore(tmp_path)
    value = protocol()
    store.write(value)
    store.protocol_path.write_text("{}")
    with pytest.raises(ResearchProtocolError, match="identity conflict"):
        store.write(value)
