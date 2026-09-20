"""M1-33 Hypothesis 3 closure and Hypothesis 4 readiness tests."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.hypothesis3_closure_hypothesis4_readiness_artifacts import (
    Hypothesis3ClosureHypothesis4ReadinessStore,
)
from quantos.research.hypothesis3_closure_hypothesis4_readiness_models import (
    ALLOWED_NEXT_ACTION,
    BASELINE_IDENTITY,
    CANDIDATE_DESIGN_CONSTRAINTS,
    CANDIDATE_SET,
    CLOSURE_STATE,
    DEVELOPMENT_CONTAMINATION,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_OBSERVATION_STATE,
    DEVELOPMENT_PROTOCOL_HASH,
    DEVELOPMENT_SNAPSHOT_HASH,
    HYPOTHESIS_3_HASH,
    HYPOTHESIS_4_HASH,
    HYPOTHESIS_4_MECHANISM,
    HYPOTHESIS_4_PREDICTION,
    HYPOTHESIS_4_STATEMENT,
    LEDGER_HASH,
    PROHIBITED_EXPOSURE_ACTIONS,
    PROVENANCE_AMENDMENT_HASH,
    READINESS_AMENDMENT_HASH,
    SEMANTIC_SPECIFICATION_HASH,
    UNRESOLVED_CHANGED_DIMENSION,
    VALIDATION_AUTHORIZATION,
    VALIDATION_SNAPSHOT_HASH,
    ExposureCandidateClosureStatus,
    ExposureControlResearchClosure,
    Hypothesis4ContaminationStatus,
    Hypothesis4DatasetStatus,
    Hypothesis4SemanticQuestion,
    M133ResearchGuard,
    M133SideEffects,
    OpportunityCostSummary,
    QuestionName,
    RiskPreservationSummary,
    TurnoverControlResearchReadiness,
    finalize_closure,
    finalize_readiness,
)


def closure() -> ExposureControlResearchClosure:
    return finalize_closure(
        {
            "hypothesis_name": "Exposure Control",
            "hypothesis_hash": HYPOTHESIS_3_HASH,
            "ledger_hash": LEDGER_HASH,
            "semantic_specification_hash": SEMANTIC_SPECIFICATION_HASH,
            "readiness_amendment_hash": READINESS_AMENDMENT_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "provenance_amendment_hash": PROVENANCE_AMENDMENT_HASH,
            "development_observation_state": DEVELOPMENT_OBSERVATION_STATE,
            "logical_observations": 1,
            "candidate_set": CANDIDATE_SET,
            "candidates": (
                ExposureCandidateClosureStatus(
                    candidate=Decimal("0.25"),
                    supported_instrument_count=0,
                    multi_instrument_state="MULTI_INSTRUMENT_TRADEOFF_CRITERION_FAIL",
                    freeze_state="FROZEN_AFTER_DEVELOPMENT_NOT_SELECTED",
                ),
                ExposureCandidateClosureStatus(
                    candidate=Decimal("0.50"),
                    supported_instrument_count=1,
                    multi_instrument_state="MULTI_INSTRUMENT_TRADEOFF_CRITERION_FAIL",
                    freeze_state="FROZEN_AFTER_DEVELOPMENT_NOT_SELECTED",
                ),
            ),
            "selected_candidate": "NONE",
            "implementation_anomaly_state": "NO_IMPLEMENTATION_ANOMALY",
            "opportunity_cost_evidence": (
                OpportunityCostSummary(
                    candidate=Decimal("0.25"),
                    supported_instrument_count=3,
                    state="OPPORTUNITY_COST_DIRECTION_SUPPORTED_ALL_INSTRUMENTS",
                ),
                OpportunityCostSummary(
                    candidate=Decimal("0.50"),
                    supported_instrument_count=3,
                    state="OPPORTUNITY_COST_DIRECTION_SUPPORTED_ALL_INSTRUMENTS",
                ),
            ),
            "risk_preservation_evidence": (
                RiskPreservationSummary(
                    candidate=Decimal("0.25"),
                    spy_preserved=False,
                    qqq_preserved=False,
                    iwm_preserved=False,
                ),
                RiskPreservationSummary(
                    candidate=Decimal("0.50"),
                    spy_preserved=False,
                    qqq_preserved=False,
                    iwm_preserved=True,
                ),
            ),
            "closure_state": CLOSURE_STATE,
            "validation_authorization": VALIDATION_AUTHORIZATION,
            "validation_strategy_runs": 0,
            "accounting_fix_timing": "BEFORE_SUCCESSFUL_FORMAL_DEVELOPMENT_EXECUTION",
            "accounting_semantics": "CORPORATE_ACTION_ACCOUNTING_V1_UNCHANGED",
            "original_evaluation_preserved": True,
            "formal_run_repeated_for_provenance": False,
            "prohibited_future_actions": PROHIBITED_EXPOSURE_ACTIONS,
            "allowed_next_action": ALLOWED_NEXT_ACTION,
            "cross_hypothesis_contamination": DEVELOPMENT_CONTAMINATION,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "provider_calls": 0,
            "code_provenance": "base_git:test;sources:{}",
        }
    )


def datasets() -> tuple[Hypothesis4DatasetStatus, Hypothesis4DatasetStatus]:
    return (
        Hypothesis4DatasetStatus(
            role="DEVELOPMENT",
            dataset_snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
            evaluation_range="[2010-01-01, 2018-01-01)",
            state="MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET",
            observed_by_hypotheses=(
                "HYPOTHESIS_1",
                "HYPOTHESIS_2",
                "HYPOTHESIS_3",
            ),
            hypothesis_4_executed=False,
            globally_unseen=False,
            reuse_requires_prior_protocol_freeze=True,
        ),
        Hypothesis4DatasetStatus(
            role="VALIDATION",
            dataset_snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            evaluation_range="[2018-01-01, 2022-01-01)",
            state="MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
            observed_by_hypotheses=("HYPOTHESIS_1", "HYPOTHESIS_2"),
            hypothesis_4_executed=False,
            globally_unseen=False,
            reuse_requires_prior_protocol_freeze=True,
        ),
    )


def contamination() -> tuple[Hypothesis4ContaminationStatus, ...]:
    rows = (
        ("2010-2017", "OBSERVED_BY_HYPOTHESES_1_2_3", ("H1", "H2", "H3")),
        ("2018-2021", "OBSERVED_BY_HYPOTHESES_1_2", ("H1", "H2")),
        ("2025", "EVALUATED / STRICT_HOLDOUT_CONSUMED", ("M1-14",)),
        ("2026", "CONTAMINATED / PARTIALLY_EVALUATED", ("M1-07",)),
        ("2027", "NOT_FETCHED / NOT_OBSERVED", ()),
    )
    return tuple(
        Hypothesis4ContaminationStatus(
            interval=interval,
            state=state,
            observed_by=observed_by,
            hypothesis_4_executed=False,
            implication="test evidence",
        )
        for interval, state, observed_by in rows
    )


def semantic_questions(
    *, resolved: bool = False
) -> tuple[Hypothesis4SemanticQuestion, ...]:
    names: tuple[QuestionName, ...] = (
        "UNIQUE_CONTROL_VARIABLE",
        "CONTROLLED_OBJECT",
        "ENTRY_SEMANTICS",
        "EXIT_SEMANTICS",
        "TARGET_EXPOSURE_SEMANTICS",
        "TIME_DEPENDENCE",
        "COST_DEPENDENCE",
        "PORTFOLIO_STATE_DEPENDENCE",
        "SIGNAL_EXECUTION_LAYER_BOUNDARY",
        "INDEPENDENCE_FROM_PRIOR_HYPOTHESES",
    )
    return tuple(
        Hypothesis4SemanticQuestion(
            question=name,
            resolved=resolved or name == "INDEPENDENCE_FROM_PRIOR_HYPOTHESES",
            evidence="synthetic semantic evidence",
        )
        for name in names
    )


def readiness(
    *, all_semantics_resolved: bool = False
) -> TurnoverControlResearchReadiness:
    development, validation = datasets()
    return finalize_readiness(
        {
            "hypothesis_3_closure_hash": closure().closure_hash,
            "hypothesis_name": HYPOTHESIS_4_MECHANISM,
            "hypothesis_hash": HYPOTHESIS_4_HASH,
            "ledger_hash": LEDGER_HASH,
            "ledger_status": "PROPOSED",
            "original_priority": 4,
            "original_statement": HYPOTHESIS_4_STATEMENT,
            "original_mechanism_description": HYPOTHESIS_4_MECHANISM,
            "original_falsifiable_prediction": HYPOTHESIS_4_PREDICTION,
            "baseline_identity": BASELINE_IDENTITY,
            "baseline_source": "M1_16_LEDGER_EXPERIMENT_FIXED_VARIABLES",
            "independent_from_signal_persistence": True,
            "independent_from_holding_constraint": True,
            "independent_from_exposure_control": True,
            "combination_authorized": False,
            "single_changed_dimension": (
                "synthetic_explicit_turnover_control_variable"
                if all_semantics_resolved
                else UNRESOLVED_CHANGED_DIMENSION
            ),
            "semantic_questions": semantic_questions(resolved=all_semantics_resolved),
            "candidate_design_constraints": CANDIDATE_DESIGN_CONSTRAINTS,
            "candidate_values_selected": False,
            "candidate_values": (),
            "development_dataset": development,
            "validation_dataset": validation,
            "contamination_map": contamination(),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "readiness_rationale": ("synthetic rationale",),
            "side_effects": M133SideEffects(),
            "code_provenance": "base_git:test;sources:{}",
        }
    )


def test_hypothesis_3_closure_freezes_exact_development_result() -> None:
    item = closure()
    assert item.hypothesis_hash == HYPOTHESIS_3_HASH
    assert item.development_evaluation_hash == DEVELOPMENT_EVALUATION_HASH
    assert item.provenance_amendment_hash == PROVENANCE_AMENDMENT_HASH
    assert item.selected_candidate == "NONE"
    assert item.implementation_anomaly_state == "NO_IMPLEMENTATION_ANOMALY"
    assert tuple(value.supported_instrument_count for value in item.candidates) == (
        0,
        1,
    )
    assert all(
        value.supported_instrument_count == 3
        for value in item.opportunity_cost_evidence
    )
    assert item.validation_strategy_runs == 0
    assert item.validation_authorization == "NOT_AUTHORIZED_NO_DEVELOPMENT_CANDIDATE"


def test_hypothesis_3_candidates_are_frozen_without_rescue() -> None:
    item = closure()
    assert all(
        value.freeze_state == "FROZEN_AFTER_DEVELOPMENT_NOT_SELECTED"
        for value in item.candidates
    )
    assert item.prohibited_future_actions == PROHIBITED_EXPOSURE_ACTIONS
    for action in (
        "EXPOSURE_CONTROL_VALIDATION",
        "EXPOSURE_CONTROL_CANDIDATE_RESCUE",
    ):
        with pytest.raises(ResearchProtocolError, match="prohibits"):
            M133ResearchGuard.reject(action)


def test_hypothesis_3_closure_is_deterministic_and_tamper_detected() -> None:
    first = closure()
    second = closure()
    assert first == second
    document = first.model_dump()
    document["selected_candidate"] = "0.25"
    with pytest.raises(ValidationError):
        ExposureControlResearchClosure.model_validate(document)


def test_hypothesis_4_exact_ledger_identity_is_frozen() -> None:
    item = readiness()
    assert item.hypothesis_name == "Turnover Control"
    assert item.hypothesis_hash == HYPOTHESIS_4_HASH
    assert item.ledger_hash == LEDGER_HASH
    assert item.ledger_status == "PROPOSED"
    assert item.original_priority == 4
    assert item.original_statement == HYPOTHESIS_4_STATEMENT
    assert item.original_mechanism_description == HYPOTHESIS_4_MECHANISM
    assert item.original_falsifiable_prediction == HYPOTHESIS_4_PREDICTION


def test_ambiguous_semantics_fail_closed_without_invention() -> None:
    item = readiness()
    assert item.readiness_state == "NOT_READY"
    assert item.single_changed_dimension == UNRESOLVED_CHANGED_DIMENSION
    assert "UNIQUE_CONTROL_VARIABLE" in item.unresolved_semantic_fields
    assert "CONTROLLED_OBJECT" in item.unresolved_semantic_fields
    assert "SIGNAL_EXECUTION_LAYER_BOUNDARY" in item.unresolved_semantic_fields
    assert item.candidate_values_selected is False
    assert item.candidate_values == ()


def test_explicit_synthetic_semantics_can_be_ready() -> None:
    item = readiness(all_semantics_resolved=True)
    assert item.readiness_state == "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
    assert item.unresolved_semantic_fields == ()
    assert item.candidate_values == ()


def test_hypothesis_4_is_independent_from_first_three_hypotheses() -> None:
    item = readiness()
    assert item.independent_from_signal_persistence is True
    assert item.independent_from_holding_constraint is True
    assert item.independent_from_exposure_control is True
    assert item.combination_authorized is False
    assert item.baseline_identity == BASELINE_IDENTITY


def test_dataset_contamination_and_future_2027_are_frozen() -> None:
    item = readiness()
    assert item.development_dataset.observed_by_hypotheses == (
        "HYPOTHESIS_1",
        "HYPOTHESIS_2",
        "HYPOTHESIS_3",
    )
    assert item.validation_dataset.observed_by_hypotheses == (
        "HYPOTHESIS_1",
        "HYPOTHESIS_2",
    )
    assert item.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    with pytest.raises(ResearchProtocolError, match="prohibits"):
        M133ResearchGuard.reject("PRICE_READ", year=2027)


def test_zero_side_effect_contract() -> None:
    effects = readiness().side_effects
    assert set(effects.model_dump().values()) == {0}
    for action in (
        "PROVIDER_ACCESS",
        "STRATEGY_RUN",
        "BENCHMARK_RUN",
        "BACKTEST_RUN",
        "METRICS_RUN",
        "SNAPSHOT_CREATION",
        "STRATEGY_VERSION_CREATION",
        "APPROVAL",
        "PRODUCTION_WRITE",
    ):
        with pytest.raises(ResearchProtocolError, match="prohibits"):
            M133ResearchGuard.reject(action)


def test_artifact_reload_identity_conflict_and_tamper(tmp_path: Path) -> None:
    store = Hypothesis3ClosureHypothesis4ReadinessStore(tmp_path)
    closed = closure()
    ready = readiness()
    store.write_closure(closed)
    store.write_readiness(ready)
    assert store.load_closure() == closed
    assert store.load_readiness() == ready

    conflicting = closed.model_copy(update={"code_provenance": "changed"})
    with pytest.raises(ResearchProtocolError, match="identity conflict"):
        store.write_closure(conflicting)

    document = json.loads(store.readiness_path.read_text())
    document["candidate_values"] = ["invented"]
    store.readiness_path.write_text(json.dumps(document))
    with pytest.raises(ResearchProtocolError, match="integrity validation"):
        store.load_readiness()


def test_readiness_requires_matching_closure(tmp_path: Path) -> None:
    store = Hypothesis3ClosureHypothesis4ReadinessStore(tmp_path)
    with pytest.raises(ResearchProtocolError, match="requires"):
        store.write_readiness(readiness())
