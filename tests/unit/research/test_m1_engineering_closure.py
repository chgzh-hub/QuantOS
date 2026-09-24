"""Synthetic governance tests for M1-48 engineering closure and M2 handoff."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.m1_engineering_closure_artifacts import (
    M1EngineeringClosureStore,
)
from quantos.research.m1_engineering_closure_models import (
    M2_OBJECTIVE,
    M1EngineeringClosure,
    M1ToM2Handoff,
    TypeDebtRepairRecord,
)
from quantos.research.m1_program_closure_models import (
    M1ResearchProgramClosure,
    M1ResearchProgramSynthesis,
)


def repairs() -> tuple[
    TypeDebtRepairRecord,
    TypeDebtRepairRecord,
    TypeDebtRepairRecord,
    TypeDebtRepairRecord,
    TypeDebtRepairRecord,
]:
    counts = (1, 3, 9, 9, 2)
    values = tuple(
        TypeDebtRepairRecord(
            path=f"scripts/history_{index}.py",
            original_file_hash=f"{index + 1:064x}",
            repaired_file_hash=f"{index + 11:064x}",
            issue_count=count,
            repair_summary="Static typing only.",
            repair_classification="NON_BEHAVIORAL_ENGINEERING_REPAIR",
            behavioral_logic_changed=False,
        )
        for index, count in enumerate(counts)
    )
    return cast(
        tuple[
            TypeDebtRepairRecord,
            TypeDebtRepairRecord,
            TypeDebtRepairRecord,
            TypeDebtRepairRecord,
            TypeDebtRepairRecord,
        ],
        values,
    )


def artifacts() -> tuple[M1ToM2Handoff, M1EngineeringClosure]:
    synthesis = M1ResearchProgramSynthesis.create()
    program_closure = M1ResearchProgramClosure.create(synthesis)
    handoff = M1ToM2Handoff.create(synthesis, program_closure)
    return handoff, M1EngineeringClosure.create(handoff, repairs())


def test_type_debt_is_fully_nonbehavioral() -> None:
    _, closure = artifacts()
    assert sum(item.issue_count for item in closure.type_debt_resolution) == 24
    assert len(closure.type_debt_resolution) == 5
    assert all(
        not item.behavioral_logic_changed
        for item in closure.type_debt_resolution
    )
    assert all(
        item.repair_classification == "NON_BEHAVIORAL_ENGINEERING_REPAIR"
        for item in closure.type_debt_resolution
    )


def test_m1_is_complete_with_all_hypotheses_closed() -> None:
    handoff, closure = artifacts()
    assert closure.research_state == "M1_RESEARCH_PROGRAM_COMPLETE"
    assert closure.engineering_state == "M1_ENGINEERING_COMPLETE"
    assert closure.overall_state == "M1_COMPLETE"
    assert closure.active_m1_hypotheses == 0
    assert closure.all_h1_h5_closed
    assert len(handoff.h1_h5_final_registry) == 5


def test_exact_m2_registry() -> None:
    handoff, _ = artifacts()
    registry = handoff.assembly_input_registry
    assert registry.default_active_candidates == (
        "H1 Signal Persistence / confirmation_bars=2",
        "H2 Holding Constraint / minimum_holding_bars=2",
        "H4 Turnover Control / turnover_hysteresis_band_bps=25",
    )
    assert registry.excluded == ("H3 Exposure Control",)
    assert registry.research_only_reference == ("H5 Economic Carry",)


def test_no_automatic_combination_or_grid_search() -> None:
    handoff, _ = artifacts()
    assert handoff.assembly_input_registry.automatic_full_combination_allowed is False
    assert (
        handoff.assembly_input_registry.broad_combination_grid_search_allowed is False
    )
    assert handoff.assembly_input_registry.assembly_design_required
    assert "!=" in handoff.anti_combination_rule


def test_execution_and_accounting_assumptions_are_frozen() -> None:
    handoff, _ = artifacts()
    assumptions = handoff.execution_assumptions
    assert assumptions.execution == "NEXT_BAR_CLOSE"
    assert assumptions.sizing == "TARGET_PERCENT v1"
    assert assumptions.commission == "0.001 proportional"
    assert assumptions.slippage == "5 bps adverse"
    assert assumptions.adjustment == "NONE"
    assert assumptions.changes_require_new_protocol


def test_dataset_governance_and_h5_exposure_are_preserved() -> None:
    handoff, _ = artifacts()
    states = {item.period: item.current_state for item in handoff.dataset_governance}
    assert states["2010-2017"] == "MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET"
    assert states["2018-2021"] == "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"
    assert states["2025"] == "EVALUATED / STRICT_HOLDOUT_CONSUMED"
    assert states["2026"] == "CONTAMINATED / PARTIALLY_EVALUATED"
    assert handoff.invalidated_h5_attempts[0].research_conclusion == "NONE"


def test_2027_is_protected_and_not_automatic() -> None:
    handoff, closure = artifacts()
    assert handoff.future_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert handoff.future_2027_classification == (
        "SCARCE_FUTURE_STRATEGY_LEVEL_HOLDOUT_CANDIDATE"
    )
    assert handoff.future_2027_automatic_next_test_set is False
    assert closure.future_2027_access == 0


def test_target_and_objective_are_governed() -> None:
    handoff, _ = artifacts()
    assert handoff.aspirational_target == (
        "15_PERCENT_ANNUALIZED_RETURN = ASPIRATIONAL_ONLY"
    )
    assert handoff.m2_research_objective == M2_OBJECTIVE


def test_zero_research_execution_and_no_approval_paper_live() -> None:
    _, closure = artifacts()
    counters = (
        closure.strategy_runs,
        closure.benchmark_runs,
        closure.backtest_delta,
        closure.metrics_delta,
        closure.replay_runs,
        closure.accounting_research_runs,
        closure.provider_calls,
        closure.snapshot_delta,
        closure.strategy_version_delta,
        closure.approval_delta,
        closure.paper_live_delta,
    )
    assert counters == (0,) * 11


def test_artifacts_are_deterministic() -> None:
    assert artifacts() == artifacts()


def test_store_reload_and_identity_chain(tmp_path: Path) -> None:
    handoff, closure = artifacts()
    store = M1EngineeringClosureStore(tmp_path)
    store.write_handoff(handoff)
    store.write_closure(closure)
    assert store.is_complete()
    assert store.load_handoff() == handoff
    assert store.load_closure() == closure


def test_store_rejects_tamper_and_identity_conflict(tmp_path: Path) -> None:
    handoff, _ = artifacts()
    store = M1EngineeringClosureStore(tmp_path)
    store.write_handoff(handoff)
    store.handoff_path.write_text(
        store.handoff_path.read_text().replace(
            "assembly design", "tampered assembly design"
        )
    )
    with pytest.raises(ResearchProtocolError):
        store.load_handoff()
    with pytest.raises(ResearchProtocolError):
        store.write_handoff(handoff)
