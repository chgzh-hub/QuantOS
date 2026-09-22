"""Synthetic-only M1-40 closure and readiness tests."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from quantos.research.turnover_control_closure_hypothesis5_readiness_artifacts import (
    TurnoverControlClosureHypothesis5ReadinessStore,
)
from quantos.research.turnover_control_closure_hypothesis5_readiness_models import (
    BASELINE_IDENTITY,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    DEVELOPMENT_SNAPSHOT_HASH,
    H4_CANDIDATE_25_STATE,
    H4_CANDIDATE_50_STATE,
    H4_CLOSURE_STATE,
    H4_PROHIBITED_ACTIONS,
    H5_DATA_REQUIREMENTS,
    HYPOTHESIS_4_HASH,
    HYPOTHESIS_5_HASH,
    HYPOTHESIS_5_MECHANISM,
    HYPOTHESIS_5_PREDICTION,
    HYPOTHESIS_5_STATEMENT,
    LEDGER_HASH,
    SYNTHESIS_HASH,
    UNRESOLVED_CHANGED_DIMENSION,
    UNRESOLVED_CONTROLLED_LAYER,
    VALIDATION_EVALUATION_HASH,
    VALIDATION_PROTOCOL_HASH,
    VALIDATION_SEAL_HASH,
    VALIDATION_SNAPSHOT_HASH,
    Hypothesis5ContaminationStatus,
    Hypothesis5DatasetStatus,
    Hypothesis5SemanticQuestion,
    M140ResearchGuard,
    M140SideEffects,
    QuestionName,
    finalize_closure,
    finalize_readiness,
)
from quantos.research.turnover_control_development_protocol import (
    TurnoverMechanismMetrics,
)
from quantos.research.turnover_control_evidence_synthesis_models import (
    Instrument,
    MechanismEvidence,
    Period,
)

INSTRUMENTS: tuple[Instrument, Instrument, Instrument] = ("SPY", "QQQ", "IWM")


def _mechanism(*, candidate: bool) -> TurnoverMechanismMetrics:
    return TurnoverMechanismMetrics(
        raw_regime_transition_count=8 if candidate else 10,
        off_to_on_transition_count=4 if candidate else 5,
        on_to_off_transition_count=4 if candidate else 5,
        round_trip_count=4 if candidate else 5,
        average_holding_duration=Decimal("8") if candidate else Decimal("6"),
        time_invested=Decimal("0.60"),
        average_capital_deployed=Decimal("0.59"),
        turnover=Decimal("2") if candidate else Decimal("3"),
        execution_cost=Decimal("20") if candidate else Decimal("30"),
    )


def _evidence(period: Period, instrument: Instrument) -> MechanismEvidence:
    return MechanismEvidence(
        period=period,
        instrument=instrument,
        comparator=_mechanism(candidate=False),
        candidate=_mechanism(candidate=True),
        raw_transition_delta=-2,
        turnover_delta=Decimal("-1"),
        execution_cost_delta=Decimal("-10"),
        transition_sanity=True,
        direction_integrity=True,
        supported=True,
    )


def _closure() -> Any:
    return finalize_closure(
        {
            "hypothesis_name": "Turnover Control",
            "hypothesis_hash": HYPOTHESIS_4_HASH,
            "ledger_hash": LEDGER_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "validation_protocol_hash": VALIDATION_PROTOCOL_HASH,
            "validation_seal_hash": VALIDATION_SEAL_HASH,
            "validation_evaluation_hash": VALIDATION_EVALUATION_HASH,
            "synthesis_hash": SYNTHESIS_HASH,
            "frozen_candidate_bps": 25,
            "candidate_25_state": H4_CANDIDATE_25_STATE,
            "candidate_50_state": H4_CANDIDATE_50_STATE,
            "development_evidence": tuple(
                _evidence("DEVELOPMENT", item) for item in INSTRUMENTS
            ),
            "validation_evidence": tuple(
                _evidence("VALIDATION", item) for item in INSTRUMENTS
            ),
            "development_supported_count": 3,
            "validation_supported_count": 3,
            "validation_classification": "HYPOTHESIS_SPECIFIC_VALIDATION",
            "mechanism_state": "MECHANISM_REPLICATED",
            "economic_state": (
                "ECONOMICALLY_POSITIVE_VS_BASELINE_BUT_BENCHMARK_LAGGING"
            ),
            "benchmark_context": (
                "FULLY_INVESTED_BENCHMARK_RETURN_HIGHER_ON_ALL_SIX_COMPARISONS"
            ),
            "future_holdout_decision": ("DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION"),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "prohibited_future_actions": H4_PROHIBITED_ACTIONS,
            "closure_state": H4_CLOSURE_STATE,
            "side_effects": M140SideEffects(),
            "code_provenance": "base_git:test;sources:{}",
        }
    )


def _datasets() -> tuple[Hypothesis5DatasetStatus, Hypothesis5DatasetStatus]:
    return (
        Hypothesis5DatasetStatus(
            role="DEVELOPMENT",
            dataset_snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
            evaluation_range="[2010-01-01, 2018-01-01)",
            state="MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET",
            observed_by_hypotheses=(
                "HYPOTHESIS_1",
                "HYPOTHESIS_2",
                "HYPOTHESIS_3",
                "HYPOTHESIS_4",
            ),
            hypothesis_5_executed=False,
            globally_unseen=False,
            reuse_requires_prior_protocol_freeze=True,
        ),
        Hypothesis5DatasetStatus(
            role="VALIDATION",
            dataset_snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            evaluation_range="[2018-01-01, 2022-01-01)",
            state="MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
            observed_by_hypotheses=(
                "HYPOTHESIS_1",
                "HYPOTHESIS_2",
                "HYPOTHESIS_4",
            ),
            hypothesis_5_executed=False,
            globally_unseen=False,
            reuse_requires_prior_protocol_freeze=True,
        ),
    )


def _contamination() -> tuple[Hypothesis5ContaminationStatus, ...]:
    rows = (
        ("2010-2017", "OBSERVED_BY_HYPOTHESES_1_2_3_4", ("H1", "H2", "H3", "H4")),
        ("2018-2021", "OBSERVED_BY_HYPOTHESES_1_2_4", ("H1", "H2", "H4")),
        ("2025", "EVALUATED / STRICT_HOLDOUT_CONSUMED", ("M1-14",)),
        ("2026", "CONTAMINATED / PARTIALLY_EVALUATED", ("M1-07",)),
        ("2027", "NOT_FETCHED / NOT_OBSERVED", ()),
    )
    return tuple(
        Hypothesis5ContaminationStatus(
            interval=interval,
            state=state,
            observed_by=observed_by,
            hypothesis_5_executed=False,
            implication="synthetic evidence",
        )
        for interval, state, observed_by in rows
    )


def _questions(*, resolved: bool) -> tuple[Hypothesis5SemanticQuestion, ...]:
    names: tuple[QuestionName, ...] = (
        "CHANGED_DIMENSION",
        "CONTROLLED_LAYER",
        "CARRY_ECONOMIC_SOURCE",
        "CORPORATE_ACTION_DEPENDENCY",
        "TARGET_EXPOSURE_SEMANTICS",
        "ENTRY_SEMANTICS",
        "EXIT_SEMANTICS",
        "HOLDING_PERIOD_SEMANTICS",
        "RETURN_PRICE_CASHFLOW_COST_DEPENDENCE",
        "PORTFOLIO_STATE_DEPENDENCE",
        "FUTURE_INFORMATION_DEPENDENCE",
        "LOOKAHEAD_PREVENTION",
        "INDEPENDENCE_FROM_H1_H4",
        "EXISTING_DATA_ACCOUNTING_SUPPORT",
        "REMAINING_LEDGER_AMBIGUITY",
    )
    known = {
        "CARRY_ECONOMIC_SOURCE",
        "CORPORATE_ACTION_DEPENDENCY",
        "FUTURE_INFORMATION_DEPENDENCE",
        "INDEPENDENCE_FROM_H1_H4",
        "EXISTING_DATA_ACCOUNTING_SUPPORT",
    }
    return tuple(
        Hypothesis5SemanticQuestion(
            question=name,
            resolved=resolved or name in known,
            evidence="synthetic semantic evidence",
        )
        for name in names
    )


def _readiness(*, all_resolved: bool = False) -> Any:
    development, validation = _datasets()
    return finalize_readiness(
        {
            "hypothesis_4_closure_hash": _closure().closure_hash,
            "hypothesis_name": HYPOTHESIS_5_MECHANISM,
            "hypothesis_hash": HYPOTHESIS_5_HASH,
            "ledger_hash": LEDGER_HASH,
            "ledger_status": "PROPOSED",
            "original_priority": 5,
            "original_statement": HYPOTHESIS_5_STATEMENT,
            "original_mechanism_description": HYPOTHESIS_5_MECHANISM,
            "original_falsifiable_prediction": HYPOTHESIS_5_PREDICTION,
            "baseline_identity": BASELINE_IDENTITY,
            "baseline_source": "M1_16_LEDGER_EXPERIMENT_FIXED_VARIABLES",
            "independent_from_signal_persistence": True,
            "independent_from_holding_constraint": True,
            "independent_from_exposure_control": True,
            "independent_from_turnover_control": True,
            "combination_authorized": False,
            "single_changed_dimension": (
                "synthetic_explicit_continuity_variable"
                if all_resolved
                else UNRESOLVED_CHANGED_DIMENSION
            ),
            "controlled_layer": (
                "synthetic_explicit_layer"
                if all_resolved
                else UNRESOLVED_CONTROLLED_LAYER
            ),
            "economic_carry_source": (
                "INCIDENTAL_DIVIDEND_ENTITLEMENT_FROM_HOLDING_CONTINUITY"
            ),
            "corporate_action_dependency": (
                "AUTHORITATIVE_FROZEN_CORPORATE_ACTION_FACTS_REQUIRED"
            ),
            "semantic_questions": _questions(resolved=all_resolved),
            "data_requirements": H5_DATA_REQUIREMENTS,
            "candidate_values_selected": False,
            "candidate_values": (),
            "development_dataset": development,
            "validation_dataset": validation,
            "contamination_map": _contamination(),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "readiness_rationale": ("synthetic rationale",),
            "required_next_action": (
                "HYPOTHESIS_5_SEMANTIC_RESOLUTION_AND_READINESS_AMENDMENT"
            ),
            "side_effects": M140SideEffects(),
            "code_provenance": "base_git:test;sources:{}",
        }
    )


def test_h4_closure_binds_exact_synthesis_and_state() -> None:
    item = _closure()
    assert item.synthesis_hash == SYNTHESIS_HASH
    assert item.closure_state == H4_CLOSURE_STATE
    assert item.development_supported_count == 3
    assert item.validation_supported_count == 3
    assert item.validation_classification == "HYPOTHESIS_SPECIFIC_VALIDATION"


def test_h4_candidates_are_frozen_without_rescue() -> None:
    item = _closure()
    assert item.candidate_25_state == H4_CANDIDATE_25_STATE
    assert item.candidate_50_state == H4_CANDIDATE_50_STATE
    assert item.prohibited_future_actions == H4_PROHIBITED_ACTIONS
    with pytest.raises(ValueError, match="governance closure"):
        M140ResearchGuard.reject("H4_CANDIDATE_RESCUE")


def test_h5_exact_fifth_ledger_identity_is_frozen() -> None:
    item = _readiness()
    assert item.hypothesis_name == "Economic Carry"
    assert item.hypothesis_hash == HYPOTHESIS_5_HASH
    assert item.ledger_status == "PROPOSED"
    assert item.original_priority == 5
    assert item.original_statement == HYPOTHESIS_5_STATEMENT
    assert item.original_mechanism_description == HYPOTHESIS_5_MECHANISM
    assert item.original_falsifiable_prediction == HYPOTHESIS_5_PREDICTION


def test_no_mechanism_or_candidate_is_invented() -> None:
    item = _readiness()
    assert item.single_changed_dimension == UNRESOLVED_CHANGED_DIMENSION
    assert item.controlled_layer == UNRESOLVED_CONTROLLED_LAYER
    assert item.candidate_values_selected is False
    assert item.candidate_values == ()
    assert "yield" not in " ".join(item.candidate_values).lower()


def test_ambiguous_semantics_fail_closed() -> None:
    item = _readiness()
    assert item.readiness_state == "NOT_READY"
    assert "CHANGED_DIMENSION" in item.unresolved_semantic_fields
    assert "CONTROLLED_LAYER" in item.unresolved_semantic_fields
    assert "ENTRY_SEMANTICS" in item.unresolved_semantic_fields
    assert "EXIT_SEMANTICS" in item.unresolved_semantic_fields
    assert "LOOKAHEAD_PREVENTION" in item.unresolved_semantic_fields


def test_explicit_synthetic_semantics_can_be_ready() -> None:
    item = _readiness(all_resolved=True)
    assert item.readiness_state == "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
    assert item.unresolved_semantic_fields == ()
    assert item.candidate_values == ()


def test_h5_is_independent_from_h1_through_h4() -> None:
    item = _readiness()
    assert item.independent_from_signal_persistence
    assert item.independent_from_holding_constraint
    assert item.independent_from_exposure_control
    assert item.independent_from_turnover_control
    assert item.combination_authorized is False
    assert item.baseline_identity == BASELINE_IDENTITY


def test_dataset_contamination_is_exact() -> None:
    item = _readiness()
    assert item.development_dataset.observed_by_hypotheses == (
        "HYPOTHESIS_1",
        "HYPOTHESIS_2",
        "HYPOTHESIS_3",
        "HYPOTHESIS_4",
    )
    assert item.validation_dataset.observed_by_hypotheses == (
        "HYPOTHESIS_1",
        "HYPOTHESIS_2",
        "HYPOTHESIS_4",
    )
    assert item.development_dataset.globally_unseen is False
    assert item.validation_dataset.globally_unseen is False


def test_2027_and_zero_execution_gate() -> None:
    item = _readiness()
    assert item.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert item.year_2027_metadata_count == 0
    assert set(item.side_effects.model_dump().values()) == {0}
    for action in (
        "PROVIDER_ACCESS",
        "STRATEGY_RUN",
        "BENCHMARK_RUN",
        "BACKTEST_RUN",
        "REPLAY_RUN",
        "METRICS_RUN",
        "SNAPSHOT_CREATION",
        "STRATEGY_VERSION_CREATION",
        "CANDIDATE_SELECTION",
        "APPROVAL",
        "PAPER",
        "LIVE",
        "PRODUCTION_WRITE",
    ):
        with pytest.raises(ValueError, match="governance closure"):
            M140ResearchGuard.reject(action)
    with pytest.raises(ValueError, match="governance closure"):
        M140ResearchGuard.reject("UNKNOWN", year=2027)


def test_closure_and_readiness_are_deterministic_reloadable_and_tamper_evident(
    tmp_path: Path,
) -> None:
    first_closure = _closure()
    second_closure = _closure()
    first_readiness = _readiness()
    second_readiness = _readiness()
    assert first_closure == second_closure
    assert first_readiness == second_readiness
    store = TurnoverControlClosureHypothesis5ReadinessStore(tmp_path)
    store.write_closure(first_closure)
    store.write_readiness(first_readiness)
    assert store.load_closure() == first_closure
    assert store.load_readiness() == first_readiness
    store.readiness_path.write_text(
        store.readiness_path.read_text().replace(
            '"readiness_state": "NOT_READY"',
            '"readiness_state": "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"',
        )
    )
    with pytest.raises(Exception, match="integrity"):
        store.load_readiness()


def test_model_level_tamper_detection() -> None:
    document = _closure().model_dump()
    document["frozen_candidate_bps"] = 50
    with pytest.raises(ValidationError):
        type(_closure()).model_validate(document)
