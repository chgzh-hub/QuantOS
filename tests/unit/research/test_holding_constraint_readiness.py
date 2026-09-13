"""Synthetic-only tests for M1-23 closure and readiness contracts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holding_constraint_readiness_artifacts import (
    HypothesisClosureReadinessStore,
)
from quantos.research.holding_constraint_readiness_models import (
    CANDIDATE_DESIGN_CONSTRAINTS,
    DEVELOPMENT_SNAPSHOT_HASH,
    EXECUTION_COST_HASH,
    FIXED_DIMENSIONS,
    HYPOTHESIS_1_HASH,
    HYPOTHESIS_2_HASH,
    LEDGER_HASH,
    M1_22_SYNTHESIS_HASH,
    SELECTED_PARAMETER_HASH,
    VALIDATION_SNAPSHOT_HASH,
    CrossHypothesisContaminationStatus,
    CrossHypothesisDatasetStatus,
    HoldingConstraintBoundaryGuard,
    HoldingConstraintSideEffects,
    HoldingCounterSemantics,
    HypothesisResearchReadinessCondition,
    ReadinessConditionName,
    SignalPersistenceResearchClosure,
    finalize_closure,
    finalize_readiness,
)


def _closure_values() -> dict[str, object]:
    return {
        "hypothesis_hash": HYPOTHESIS_1_HASH,
        "synthesis_hash": M1_22_SYNTHESIS_HASH,
        "replication_state": "REPLICATED",
        "economic_state": "ECONOMICALLY_MIXED",
        "strict_holdout_readiness_decision": (
            "DEFER_STRICT_HOLDOUT_PREREGISTRATION"
        ),
        "closure_state": "MECHANISM_REPLICATED_STRICT_HOLDOUT_DEFERRED",
        "candidate_2_confirmation_bars": 2,
        "candidate_2_parameter_hash": SELECTED_PARAMETER_HASH,
        "candidate_2_freeze_state": "FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION",
        "candidate_3_status": "NOT_AUTHORIZED",
        "strategy_version_status": "TESTING",
        "approval_count": 0,
        "prohibited_future_actions": (
            "tune Candidate 2 under the same Signal Persistence hypothesis",
            "run Candidate 3 as a rescue",
        ),
        "allowed_future_actions": (
            "any modification requires a new hypothesis and protocol",
        ),
        "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
        "year_2027_metadata_count": 0,
        "code_provenance": "synthetic",
    }


def _datasets() -> tuple[CrossHypothesisDatasetStatus, ...]:
    return (
        CrossHypothesisDatasetStatus(
            role="DEVELOPMENT",
            dataset_snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
            evaluation_range="[2010-01-01, 2018-01-01)",
            state="REUSED_OBSERVED_RESEARCH_DATASET",
            globally_unseen=False,
            reuse_requires_prior_protocol_freeze=True,
        ),
        CrossHypothesisDatasetStatus(
            role="VALIDATION",
            dataset_snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            evaluation_range="[2018-01-01, 2022-01-01)",
            state="CROSS_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
            globally_unseen=False,
            reuse_requires_prior_protocol_freeze=True,
        ),
    )


def _contamination() -> tuple[CrossHypothesisContaminationStatus, ...]:
    rows = (
        ("2010-2017", "OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT"),
        ("2018-2021", "OBSERVED_FOR_SIGNAL_PERSISTENCE_VALIDATION"),
        ("2025", "EVALUATED / STRICT_HOLDOUT_CONSUMED"),
        ("2026", "CONTAMINATED / PARTIALLY_EVALUATED"),
        ("2027", "NOT_FETCHED / NOT_OBSERVED"),
    )
    return tuple(
        CrossHypothesisContaminationStatus(
            interval=interval, state=state, implication="synthetic"
        )
        for interval, state in rows
    )


def _conditions(*, one_false: bool = False) -> tuple[Any, ...]:
    names: tuple[ReadinessConditionName, ...] = (
        "HYPOTHESIS_IDENTITY_VALID",
        "MECHANISM_INDEPENDENT_FROM_SIGNAL_PERSISTENCE",
        "BASELINE_FIXED",
        "EXIT_ONLY_CONSTRAINT",
        "HOLDING_COUNTER_SEMANTICS_DEFINED",
        "COST_EXECUTION_ACCOUNTING_UNCHANGED",
        "NO_REAL_DATA_EXECUTION",
        "CONTAMINATION_MAP_EXPLICIT",
        "NO_2027_ACCESS",
        "NO_PERFORMANCE_BASED_CANDIDATE_SELECTION",
    )
    return tuple(
        HypothesisResearchReadinessCondition(
            condition=name,
            satisfied=not one_false or index != 0,
            evidence="synthetic",
        )
        for index, name in enumerate(names)
    )


def _readiness_values(*, one_false: bool = False) -> dict[str, object]:
    development, validation = _datasets()
    return {
        "hypothesis_hash": HYPOTHESIS_2_HASH,
        "ledger_hash": LEDGER_HASH,
        "ledger_status": "PROPOSED",
        "mechanism_name": "Holding Constraint",
        "mechanism_definition": (
            "WHILE_LONG_BLOCK_EXIT_UNTIL_MINIMUM_FORMAL_EVALUATION_BARS_HELD"
        ),
        "baseline_runtime": "simple_trend_filter_target_percent@1.0.0",
        "baseline_sma_period": 5,
        "baseline_target_percent": "1",
        "baseline_signal_persistence": False,
        "baseline_entry_confirmation": False,
        "entry_semantics": "UNCHANGED_BASELINE_SMA5_ENTRY",
        "exit_semantics": "RAW_OFF_EXIT_IS_DELAYED_ONLY_WHILE_HELD_BARS_BELOW_MINIMUM",
        "no_forced_entry": True,
        "no_permanent_hold": True,
        "corporate_actions_continue": True,
        "allowed_changed_dimension": "MINIMUM_HOLDING_BARS_EXIT_ELIGIBILITY_ONLY",
        "fixed_dimensions": FIXED_DIMENSIONS,
        "holding_counter": HoldingCounterSemantics(
            unit="FORMAL_EVALUATION_BARS_WHILE_POSITION_IS_HELD",
            starts_on=(
                "FIRST_FORMAL_EVALUATION_BAR_AFTER_ENTRY_EXECUTION_COMPLETES"
            ),
            entry_execution_bar_counts=False,
            warmup_bars_count=False,
            calendar_days_count=False,
            execution_delay_adds_holding=False,
            increments_once_per_held_evaluation_bar=True,
        ),
        "whipsaw_definition": "CLOSED_CYCLE_EXIT_WITHIN_5_EVALUATION_BARS",
        "candidate_design_constraints": CANDIDATE_DESIGN_CONSTRAINTS,
        "candidate_set_frozen": False,
        "signal_persistence_combination": False,
        "development_dataset": development,
        "validation_dataset": validation,
        "contamination_map": _contamination(),
        "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
        "year_2027_metadata_count": 0,
        "execution_mode": "NEXT_BAR_CLOSE",
        "position_sizing": "TARGET_PERCENT_V1",
        "execution_cost_hash": EXECUTION_COST_HASH,
        "long_only": True,
        "cash_only": True,
        "leverage_allowed": False,
        "short_allowed": False,
        "readiness_conditions": _conditions(one_false=one_false),
        "side_effects": HoldingConstraintSideEffects(),
        "code_provenance": "synthetic",
    }


def test_hypothesis_1_closure_is_deterministic_and_frozen() -> None:
    first = finalize_closure(_closure_values())
    second = finalize_closure(_closure_values())
    assert first == second
    assert first.candidate_2_confirmation_bars == 2
    assert first.candidate_2_parameter_hash == SELECTED_PARAMETER_HASH
    assert first.candidate_2_freeze_state == (
        "FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION"
    )
    assert first.candidate_3_status == "NOT_AUTHORIZED"


def test_defer_cannot_become_permission_to_tune() -> None:
    values = _closure_values()
    values["prohibited_future_actions"] = ("run Candidate 3 as a rescue",)
    with pytest.raises(ValidationError, match="identity or freeze differs"):
        finalize_closure(values)


def test_holding_identity_and_independence_are_exact() -> None:
    readiness = finalize_readiness(_readiness_values())
    assert readiness.hypothesis_hash == HYPOTHESIS_2_HASH
    assert readiness.ledger_hash == LEDGER_HASH
    assert readiness.ledger_status == "PROPOSED"
    assert readiness.baseline_signal_persistence is False
    assert readiness.signal_persistence_combination is False
    assert readiness.entry_semantics == "UNCHANGED_BASELINE_SMA5_ENTRY"
    assert readiness.allowed_changed_dimension == (
        "MINIMUM_HOLDING_BARS_EXIT_ELIGIBILITY_ONLY"
    )


def test_holding_counter_excludes_entry_warmup_calendar_and_delay() -> None:
    counter = finalize_readiness(_readiness_values()).holding_counter
    assert counter.starts_on == (
        "FIRST_FORMAL_EVALUATION_BAR_AFTER_ENTRY_EXECUTION_COMPLETES"
    )
    assert counter.entry_execution_bar_counts is False
    assert counter.warmup_bars_count is False
    assert counter.calendar_days_count is False
    assert counter.execution_delay_adds_holding is False


def test_candidate_design_is_not_selected_or_grid_searched() -> None:
    readiness = finalize_readiness(_readiness_values())
    assert readiness.candidate_set_frozen is False
    assert "1-20 grid is prohibited" in readiness.candidate_design_constraints
    assert readiness.whipsaw_definition == (
        "CLOSED_CYCLE_EXIT_WITHIN_5_EVALUATION_BARS"
    )


def test_cross_hypothesis_contamination_and_2027_are_explicit() -> None:
    readiness = finalize_readiness(_readiness_values())
    assert readiness.development_dataset.state == "REUSED_OBSERVED_RESEARCH_DATASET"
    assert readiness.validation_dataset.state == (
        "CROSS_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"
    )
    assert readiness.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert readiness.year_2027_metadata_count == 0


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
        "SIGNAL_PERSISTENCE_COMBINATION",
        "ENTRY_CHANGE",
        "CANDIDATE_SELECTION",
        "WARMUP_COUNT",
        "CALENDAR_DAY_COUNT",
    ),
)
def test_boundary_guard_rejects_execution_and_semantic_expansion(
    action: str,
) -> None:
    with pytest.raises(ValueError, match="closure and readiness freeze only"):
        HoldingConstraintBoundaryGuard.reject(action)


def test_boundary_guard_rejects_2027() -> None:
    with pytest.raises(ValueError, match="closure and readiness freeze only"):
        HoldingConstraintBoundaryGuard.reject("METADATA", year=2027)


def test_readiness_is_deterministic_and_fail_closed() -> None:
    first = finalize_readiness(_readiness_values())
    second = finalize_readiness(_readiness_values())
    blocked = finalize_readiness(_readiness_values(one_false=True))
    assert first == second
    assert first.readiness_state == "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
    assert blocked.readiness_state == "NOT_READY"


def test_store_reloads_and_detects_tampering(tmp_path: Path) -> None:
    store = HypothesisClosureReadinessStore(tmp_path)
    closure = finalize_closure(_closure_values())
    readiness = finalize_readiness(_readiness_values())
    store.write_closure(closure)
    store.write_readiness(readiness)
    assert store.load_closure() == closure
    assert store.load_readiness() == readiness

    payload = readiness.model_dump(mode="json")
    payload["baseline_sma_period"] = 6
    store.readiness_path.write_text(json.dumps(payload))
    with pytest.raises(ResearchProtocolError, match="integrity validation"):
        store.load_readiness()


def test_closure_hash_tampering_is_rejected() -> None:
    closure = finalize_closure(_closure_values())
    payload = closure.model_dump(mode="json")
    payload["synthesis_hash"] = "0" * 64
    with pytest.raises(ValidationError):
        SignalPersistenceResearchClosure.model_validate(payload)
