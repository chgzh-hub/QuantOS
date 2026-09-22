"""Synthetic-only M1-42 protocol and falsifiable-decision tests."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any, cast
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.research.economic_carry_development_artifacts import (
    EconomicCarryDevelopmentProtocolStore,
)
from quantos.research.economic_carry_development_protocol import (
    CORPORATE_ACTION_BINDING_HASH,
    CORPORATE_ACTION_COMPONENT_HASHES,
    CORPORATE_ACTION_QUALIFICATION_HASH,
    DEVELOPMENT_SNAPSHOT_HASH,
    DIAGNOSTIC_METRICS,
    ECONOMIC_METRICS,
    HYPOTHESIS_5_HASH,
    M1_16_LEDGER_HASH,
    M1_41_READINESS_AMENDMENT_HASH,
    M1_41_SEMANTIC_SPECIFICATION_HASH,
    VALIDATION_SNAPSHOT_HASH,
    CandidateSelection,
    EconomicCarryCandidateClaimDecision,
    EconomicCarryCandidateLock,
    EconomicCarryDevelopmentProtocol,
    EconomicCarryEconomicMetrics,
    EconomicCarryEntitlementMetrics,
    EconomicCarryInstrumentClaimDecision,
    EconomicCarryMechanismDiagnostics,
    Instrument,
    economic_carry_parameter_hash,
    select_development_candidate,
)
from quantos.research.exceptions import ResearchProtocolError
from quantos.strategy.research import (
    ECONOMIC_CARRY_CODE,
    ECONOMIC_CARRY_VERSION,
    FORMAL_ECONOMIC_CARRY_CANDIDATES,
    economic_carry_specification,
    register_research_strategies,
)
from quantos.strategy.runtime import StrategyParameterBinder, StrategyRuntimeRegistry

VERSION_ID = UUID("00000000-0000-0000-0000-000000004200")
STRATEGY_ID = UUID("00000000-0000-0000-0000-000000004201")


def protocol() -> EconomicCarryDevelopmentProtocol:
    return EconomicCarryDevelopmentProtocol.create(
        strategy_version_id=VERSION_ID,
        strategy_spec_hash="a" * 64,
        strategy_code_hash="b" * 64,
        strategy_git_commit="c" * 40,
        code_provenance="synthetic",
    )


def diagnostics(*, off_transitions: int = 4) -> EconomicCarryMechanismDiagnostics:
    return EconomicCarryMechanismDiagnostics(
        raw_regime_transition_count=10,
        executed_state_transition_count=off_transitions * 2,
        executed_off_transition_count=off_transitions,
        exit_deferral_count=2,
        deferred_exit_bar_count=3,
        continuous_invested_bar_count=100,
        time_invested=Decimal("0.5"),
        average_holding_duration=Decimal("10"),
    )


def entitlement(*, events: int, income: str = "10") -> EconomicCarryEntitlementMetrics:
    return EconomicCarryEntitlementMetrics(
        dividend_entitlement_event_count=events,
        dividend_entitled_share_quantity=Decimal("20"),
        dividend_income=Decimal(income),
    )


def economic(*, total_return: str = "0.1") -> EconomicCarryEconomicMetrics:
    return EconomicCarryEconomicMetrics(
        total_return=Decimal(total_return),
        cagr=Decimal("0.02"),
        max_drawdown=Decimal("-0.1"),
        annualized_volatility=Decimal("0.15"),
        sharpe_ratio=Decimal("0.5"),
        turnover=Decimal("1"),
        execution_cost=Decimal("10"),
        ending_equity=Decimal("11000"),
    )


def instrument_decision(
    instrument: Instrument,
    candidate: int,
    *,
    baseline_events: int = 2,
    candidate_events: int = 3,
    candidate_off_transitions: int = 3,
    runtime_blind: bool = True,
    accounting_consistent: bool = True,
    candidate_income: str = "20",
    candidate_return: str = "0.2",
) -> EconomicCarryInstrumentClaimDecision:
    return EconomicCarryInstrumentClaimDecision.create(
        instrument=instrument,
        candidate=cast(Any, candidate),
        baseline_diagnostics=diagnostics(off_transitions=4),
        candidate_diagnostics=diagnostics(
            off_transitions=candidate_off_transitions
        ),
        baseline_entitlement=entitlement(events=baseline_events),
        candidate_entitlement=entitlement(
            events=candidate_events, income=candidate_income
        ),
        baseline_economic=economic(),
        candidate_economic=economic(total_return=candidate_return),
        corporate_action_runtime_blind=runtime_blind,
        accounting_identity_consistent=accounting_consistent,
    )


def candidate_decision(
    candidate: int, supported: int
) -> EconomicCarryCandidateClaimDecision:
    instruments = tuple(
        instrument_decision(
            cast(Instrument, symbol),
            candidate,
            candidate_events=3 if index < supported else 2,
        )
        for index, symbol in enumerate(("SPY", "QQQ", "IWM"))
    )
    return EconomicCarryCandidateClaimDecision.create(
        cast(Any, candidate), cast(Any, instruments)
    )


def test_authority_runtime_and_reservation_are_exact() -> None:
    item = protocol()
    assert item.hypothesis_name == "Economic Carry"
    assert item.hypothesis_hash == HYPOTHESIS_5_HASH
    assert item.ledger_hash == M1_16_LEDGER_HASH
    assert item.semantic_specification_hash == M1_41_SEMANTIC_SPECIFICATION_HASH
    assert item.readiness_amendment_hash == M1_41_READINESS_AMENDMENT_HASH
    assert item.current_readiness_state == "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
    assert item.runtime_id == ECONOMIC_CARRY_CODE
    assert item.runtime_version == ECONOMIC_CARRY_VERSION
    assert item.protocol_state == "ECONOMIC_CARRY_DEVELOPMENT_RESERVED"
    assert item.executable is False


def test_original_prediction_is_bound_without_return_rewrite() -> None:
    item = protocol()
    assert "increases entitlement continuity" in item.original_falsifiable_prediction
    assert "return increases" not in item.original_falsifiable_prediction
    assert "Sharpe" not in item.original_falsifiable_prediction


def test_candidate_set_roles_and_matrix_are_exact() -> None:
    item = protocol()
    assert tuple(
        candidate.exit_continuity_grace_bars for candidate in item.candidates
    ) == FORMAL_ECONOMIC_CARRY_CANDIDATES
    assert tuple(candidate.role for candidate in item.candidates) == (
        "FIXED_BASELINE",
        "MINIMAL_EXIT_CONTINUITY_GRACE",
        "MODEST_EXIT_CONTINUITY_GRACE",
    )
    assert len(item.development_run_matrix) == 9
    assert item.formal_strategy_run_count == 9


def test_candidate_design_is_small_bounded_and_not_data_selected() -> None:
    item = protocol()
    assert all(
        word in item.candidate_rationale
        for word in ("small", "bounded", "integer", "interpretable")
    )
    assert "Grace 3 or larger is excluded" in item.larger_grace_exclusion_reason
    assert item.no_grid_search
    assert item.dividend_alignment_analysis_prohibited


def test_parameter_hashes_match_runtime_binder_identity() -> None:
    specification = economic_carry_specification(strategy_id=STRATEGY_ID)
    registry = register_research_strategies(StrategyRuntimeRegistry())
    definition = registry.get(ECONOMIC_CARRY_CODE, ECONOMIC_CARRY_VERSION)
    binder = StrategyParameterBinder()
    for candidate in FORMAL_ECONOMIC_CARRY_CANDIDATES:
        bound = binder.bind(
            specification,
            definition,
            overrides={"exit_continuity_grace_bars": candidate},
        )
        assert bound.parameter_hash == economic_carry_parameter_hash(candidate)


@pytest.mark.parametrize("candidate", (-1, 3, 4, 5, 10, 0.5, "1", True))
def test_candidate_expansion_is_rejected(candidate: object) -> None:
    with pytest.raises((ValidationError, ValueError)):
        EconomicCarryCandidateLock.model_validate(
            {
                "exit_continuity_grace_bars": candidate,
                "role": "MINIMAL_EXIT_CONTINUITY_GRACE",
                "parameter_hash": "0" * 64,
            }
        )
    with pytest.raises(ValueError):
        economic_carry_parameter_hash(candidate)  # type: ignore[arg-type]


def test_protocol_is_deterministic_and_excludes_ephemeral_results() -> None:
    first, second = protocol(), protocol()
    assert first == second
    encoded = json.dumps(first.model_dump(mode="json"))
    for forbidden in ("created_at", "operator", "run_id", "future_result"):
        assert forbidden not in encoded


def test_artifact_round_trip_and_tamper_detection(tmp_path: Path) -> None:
    store = EconomicCarryDevelopmentProtocolStore(tmp_path)
    store.write(protocol())
    assert store.load() == protocol()
    store.path.write_text(
        store.path.read_text().replace(
            '"sma_period": 5', '"sma_period": 6'
        )
    )
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load()


def test_corporate_action_identity_and_order_are_frozen() -> None:
    item = protocol()
    assert item.corporate_action_runtime_blind
    assert item.corporate_action_qualification_hash == (
        CORPORATE_ACTION_QUALIFICATION_HASH
    )
    assert item.corporate_action_binding_hash == CORPORATE_ACTION_BINDING_HASH
    assert item.corporate_action_component_hashes == CORPORATE_ACTION_COMPONENT_HASHES
    assert item.corporate_action_source == "tiingo:eod:v1"
    assert item.corporate_action_accounting == "v1"
    assert item.accounting_sequence.index("frozen_position_history") < (
        item.accounting_sequence.index("corporate_action_accounting_v1")
    )


def test_entitlement_greater_is_supported() -> None:
    assert instrument_decision("SPY", 1, candidate_events=3).state == (
        "ECONOMIC_CARRY_CLAIM_SUPPORTED"
    )


@pytest.mark.parametrize("candidate_events", (2, 1))
def test_entitlement_equal_or_lower_fails(candidate_events: int) -> None:
    item = instrument_decision("SPY", 1, candidate_events=candidate_events)
    assert item.entitlement_increase_supported is False
    assert item.state == "ECONOMIC_CARRY_CLAIM_NOT_SUPPORTED"


def test_dividend_income_cannot_override_entitlement_failure() -> None:
    item = instrument_decision(
        "SPY", 1, candidate_events=2, candidate_income="999999"
    )
    assert item.state == "ECONOMIC_CARRY_CLAIM_NOT_SUPPORTED"


def test_return_cannot_override_entitlement_failure() -> None:
    item = instrument_decision(
        "SPY", 1, candidate_events=2, candidate_return="99"
    )
    assert item.state == "ECONOMIC_CARRY_CLAIM_NOT_SUPPORTED"


def test_corporate_action_leakage_blocks_claim() -> None:
    item = instrument_decision("SPY", 1, runtime_blind=False)
    assert item.state == "MECHANISM_IMPLEMENTATION_ANOMALY"


def test_accounting_identity_drift_blocks_claim() -> None:
    item = instrument_decision("SPY", 1, accounting_consistent=False)
    assert item.state == "MECHANISM_IMPLEMENTATION_ANOMALY"


def test_more_executed_off_transitions_is_anomaly() -> None:
    item = instrument_decision("SPY", 1, candidate_off_transitions=5)
    assert item.state == "MECHANISM_IMPLEMENTATION_ANOMALY"


@pytest.mark.parametrize("supported", (2, 3))
def test_two_or_three_of_three_support_passes(supported: int) -> None:
    assert candidate_decision(1, supported).state == (
        "MULTI_INSTRUMENT_CLAIM_CRITERION_PASS"
    )


@pytest.mark.parametrize("supported", (0, 1))
def test_zero_or_one_of_three_support_fails(supported: int) -> None:
    assert candidate_decision(1, supported).state == (
        "MULTI_INSTRUMENT_CLAIM_CRITERION_FAIL"
    )


@pytest.mark.parametrize(
    ("pass_1", "pass_2", "expected"),
    ((True, False, 1), (False, True, 2), (True, True, 1), (False, False, "NONE")),
)
def test_selection_matrix_is_frozen(
    pass_1: bool, pass_2: bool, expected: CandidateSelection
) -> None:
    result = select_development_candidate(
        candidate_decision(1, 3 if pass_1 else 0),
        candidate_decision(2, 3 if pass_2 else 0),
    )
    assert result == expected


def test_larger_entitlement_increase_cannot_override_smaller_change_rule() -> None:
    pass_1 = candidate_decision(1, 3)
    rows_2 = tuple(
        instrument_decision(
            cast(Instrument, symbol), 2, baseline_events=2, candidate_events=100
        )
        for symbol in ("SPY", "QQQ", "IWM")
    )
    pass_2 = EconomicCarryCandidateClaimDecision.create(2, cast(Any, rows_2))
    assert select_development_candidate(pass_1, pass_2) == 1


def test_candidate_anomaly_blocks_normal_selection() -> None:
    rows = tuple(
        instrument_decision(cast(Instrument, symbol), 1, runtime_blind=False)
        for symbol in ("SPY", "QQQ", "IWM")
    )
    anomaly = EconomicCarryCandidateClaimDecision.create(1, cast(Any, rows))
    assert select_development_candidate(anomaly, candidate_decision(2, 3)) == (
        "MECHANISM_IMPLEMENTATION_ANOMALY"
    )


def test_metrics_are_frozen_and_economic_metrics_are_descriptive_only() -> None:
    item = protocol()
    assert item.diagnostic_metrics == DIAGNOSTIC_METRICS
    assert item.economic_metrics == ECONOMIC_METRICS
    assert item.economic_metrics_role == "DESCRIPTIVE_ONLY"
    assert item.dividend_income_override_allowed is False
    assert item.economic_override_allowed is False


def test_dataset_matrix_and_benchmark_policy_are_exact() -> None:
    item = protocol()
    assert item.development_snapshot_hash == DEVELOPMENT_SNAPSHOT_HASH
    assert item.development_range.start.isoformat() == "2010-01-01"
    assert item.technical_context_range.start.isoformat() == "2009-12-01"
    assert item.formal_benchmark_run_count == 0
    assert item.benchmark_runs == 0
    assert item.benchmark_policy == (
        "NO_NEW_FORMAL_BENCHMARK_RUNS_CANDIDATE_VS_GRACE_ZERO_ONLY"
    )


def test_validation_is_bound_but_performance_access_is_blocked() -> None:
    item = protocol()
    assert item.validation_snapshot_hash == VALIDATION_SNAPSHOT_HASH
    assert item.validation_status == "NOT_EXECUTED_FOR_ECONOMIC_CARRY"
    assert item.validation_performance_access_blocked


def test_execution_cost_accounting_and_position_boundaries_are_fixed() -> None:
    item = protocol()
    assert item.execution == "NEXT_BAR_CLOSE"
    assert item.position_sizing == "TARGET_PERCENT v1"
    assert item.adjustment == "NONE"
    assert item.long_only and item.cash_only
    assert not item.leverage_allowed and not item.short_allowed
    assert "commission=0.001 proportional" in item.fixed_variables
    assert "slippage=5 bps adverse" in item.fixed_variables


def test_zero_execution_validation_and_2027_guards() -> None:
    item = protocol()
    assert item.real_development_runs == 0
    assert item.backtest_delta == item.metrics_delta == item.snapshot_delta == 0
    assert item.provider_calls == item.approval_delta == item.production_delta == 0
    assert item.strategy_version_delta == 1
    assert item.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert item.year_2027_metadata_count == 0
