"""Synthetic-only M1-29 closure and Exposure Control readiness tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.exposure_control_readiness_artifacts import (
    ExposureControlClosureReadinessStore,
)
from quantos.research.exposure_control_readiness_models import (
    CANDIDATE_2_PARAMETER_HASH,
    CANDIDATE_DESIGN_CONSTRAINTS,
    DEVELOPMENT_SNAPSHOT_HASH,
    HOLDING_STRATEGY_VERSION_ID,
    HYPOTHESIS_2_HASH,
    HYPOTHESIS_3_HASH,
    LEDGER_HASH,
    M1_28_SYNTHESIS_HASH,
    ORIGINAL_FALSIFIABLE_PREDICTION,
    ORIGINAL_HYPOTHESIS_STATEMENT,
    ORIGINAL_MECHANISM_DESCRIPTION,
    UNRESOLVED_FIELDS,
    VALIDATION_SNAPSHOT_HASH,
    CrossHypothesisContaminationStatus,
    ExposureControlReadinessCondition,
    ExposureControlReadinessGuard,
    HoldingConstraintResearchClosure,
    MultiHypothesisDatasetStatus,
    ReadinessSideEffects,
    finalize_closure,
    finalize_readiness,
)


def _closure_values() -> dict[str, object]:
    return {
        "hypothesis_hash": HYPOTHESIS_2_HASH,
        "m1_28_synthesis_hash": M1_28_SYNTHESIS_HASH,
        "development_supported_count": 3,
        "validation_supported_count": 3,
        "replication_state": "REPLICATED",
        "economic_state": "ECONOMICALLY_MIXED",
        "benchmark_higher_return_count": 6,
        "transaction_cost_burden": "MATERIAL",
        "future_holdout_readiness_decision": (
            "DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION"
        ),
        "closure_state": "MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED",
        "candidate_2_minimum_holding_bars": 2,
        "candidate_2_parameter_hash": CANDIDATE_2_PARAMETER_HASH,
        "candidate_2_freeze_state": "FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION",
        "candidate_3_status": "NOT_AUTHORIZED",
        "strategy_version_id": HOLDING_STRATEGY_VERSION_ID,
        "strategy_version_status": "TESTING",
        "approval_count": 0,
        "prohibited_future_actions": (
            "tune Candidate 2 under the same hypothesis",
            "run Candidate 3 as a rescue",
        ),
        "allowed_future_actions": (
            "evaluate Hypothesis 3 readiness from the Ledger",
        ),
        "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
        "year_2027_metadata_count": 0,
        "code_provenance": "synthetic",
    }


def _datasets() -> tuple[MultiHypothesisDatasetStatus, ...]:
    observed = cast(Any, ("HYPOTHESIS_1", "HYPOTHESIS_2"))
    return (
        MultiHypothesisDatasetStatus(
            role="DEVELOPMENT",
            dataset_snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
            evaluation_range="[2010-01-01, 2018-01-01)",
            state="MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET",
            observed_by_hypotheses=observed,
            hypothesis_3_executed=False,
            globally_unseen=False,
            reuse_requires_prior_protocol_freeze=True,
        ),
        MultiHypothesisDatasetStatus(
            role="VALIDATION",
            dataset_snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            evaluation_range="[2018-01-01, 2022-01-01)",
            state="MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
            observed_by_hypotheses=observed,
            hypothesis_3_executed=False,
            globally_unseen=False,
            reuse_requires_prior_protocol_freeze=True,
        ),
    )


def _contamination() -> tuple[CrossHypothesisContaminationStatus, ...]:
    rows = (
        (
            "2010-2017",
            "OBSERVED_BY_HYPOTHESIS_1_AND_HYPOTHESIS_2",
            ("Hypothesis 1", "Hypothesis 2"),
        ),
        (
            "2018-2021",
            "OBSERVED_BY_HYPOTHESIS_1_AND_HYPOTHESIS_2",
            ("Hypothesis 1", "Hypothesis 2"),
        ),
        ("2025", "EVALUATED / STRICT_HOLDOUT_CONSUMED", ("M1-14",)),
        ("2026", "CONTAMINATED / PARTIALLY_EVALUATED", ("M1-07",)),
        ("2027", "NOT_FETCHED / NOT_OBSERVED", ()),
    )
    return tuple(
        CrossHypothesisContaminationStatus(
            interval=interval,
            state=state,
            observed_by=observed_by,
            hypothesis_3_executed=False,
            implication="synthetic",
        )
        for interval, state, observed_by in rows
    )


def _conditions(*, explicit: bool) -> tuple[ExposureControlReadinessCondition, ...]:
    names = (
        "HYPOTHESIS_3_IDENTITY_VERIFIED",
        "ORIGINAL_LEDGER_STATUS_VALID",
        "INDEPENDENT_FROM_HYPOTHESES_1_AND_2",
        "BASELINE_IDENTITY_EXPLICIT",
        "ONLY_CHANGED_DIMENSION_EXPLICIT",
        "ENTRY_SEMANTICS_RESOLVABLE",
        "EXIT_SEMANTICS_RESOLVABLE",
        "EXPOSURE_SEMANTICS_RESOLVABLE",
        "NO_PERFORMANCE_SELECTED_CANDIDATES",
        "DATASET_CONTAMINATION_EXPLICIT",
        "NO_REAL_MARKET_EXECUTION",
        "FUTURE_2027_UNTOUCHED",
    )
    unresolved = {
        "ONLY_CHANGED_DIMENSION_EXPLICIT",
        "ENTRY_SEMANTICS_RESOLVABLE",
        "EXIT_SEMANTICS_RESOLVABLE",
        "EXPOSURE_SEMANTICS_RESOLVABLE",
    }
    return tuple(
        ExposureControlReadinessCondition(
            condition=cast(Any, name),
            satisfied=explicit or name not in unresolved,
            evidence="synthetic",
        )
        for name in names
    )


def _readiness_values(*, explicit: bool = False) -> dict[str, object]:
    development, validation = _datasets()
    return {
        "hypothesis_hash": HYPOTHESIS_3_HASH,
        "ledger_hash": LEDGER_HASH,
        "ledger_status": "PROPOSED",
        "exact_name": "Exposure Control",
        "original_intended_order": 3,
        "original_hypothesis_statement": ORIGINAL_HYPOTHESIS_STATEMENT,
        "original_mechanism_description": ORIGINAL_MECHANISM_DESCRIPTION,
        "original_falsifiable_prediction": ORIGINAL_FALSIFIABLE_PREDICTION,
        "independent_from_signal_persistence": True,
        "independent_from_holding_constraint": True,
        "combination_authorized": False,
        "baseline_identity": "simple_trend_filter_target_percent@1.0.0",
        "baseline_sma_period": 5,
        "baseline_target_percent": "1",
        "baseline_signal_persistence": False,
        "baseline_holding_constraint": False,
        "allowed_changed_dimension": (
            "DECLARED_TARGET_EXPOSURE_DIMENSION"
            if explicit
            else "UNRESOLVED_EXPOSURE_CONTROL_DIMENSION"
        ),
        "entry_semantics": (
            "DECLARED_UNCHANGED_ENTRY"
            if explicit
            else "UNRESOLVED_ENTRY_SEMANTICS"
        ),
        "exit_semantics": (
            "DECLARED_UNCHANGED_EXIT"
            if explicit
            else "UNRESOLVED_EXIT_SEMANTICS"
        ),
        "exposure_semantics": (
            "DECLARED_FIXED_ON_STATE_TARGET"
            if explicit
            else "UNRESOLVED_EXPOSURE_SEMANTICS"
        ),
        "unresolved_semantic_fields": () if explicit else UNRESOLVED_FIELDS,
        "candidate_design_constraints": CANDIDATE_DESIGN_CONSTRAINTS,
        "candidate_values_selected": False,
        "candidate_values": (),
        "development_dataset": development,
        "validation_dataset": validation,
        "contamination_map": _contamination(),
        "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
        "year_2027_metadata_count": 0,
        "readiness_conditions": _conditions(explicit=explicit),
        "readiness_rationale": ("synthetic",),
        "side_effects": ReadinessSideEffects(),
        "code_provenance": "synthetic",
    }


def test_m1_28_and_hypothesis_identities_are_exact() -> None:
    assert M1_28_SYNTHESIS_HASH == (
        "76e933107a8fce23e72769fc5c3028f2b1ebee1bf9ab9115e52fd059becff043"
    )
    assert HYPOTHESIS_2_HASH == (
        "a383114b7db79f2c4bcb95066665b9437087da8f11b23386bf4afedcc784c6a2"
    )
    assert HYPOTHESIS_3_HASH == (
        "1a9a9fdee69fad4b484184c3c1568588c425128b9a663b355d85d422d7c99085"
    )
    assert LEDGER_HASH == (
        "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
    )


def test_hypothesis_2_closure_is_exact_deterministic_and_frozen() -> None:
    first = finalize_closure(_closure_values())
    second = finalize_closure(_closure_values())
    assert first == second
    assert first.replication_state == "REPLICATED"
    assert first.economic_state == "ECONOMICALLY_MIXED"
    assert first.future_holdout_readiness_decision.startswith("DEFER_")
    assert first.candidate_2_freeze_state == (
        "FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION"
    )
    assert first.candidate_3_status == "NOT_AUTHORIZED"


def test_candidate_2_tuning_and_candidate_3_rescue_are_required_prohibitions() -> None:
    values = _closure_values()
    values["prohibited_future_actions"] = ("unrelated",)
    with pytest.raises(ValidationError, match="identity or freeze differs"):
        finalize_closure(values)


def test_exposure_control_identity_status_order_and_independence_are_exact() -> None:
    readiness = finalize_readiness(_readiness_values())
    assert readiness.exact_name == "Exposure Control"
    assert readiness.hypothesis_hash == HYPOTHESIS_3_HASH
    assert readiness.ledger_status == "PROPOSED"
    assert readiness.original_intended_order == 3
    assert readiness.independent_from_signal_persistence is True
    assert readiness.independent_from_holding_constraint is True
    assert readiness.combination_authorized is False


def test_ambiguous_ledger_semantics_fail_closed_not_ready() -> None:
    readiness = finalize_readiness(_readiness_values())
    assert readiness.allowed_changed_dimension == (
        "UNRESOLVED_EXPOSURE_CONTROL_DIMENSION"
    )
    assert readiness.unresolved_semantic_fields == UNRESOLVED_FIELDS
    assert readiness.readiness_state == "NOT_READY"


def test_fully_explicit_semantics_can_be_ready_without_candidate_values() -> None:
    readiness = finalize_readiness(_readiness_values(explicit=True))
    assert readiness.readiness_state == "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
    assert readiness.candidate_values_selected is False
    assert readiness.candidate_values == ()


def test_datasets_are_multi_hypothesis_observed_and_h3_unexecuted() -> None:
    readiness = finalize_readiness(_readiness_values())
    assert readiness.development_dataset.state == (
        "MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET"
    )
    assert readiness.validation_dataset.state == (
        "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"
    )
    assert readiness.development_dataset.hypothesis_3_executed is False
    assert readiness.validation_dataset.hypothesis_3_executed is False


def test_future_2027_and_zero_side_effects_are_exact() -> None:
    readiness = finalize_readiness(_readiness_values())
    assert readiness.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert readiness.year_2027_metadata_count == 0
    assert readiness.side_effects == ReadinessSideEffects()


@pytest.mark.parametrize(
    "action",
    (
        "PROVIDER_ACCESS",
        "PRICE_READ",
        "SNAPSHOT_CREATION",
        "STRATEGY_RUN",
        "BENCHMARK_RUN",
        "BACKTEST_RUN",
        "METRICS_RUN",
        "CANDIDATE_SELECTION",
        "CANDIDATE_3_RUN",
        "SIGNAL_PERSISTENCE_INHERITANCE",
        "HOLDING_CONSTRAINT_INHERITANCE",
        "COMBINATION",
        "NEW_STRATEGY_VERSION",
        "STRATEGY_APPROVAL",
    ),
)
def test_boundary_guard_rejects_execution_inheritance_and_combination(
    action: str,
) -> None:
    with pytest.raises(ValueError, match="closure and readiness assessment only"):
        ExposureControlReadinessGuard.reject(action)


def test_boundary_guard_rejects_2027() -> None:
    with pytest.raises(ValueError, match="closure and readiness assessment only"):
        ExposureControlReadinessGuard.reject("METADATA", year=2027)


def test_artifacts_reload_and_detect_tampering(tmp_path: Path) -> None:
    store = ExposureControlClosureReadinessStore(tmp_path)
    closure = finalize_closure(_closure_values())
    readiness = finalize_readiness(_readiness_values())
    store.write_closure(closure)
    store.write_readiness(readiness)
    assert store.load_closure() == closure
    assert store.load_readiness() == readiness

    store.readiness_path.write_text(
        store.readiness_path.read_text().replace(
            '"readiness_state": "NOT_READY"',
            '"readiness_state": "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"',
        )
    )
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load_readiness()


def test_closure_hash_tampering_is_rejected() -> None:
    closure = finalize_closure(_closure_values())
    payload = closure.model_dump(mode="json")
    payload["m1_28_synthesis_hash"] = "0" * 64
    with pytest.raises(ValidationError):
        HoldingConstraintResearchClosure.model_validate(payload)
