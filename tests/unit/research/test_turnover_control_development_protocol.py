"""Synthetic-only M1-35 protocol and falsifiable-decision tests."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any, cast
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.turnover_control_development_artifacts import (
    TurnoverControlDevelopmentProtocolStore,
)
from quantos.research.turnover_control_development_protocol import (
    ECONOMIC_METRICS,
    HYPOTHESIS_4_HASH,
    M1_16_LEDGER_HASH,
    M1_33_READINESS_HASH,
    M1_34_READINESS_AMENDMENT_HASH,
    M1_34_SEMANTIC_SPECIFICATION_HASH,
    PRIMARY_MECHANISM_METRICS,
    CandidateClaimDecision,
    CandidateSelection,
    Instrument,
    InstrumentClaimDecision,
    TurnoverCandidateLock,
    TurnoverControlDevelopmentProtocol,
    TurnoverEconomicMetrics,
    TurnoverMechanismMetrics,
    select_development_candidate,
    turnover_control_parameter_hash,
)
from quantos.strategy.research import (
    FORMAL_TURNOVER_CONTROL_CANDIDATES,
    TURNOVER_CONTROL_CODE,
    TURNOVER_CONTROL_VERSION,
    register_research_strategies,
    turnover_control_specification,
)
from quantos.strategy.runtime import StrategyParameterBinder, StrategyRuntimeRegistry

VERSION_ID = UUID("00000000-0000-0000-0000-000000003500")
STRATEGY_ID = UUID("00000000-0000-0000-0000-000000003501")


def protocol() -> TurnoverControlDevelopmentProtocol:
    return TurnoverControlDevelopmentProtocol.create(
        strategy_version_id=VERSION_ID,
        strategy_spec_hash="a" * 64,
        strategy_code_hash="b" * 64,
        strategy_git_commit="c" * 40,
        code_provenance="synthetic",
    )


def mechanism(
    *,
    turnover: str = "0.9",
    execution_cost: str = "9",
    transitions: int = 4,
    off_to_on: int = 2,
    on_to_off: int = 2,
) -> TurnoverMechanismMetrics:
    return TurnoverMechanismMetrics(
        raw_regime_transition_count=transitions,
        off_to_on_transition_count=off_to_on,
        on_to_off_transition_count=on_to_off,
        round_trip_count=2,
        average_holding_duration=Decimal("10"),
        time_invested=Decimal("0.5"),
        average_capital_deployed=Decimal("0.5"),
        turnover=Decimal(turnover),
        execution_cost=Decimal(execution_cost),
    )


def economic(
    *,
    total_return: str = "0.10",
    cagr: str = "0.02",
    sharpe: str = "0.5",
) -> TurnoverEconomicMetrics:
    return TurnoverEconomicMetrics(
        total_return=Decimal(total_return),
        cagr=Decimal(cagr),
        max_drawdown=Decimal("-0.15"),
        annualized_volatility=Decimal("0.15"),
        sharpe_ratio=Decimal(sharpe),
        dividend_income=Decimal("10"),
        ending_equity=Decimal("11000"),
    )


def instrument_decision(
    instrument: Instrument,
    candidate: int,
    *,
    turnover: str = "0.9",
    execution_cost: str = "9",
    transitions: int = 4,
    off_to_on: int = 2,
    on_to_off: int = 2,
    total_return: str = "0.10",
    cagr: str = "0.02",
    sharpe: str = "0.5",
) -> InstrumentClaimDecision:
    return InstrumentClaimDecision.create(
        instrument=instrument,
        candidate=cast(Any, candidate),
        baseline_mechanism=mechanism(turnover="1", execution_cost="10"),
        candidate_mechanism=mechanism(
            turnover=turnover,
            execution_cost=execution_cost,
            transitions=transitions,
            off_to_on=off_to_on,
            on_to_off=on_to_off,
        ),
        baseline_economic=economic(),
        candidate_economic=economic(
            total_return=total_return,
            cagr=cagr,
            sharpe=sharpe,
        ),
    )


def candidate_decision(candidate: int, supported: int) -> CandidateClaimDecision:
    instruments = tuple(
        instrument_decision(
            cast(Instrument, symbol),
            candidate,
            turnover="0.9" if index < supported else "1",
        )
        for index, symbol in enumerate(("SPY", "QQQ", "IWM"))
    )
    return CandidateClaimDecision.create(
        cast(Any, candidate),
        cast(Any, instruments),
    )


def test_authority_runtime_and_reservation_are_exact() -> None:
    item = protocol()
    assert item.hypothesis_hash == HYPOTHESIS_4_HASH
    assert item.ledger_hash == M1_16_LEDGER_HASH
    assert item.historical_m1_33_readiness_hash == M1_33_READINESS_HASH
    assert item.historical_m1_33_readiness_state == "NOT_READY"
    assert item.semantic_specification_hash == M1_34_SEMANTIC_SPECIFICATION_HASH
    assert item.readiness_amendment_hash == M1_34_READINESS_AMENDMENT_HASH
    assert item.current_readiness_state == "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
    assert item.runtime_id == TURNOVER_CONTROL_CODE
    assert item.runtime_version == TURNOVER_CONTROL_VERSION
    assert item.development_reservation == "TURNOVER_CONTROL_DEVELOPMENT_RESERVED"
    assert item.executable is False


def test_candidate_set_roles_and_matrices_are_exact() -> None:
    item = protocol()
    assert (
        tuple(candidate.turnover_hysteresis_band_bps for candidate in item.candidates)
        == FORMAL_TURNOVER_CONTROL_CANDIDATES
    )
    assert tuple(candidate.role for candidate in item.candidates) == (
        "FIXED_BASELINE",
        "MODEST_HYSTERESIS_BAND",
        "MODERATE_HYSTERESIS_BAND",
    )
    assert "small" in item.candidate_rationale
    assert "100 bps is excluded" in item.candidate_100_exclusion_reason
    assert len(item.development_run_matrix) == 9
    assert len(item.benchmark_run_matrix) == 3


def test_parameter_hashes_match_runtime_binder_identity() -> None:
    specification = turnover_control_specification(strategy_id=STRATEGY_ID)
    registry = register_research_strategies(StrategyRuntimeRegistry())
    definition = registry.get(TURNOVER_CONTROL_CODE, TURNOVER_CONTROL_VERSION)
    binder = StrategyParameterBinder()
    for candidate in FORMAL_TURNOVER_CONTROL_CANDIDATES:
        bound = binder.bind(
            specification,
            definition,
            overrides={"turnover_hysteresis_band_bps": candidate},
        )
        assert bound.parameter_hash == turnover_control_parameter_hash(candidate)


@pytest.mark.parametrize("candidate", (-1, 0.5, 10, 75, 100, 999, "25", True))
def test_formal_candidate_boundary_rejects_everything_else(candidate: object) -> None:
    with pytest.raises((ValidationError, ValueError)):
        TurnoverCandidateLock.model_validate(
            {
                "turnover_hysteresis_band_bps": candidate,
                "role": "MODEST_HYSTERESIS_BAND",
                "parameter_hash": "0" * 64,
            }
        )
    with pytest.raises(ValueError):
        turnover_control_parameter_hash(candidate)  # type: ignore[arg-type]


def test_protocol_is_deterministic_and_excludes_ephemeral_results() -> None:
    first, second = protocol(), protocol()
    assert first == second
    encoded = json.dumps(first.model_dump(mode="json"))
    for forbidden in ("created_at", "operator", "run_id", "future_result"):
        assert forbidden not in encoded


def test_artifact_round_trip_and_tamper_detection(tmp_path: Path) -> None:
    store = TurnoverControlDevelopmentProtocolStore(tmp_path)
    store.write(protocol())
    assert store.load() == protocol()
    store.path.write_text(store.path.read_text().replace("SPY", "DIA"))
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load()


def test_protocol_freezes_metrics_datasets_and_no_leakage() -> None:
    item = protocol()
    assert item.primary_mechanism_metrics == PRIMARY_MECHANISM_METRICS
    assert item.economic_metrics == ECONOMIC_METRICS
    assert item.economic_metrics_role == "DESCRIPTIVE_ONLY"
    assert item.validation_status == "NOT_EXECUTED_FOR_TURNOVER_CONTROL"
    assert item.real_development_runs == item.backtest_delta == item.metrics_delta == 0
    assert item.provider_calls == item.snapshot_delta == 0
    assert item.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert item.year_2027_metadata_count == 0
    assert item.previous_regime_state_only is True
    assert item.cost_dependence == item.portfolio_state_dependence == "NONE"


def test_instrument_requires_strict_turnover_and_cost_reduction() -> None:
    supported = instrument_decision("SPY", 25)
    assert supported.state == "TURNOVER_CONTROL_CLAIM_SUPPORTED"
    for kwargs, failed_field in (
        ({"turnover": "1"}, "turnover_reduction_supported"),
        ({"turnover": "1.1"}, "turnover_reduction_supported"),
        ({"execution_cost": "10"}, "execution_cost_reduction_supported"),
        ({"execution_cost": "11"}, "execution_cost_reduction_supported"),
    ):
        item = instrument_decision("SPY", 25, **cast(Any, kwargs))
        assert getattr(item, failed_field) is False
        assert item.state == "TURNOVER_CONTROL_CLAIM_NOT_SUPPORTED"


def test_transition_anomalies_fail_closed() -> None:
    increased = instrument_decision("SPY", 25, transitions=5, off_to_on=3, on_to_off=2)
    direction = instrument_decision("SPY", 25, transitions=4, off_to_on=4, on_to_off=0)
    assert increased.state == "MECHANISM_IMPLEMENTATION_ANOMALY"
    assert direction.state == "MECHANISM_IMPLEMENTATION_ANOMALY"


@pytest.mark.parametrize("supported", (2, 3))
def test_two_or_three_of_three_support_passes(supported: int) -> None:
    assert candidate_decision(25, supported).state == (
        "MULTI_INSTRUMENT_CLAIM_CRITERION_PASS"
    )


@pytest.mark.parametrize("supported", (0, 1))
def test_zero_or_one_of_three_support_fails(supported: int) -> None:
    assert candidate_decision(25, supported).state == (
        "MULTI_INSTRUMENT_CLAIM_CRITERION_FAIL"
    )


@pytest.mark.parametrize(
    ("pass_25", "pass_50", "expected"),
    ((True, False, 25), (False, True, 50), (True, True, 25), (False, False, "NONE")),
)
def test_selection_matrix_is_frozen(
    pass_25: bool,
    pass_50: bool,
    expected: CandidateSelection,
) -> None:
    result = select_development_candidate(
        candidate_decision(25, 3 if pass_25 else 0),
        candidate_decision(50, 3 if pass_50 else 0),
    )
    assert result == expected


def test_better_turnover_cost_return_cagr_and_sharpe_cannot_override_25() -> None:
    pass_25 = candidate_decision(25, 3)
    rows_50 = tuple(
        instrument_decision(
            cast(Instrument, symbol),
            50,
            turnover="0.1",
            execution_cost="1",
            total_return="0.9",
            cagr="0.5",
            sharpe="9",
        )
        for symbol in ("SPY", "QQQ", "IWM")
    )
    pass_50 = CandidateClaimDecision.create(50, cast(Any, rows_50))
    assert select_development_candidate(pass_25, pass_50) == 25


def test_candidate_anomaly_blocks_normal_selection() -> None:
    rows = tuple(
        instrument_decision(
            cast(Instrument, symbol),
            25,
            transitions=5,
            off_to_on=3,
            on_to_off=2,
        )
        for symbol in ("SPY", "QQQ", "IWM")
    )
    anomaly = CandidateClaimDecision.create(25, cast(Any, rows))
    assert (
        select_development_candidate(anomaly, candidate_decision(50, 3))
        == "MECHANISM_IMPLEMENTATION_ANOMALY"
    )
