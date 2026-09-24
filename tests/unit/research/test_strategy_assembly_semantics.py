"""Synthetic M2-01 architecture and interaction-semantics tests."""

from __future__ import annotations

from dataclasses import fields
from decimal import Decimal
from pathlib import Path

import pytest

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.m1_engineering_closure_models import M1ToM2Handoff
from quantos.research.m1_program_closure_models import (
    M1ResearchProgramClosure,
    M1ResearchProgramSynthesis,
)
from quantos.research.strategy_assembly_architecture_artifacts import (
    StrategyAssemblyArchitectureStore,
)
from quantos.research.strategy_assembly_architecture_models import (
    StrategyAssemblyArchitectureDecision,
    StrategyAssemblySemanticSpecification,
    architecture_alternatives,
    require_eligible_mechanisms,
    select_architecture,
)
from quantos.strategy.assembly_semantics import (
    AssemblyFeatureFlags,
    AssemblyState,
    baseline_raw_regime,
    evaluate_visible_bar,
    hysteresis_regime,
)

SMA = Decimal("100")


def handoff() -> M1ToM2Handoff:
    synthesis = M1ResearchProgramSynthesis.create()
    closure = M1ResearchProgramClosure.create(synthesis)
    return M1ToM2Handoff.create(synthesis, closure)


def artifacts() -> tuple[
    StrategyAssemblyArchitectureDecision,
    StrategyAssemblySemanticSpecification,
]:
    decision = StrategyAssemblyArchitectureDecision.create()
    return decision, StrategyAssemblySemanticSpecification.create(handoff(), decision)


def test_registry_allows_only_h1_h2_h4() -> None:
    require_eligible_mechanisms(("H1", "H2", "H4"))
    for rejected in ("H3", "H5"):
        with pytest.raises(ResearchProtocolError):
            require_eligible_mechanisms((rejected,))


def test_all_architecture_alternatives_are_represented() -> None:
    alternatives = architecture_alternatives()
    assert tuple(item.code for item in alternatives) == ("A", "B", "C")
    assert tuple(item.name for item in alternatives) == (
        "H4_THEN_H1_THEN_H2",
        "H1_THEN_H4_THEN_H2",
        "PARALLEL_H1_H4_VOTING",
    )


def test_architecture_selection_is_static_and_deterministic() -> None:
    alternatives = architecture_alternatives()
    assert select_architecture(alternatives) == "H4_THEN_H1_THEN_H2"
    assert select_architecture(alternatives) == select_architecture(alternatives)
    assert tuple(item.qualifies for item in alternatives) == (True, False, False)


def test_decision_has_no_performance_selection_input() -> None:
    decision, _ = artifacts()
    assert decision.performance_selection_inputs == ()
    serialized = decision.model_dump_json().lower()
    assert '"return"' not in serialized
    assert '"sharpe"' not in serialized
    assert '"benchmark"' not in serialized


def test_warmup_does_not_advance_state_or_emit_target() -> None:
    state = AssemblyState()
    step = evaluate_visible_bar(state, close=SMA, visible_sma5=None)
    assert step.state == state
    assert step.target_percent is None
    assert step.transition == "WARMUP"


def test_first_valid_bar_initializes_without_fake_transition() -> None:
    step = evaluate_visible_bar(AssemblyState(), close=Decimal("101"), visible_sma5=SMA)
    assert step.transition == "INITIALIZED"
    assert step.state.raw_regime == "ON"
    assert step.state.hysteresis_regime == "ON"
    assert step.state.final_strategy_state == "ON"
    assert step.state.holding_age == 1
    assert step.target_percent == Decimal("1")


def test_raw_and_hysteresis_equality_semantics() -> None:
    assert baseline_raw_regime(SMA, SMA) == "OFF"
    upper = Decimal("100.25")
    lower = Decimal("99.75")
    assert hysteresis_regime("OFF", upper, SMA) == "OFF"
    assert hysteresis_regime("ON", lower, SMA) == "OFF"


def test_h4_request_then_h1_confirmation_then_entry() -> None:
    initial = evaluate_visible_bar(AssemblyState(), close=SMA, visible_sma5=SMA).state
    pending = evaluate_visible_bar(initial, close=Decimal("100.30"), visible_sma5=SMA)
    assert pending.state.hysteresis_regime == "ON"
    assert pending.state.persistence_pending_state == "ON"
    assert pending.state.persistence_count == 1
    assert pending.state.final_strategy_state == "OFF"
    entered = evaluate_visible_bar(
        pending.state, close=Decimal("100.30"), visible_sma5=SMA
    )
    assert entered.transition == "OFF_TO_ON"
    assert entered.state.final_strategy_state == "ON"
    assert entered.state.holding_age == 1


def test_h1_candidate_change_resets_pending_confirmation() -> None:
    initial = evaluate_visible_bar(AssemblyState(), close=SMA, visible_sma5=SMA).state
    pending = evaluate_visible_bar(
        initial, close=Decimal("100.30"), visible_sma5=SMA
    ).state
    reset = evaluate_visible_bar(
        pending, close=Decimal("99.70"), visible_sma5=SMA
    ).state
    assert reset.hysteresis_regime == "OFF"
    assert reset.persistence_pending_state is None
    assert reset.persistence_count == 0
    assert reset.final_strategy_state == "OFF"


def test_h2_never_delays_entry() -> None:
    flags = AssemblyFeatureFlags(
        h1_signal_persistence=False,
        h2_holding_constraint=True,
        h4_turnover_hysteresis=False,
    )
    initial = evaluate_visible_bar(
        AssemblyState(), close=SMA, visible_sma5=SMA, flags=flags
    ).state
    entered = evaluate_visible_bar(
        initial, close=Decimal("101"), visible_sma5=SMA, flags=flags
    )
    assert entered.transition == "OFF_TO_ON"
    assert entered.state.holding_age == 1


def test_holding_age_off_by_one_and_exit_latch() -> None:
    flags = AssemblyFeatureFlags(h1_signal_persistence=False)
    entered = evaluate_visible_bar(
        AssemblyState(), close=Decimal("101"), visible_sma5=SMA, flags=flags
    ).state
    blocked = evaluate_visible_bar(
        entered, close=Decimal("99"), visible_sma5=SMA, flags=flags
    )
    assert blocked.transition == "EXIT_LATCHED"
    assert blocked.state.latched_exit_request
    assert blocked.state.holding_age == 2
    exited = evaluate_visible_bar(
        blocked.state, close=Decimal("99"), visible_sma5=SMA, flags=flags
    )
    assert exited.transition == "ON_TO_OFF"
    assert exited.state.holding_age == 0


def test_latched_exit_is_cancelled_by_reconfirmed_on() -> None:
    state = AssemblyState(
        initialized=True,
        raw_regime="OFF",
        hysteresis_regime="OFF",
        final_strategy_state="ON",
        holding_age=1,
        latched_exit_request=True,
    )
    first_on = evaluate_visible_bar(state, close=Decimal("100.30"), visible_sma5=SMA)
    assert first_on.state.persistence_pending_state == "ON"
    assert first_on.state.persistence_count == 1
    assert first_on.state.latched_exit_request
    confirmed_on = evaluate_visible_bar(
        first_on.state, close=Decimal("100.30"), visible_sma5=SMA
    )
    assert confirmed_on.transition == "EXIT_LATCH_CANCELLED"
    assert confirmed_on.state.final_strategy_state == "ON"
    assert confirmed_on.state.latched_exit_request is False


def test_latched_exit_executes_when_upstream_remains_off() -> None:
    state = AssemblyState(
        initialized=True,
        raw_regime="OFF",
        hysteresis_regime="OFF",
        final_strategy_state="ON",
        holding_age=2,
        latched_exit_request=True,
    )
    exited = evaluate_visible_bar(state, close=Decimal("99"), visible_sma5=SMA)
    assert exited.transition == "ON_TO_OFF"
    assert exited.state.latched_exit_request is False


def test_exit_and_reentry_reset_transient_state() -> None:
    flags = AssemblyFeatureFlags(
        h1_signal_persistence=False,
        h2_holding_constraint=False,
        h4_turnover_hysteresis=False,
    )
    on = evaluate_visible_bar(
        AssemblyState(), close=Decimal("101"), visible_sma5=SMA, flags=flags
    ).state
    off = evaluate_visible_bar(on, close=SMA, visible_sma5=SMA, flags=flags).state
    assert off.final_strategy_state == "OFF"
    assert off.holding_age == 0
    assert off.persistence_pending_state is None
    assert off.persistence_count == 0
    reentered = evaluate_visible_bar(
        off, close=Decimal("101"), visible_sma5=SMA, flags=flags
    ).state
    assert reentered.final_strategy_state == "ON"
    assert reentered.holding_age == 1


def test_rapid_on_off_on_has_one_owner_and_no_stale_exit() -> None:
    flags = AssemblyFeatureFlags(False, False, False)
    on = evaluate_visible_bar(
        AssemblyState(), close=Decimal("101"), visible_sma5=SMA, flags=flags
    )
    off = evaluate_visible_bar(
        on.state, close=SMA, visible_sma5=SMA, flags=flags
    )
    on_again = evaluate_visible_bar(
        off.state, close=Decimal("101"), visible_sma5=SMA, flags=flags
    )
    assert tuple(item.transition for item in (on, off, on_again)) == (
        "INITIALIZED",
        "ON_TO_OFF",
        "OFF_TO_ON",
    )
    assert on_again.state.final_strategy_state == "ON"
    assert on_again.state.latched_exit_request is False


def test_long_on_then_confirmed_exit_clears_all_transient_state() -> None:
    initial = evaluate_visible_bar(
        AssemblyState(), close=Decimal("101"), visible_sma5=SMA
    )
    state = initial.state
    for _ in range(4):
        state = evaluate_visible_bar(
            state, close=Decimal("101"), visible_sma5=SMA
        ).state
    assert state.final_strategy_state == "ON"
    assert state.holding_age == 5

    pending = evaluate_visible_bar(
        state, close=Decimal("99"), visible_sma5=SMA
    )
    assert pending.state.persistence_pending_state == "OFF"
    assert pending.state.persistence_count == 1
    exited = evaluate_visible_bar(
        pending.state, close=Decimal("99"), visible_sma5=SMA
    )
    assert exited.transition == "ON_TO_OFF"
    assert exited.state.final_strategy_state == "OFF"
    assert exited.state.holding_age == 0
    assert exited.state.persistence_pending_state is None
    assert exited.state.persistence_count == 0
    assert exited.state.latched_exit_request is False


def test_h1_consumes_h4_request_not_raw_on_state() -> None:
    initial = evaluate_visible_bar(
        AssemblyState(), close=SMA, visible_sma5=SMA
    ).state
    below_upper = evaluate_visible_bar(
        initial, close=Decimal("100.10"), visible_sma5=SMA
    )
    assert below_upper.state.raw_regime == "ON"
    assert below_upper.state.hysteresis_regime == "OFF"
    assert below_upper.state.persistence_pending_state is None
    assert below_upper.state.final_strategy_state == "OFF"


def test_baseline_compatibility_when_all_mechanisms_disabled() -> None:
    flags = AssemblyFeatureFlags(False, False, False)
    off = evaluate_visible_bar(
        AssemblyState(), close=SMA, visible_sma5=SMA, flags=flags
    )
    on = evaluate_visible_bar(
        off.state, close=Decimal("100.01"), visible_sma5=SMA, flags=flags
    )
    off_again = evaluate_visible_bar(on.state, close=SMA, visible_sma5=SMA, flags=flags)
    assert tuple(item.state.final_strategy_state for item in (off, on, off_again)) == (
        "OFF",
        "ON",
        "OFF",
    )


def test_target_is_strictly_derived_from_final_state() -> None:
    flags = AssemblyFeatureFlags(False, False, False)
    for close, expected_state, expected_target in (
        (Decimal("101"), "ON", Decimal("1")),
        (Decimal("100"), "OFF", Decimal("0")),
    ):
        step = evaluate_visible_bar(
            AssemblyState(), close=close, visible_sma5=SMA, flags=flags
        )
        assert step.state.final_strategy_state == expected_state
        assert step.target_percent == expected_target


def test_state_has_no_portfolio_or_future_information() -> None:
    names = {item.name for item in fields(AssemblyState)}
    assert "position_quantity" not in names
    assert "pnl" not in names
    assert "future_price" not in names
    assert "benchmark_performance" not in names
    assert "corporate_actions" not in names
    assert "optimization_score" not in names


def test_specification_freezes_risks_invariants_and_no_grid_search() -> None:
    _, specification = artifacts()
    assert len(specification.interaction_risks) == 12
    assert len(specification.invariants) == 8
    assert specification.no_grid_search_rule
    assert specification.parameter_tuning_allowed is False
    assert specification.automatic_order_permutation_allowed is False
    assert len(specification.maximum_conceptual_assembly_space) == 8
    assert specification.final_experiment_set_frozen is False


def test_zero_execution_and_2027_protection() -> None:
    _, specification = artifacts()
    counters = (
        specification.performance_access,
        specification.strategy_runs,
        specification.backtests,
        specification.replay_runs,
        specification.metrics_runs,
        specification.provider_calls,
        specification.snapshot_delta,
        specification.approval_delta,
        specification.production_side_effects,
    )
    assert counters == (0,) * 9
    assert specification.future_2027_state == "NOT_FETCHED / NOT_OBSERVED"


def test_artifacts_are_deterministic() -> None:
    assert artifacts() == artifacts()


def test_store_reload_and_identity_chain(tmp_path: Path) -> None:
    decision, specification = artifacts()
    store = StrategyAssemblyArchitectureStore(tmp_path)
    store.write_decision(decision)
    store.write_specification(specification)
    assert store.is_complete()
    assert store.load_decision() == decision
    assert store.load_specification() == specification


def test_store_rejects_tamper_and_identity_conflict(tmp_path: Path) -> None:
    decision, _ = artifacts()
    store = StrategyAssemblyArchitectureStore(tmp_path)
    store.write_decision(decision)
    store.decision_path.write_text(
        store.decision_path.read_text().replace(
            "H4_THEN_H1_THEN_H2", "TAMPERED_ARCHITECTURE", 1
        )
    )
    with pytest.raises(ResearchProtocolError):
        store.load_decision()
    with pytest.raises(ResearchProtocolError):
        store.write_decision(decision)
