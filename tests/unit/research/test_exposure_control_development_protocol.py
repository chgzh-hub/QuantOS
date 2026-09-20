"""Synthetic-only M1-31 protocol and tradeoff-decision tests."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.exposure_control_development_artifacts import (
    ExposureControlDevelopmentProtocolStore,
)
from quantos.research.exposure_control_development_protocol import (
    ECONOMIC_RISK_METRICS,
    EXPOSURE_CONTROL_DEVELOPMENT_PROTOCOL_VERSION,
    M1_29_READINESS_HASH,
    M1_30_READINESS_AMENDMENT_HASH,
    M1_30_SEMANTIC_SPECIFICATION_HASH,
    PRIMARY_EXPOSURE_METRICS,
    CandidateTradeoffDecision,
    EconomicRiskMetrics,
    ExposureCandidateLock,
    ExposureControlDevelopmentProtocol,
    ExposureMechanismMetrics,
    InstrumentTradeoffDecision,
    evaluate_instrument_tradeoff,
    exposure_control_parameter_hash,
    select_development_candidate,
)
from quantos.strategy.research import (
    EXPOSURE_CONTROL_CODE,
    EXPOSURE_CONTROL_VERSION,
    FORMAL_EXPOSURE_CONTROL_CANDIDATES,
    exposure_control_specification,
    register_research_strategies,
)
from quantos.strategy.runtime import StrategyParameterBinder, StrategyRuntimeRegistry

VERSION_ID = UUID("00000000-0000-0000-0000-000000003100")
STRATEGY_ID = UUID("00000000-0000-0000-0000-000000003101")


def protocol() -> ExposureControlDevelopmentProtocol:
    return ExposureControlDevelopmentProtocol.create(
        strategy_version_id=VERSION_ID,
        strategy_spec_hash="a" * 64,
        strategy_code_hash="b" * 64,
        strategy_git_commit="c" * 40,
        code_provenance="synthetic",
    )


def mechanism(
    *,
    target: str = "0.5",
    deployed: str = "0.48",
    cash: str = "0.52",
    transitions: int = 4,
    on_bars: int = 6,
    off_bars: int = 4,
) -> ExposureMechanismMetrics:
    return ExposureMechanismMetrics(
        raw_regime_transition_count=transitions,
        on_regime_bar_count=on_bars,
        off_regime_bar_count=off_bars,
        average_target_exposure=Decimal(target),
        average_capital_deployed=Decimal(deployed),
        average_cash_fraction=Decimal(cash),
        minimum_capital_deployed=Decimal("0"),
        maximum_capital_deployed=Decimal("1"),
        time_with_nonzero_market_exposure=Decimal("1"),
        target_exposure_change_count=4,
        turnover=Decimal("1"),
        execution_cost=Decimal("10"),
    )


def economic(
    *,
    total_return: str = "0.10",
    volatility: str = "0.15",
    drawdown: str = "-0.15",
    sharpe: str = "0.5",
) -> EconomicRiskMetrics:
    return EconomicRiskMetrics(
        total_return=Decimal(total_return),
        cagr=Decimal("0.02"),
        max_drawdown=Decimal(drawdown),
        annualized_volatility=Decimal(volatility),
        sharpe_ratio=Decimal(sharpe),
        dividend_income=Decimal("10"),
        ending_equity=Decimal("11000"),
    )


def decision(
    instrument: str,
    candidate: str,
    *,
    candidate_return: str = "0.10",
    candidate_volatility: str = "0.15",
    candidate_drawdown: str = "-0.15",
    transitions: int = 4,
) -> InstrumentTradeoffDecision:
    return evaluate_instrument_tradeoff(
        instrument=instrument,  # type: ignore[arg-type]
        candidate=Decimal(candidate),
        baseline_mechanism=mechanism(target="0.4", deployed="0.38", cash="0.62"),
        candidate_mechanism=mechanism(transitions=transitions),
        baseline_economic=economic(total_return="0.10"),
        candidate_economic=economic(
            total_return=candidate_return,
            volatility=candidate_volatility,
            drawdown=candidate_drawdown,
        ),
        benchmark_economic=economic(volatility="0.20", drawdown="-0.20"),
    )


def candidate_decision(candidate: str, supported: int) -> CandidateTradeoffDecision:
    instruments = tuple(
        decision(
            symbol,
            candidate,
            candidate_return="0.10" if index < supported else "0.09",
        )
        for index, symbol in enumerate(("SPY", "QQQ", "IWM"))
    )
    return CandidateTradeoffDecision.create(
        Decimal(candidate),
        instruments,  # type: ignore[arg-type]
    )


def test_authority_runtime_candidate_and_reservation_are_exact() -> None:
    item = protocol()
    assert item.protocol_version == EXPOSURE_CONTROL_DEVELOPMENT_PROTOCOL_VERSION
    assert item.historical_m1_29_readiness_hash == M1_29_READINESS_HASH
    assert item.historical_m1_29_readiness_state == "NOT_READY"
    assert item.semantic_specification_hash == M1_30_SEMANTIC_SPECIFICATION_HASH
    assert item.readiness_amendment_hash == M1_30_READINESS_AMENDMENT_HASH
    assert item.current_readiness_state == "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
    assert item.development_reservation == "EXPOSURE_CONTROL_DEVELOPMENT_RESERVED"
    assert item.executable is False


def test_candidate_set_roles_and_exclusion_reasons_are_exact() -> None:
    item = protocol()
    assert tuple(
        candidate.off_state_target_percent for candidate in item.candidates
    ) == (FORMAL_EXPOSURE_CONTROL_CANDIDATES)
    assert tuple(candidate.role for candidate in item.candidates) == (
        "FIXED_BASELINE",
        "MODEST_EXPOSURE_FLOOR",
        "MODERATE_EXPOSURE_FLOOR",
    )
    assert "risk reduction" in item.candidate_075_exclusion_reason
    assert "fully invested" in item.candidate_100_exclusion_reason


def test_parameter_hashes_match_runtime_binder_identity() -> None:
    specification = exposure_control_specification(strategy_id=STRATEGY_ID)
    registry = register_research_strategies(StrategyRuntimeRegistry())
    definition = registry.get(EXPOSURE_CONTROL_CODE, EXPOSURE_CONTROL_VERSION)
    binder = StrategyParameterBinder()
    for candidate in FORMAL_EXPOSURE_CONTROL_CANDIDATES:
        bound = binder.bind(
            specification,
            definition,
            overrides={"off_state_target_percent": candidate},
        )
        assert bound.parameter_hash == exposure_control_parameter_hash(candidate)


@pytest.mark.parametrize(
    "candidate",
    (
        Decimal("-0.1"),
        Decimal("0.10"),
        Decimal("0.20"),
        Decimal("0.33"),
        Decimal("0.75"),
        Decimal("1"),
        Decimal("1.1"),
        0.25,
    ),
)
def test_formal_candidate_boundary_rejects_everything_else(candidate: object) -> None:
    with pytest.raises((ValidationError, ValueError)):
        ExposureCandidateLock.model_validate(
            {
                "off_state_target_percent": candidate,
                "role": "MODEST_EXPOSURE_FLOOR",
                "parameter_hash": "0" * 64,
            }
        )
    with pytest.raises(ValueError):
        exposure_control_parameter_hash(candidate)  # type: ignore[arg-type]


def test_protocol_is_deterministic_and_excludes_ephemeral_results() -> None:
    first, second = protocol(), protocol()
    assert first == second
    encoded = json.dumps(first.model_dump(mode="json"))
    for forbidden in ("created_at", "operator", "run_id", "future_result"):
        assert forbidden not in encoded


def test_artifact_round_trip_and_tamper_detection(tmp_path: Path) -> None:
    store = ExposureControlDevelopmentProtocolStore(tmp_path)
    store.write(protocol())
    assert store.load() == protocol()
    store.path.write_text(store.path.read_text().replace("SPY", "DIA"))
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load()


def test_protocol_freezes_metrics_datasets_and_no_leakage() -> None:
    item = protocol()
    assert item.primary_exposure_metrics == PRIMARY_EXPOSURE_METRICS
    assert item.economic_risk_metrics == ECONOMIC_RISK_METRICS
    assert item.validation_status == "NOT_EXECUTED_FOR_EXPOSURE_CONTROL"
    assert item.signal_persistence == "DISABLED"
    assert item.holding_constraint == "DISABLED"
    assert item.volatility_dependency == "NONE"
    assert item.path_dependence == "NONE"
    assert item.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"


@pytest.mark.parametrize("supported", (2, 3))
def test_two_or_three_of_three_support_passes(supported: int) -> None:
    assert candidate_decision("0.25", supported).state == (
        "MULTI_INSTRUMENT_TRADEOFF_CRITERION_PASS"
    )


def test_one_of_three_support_fails() -> None:
    assert candidate_decision("0.25", 1).state == (
        "MULTI_INSTRUMENT_TRADEOFF_CRITERION_FAIL"
    )


@pytest.mark.parametrize(
    ("kwargs", "failed_field"),
    (
        ({"candidate_return": "0.09"}, "opportunity_cost_direction_supported"),
        ({"candidate_volatility": "0.21"}, "volatility_boundary_preserved"),
        ({"candidate_drawdown": "-0.21"}, "max_drawdown_boundary_preserved"),
    ),
)
def test_required_tradeoff_dimension_failure_blocks_instrument(
    kwargs: dict[str, Any], failed_field: str
) -> None:
    item = decision("SPY", "0.25", **kwargs)
    assert getattr(item, failed_field) is False
    assert item.state == "EXPOSURE_CONTROL_TRADEOFF_NOT_SUPPORTED"


def test_selection_rules_cover_both_only_050_and_none() -> None:
    pass_025 = candidate_decision("0.25", 3)
    fail_025 = candidate_decision("0.25", 1)
    pass_050 = candidate_decision("0.50", 3)
    fail_050 = candidate_decision("0.50", 1)
    assert select_development_candidate(pass_025, pass_050) == "0.25"
    assert select_development_candidate(fail_025, pass_050) == "0.50"
    assert select_development_candidate(fail_025, fail_050) == "NONE"


def test_higher_return_sharpe_or_cagr_cannot_override_smaller_change() -> None:
    pass_025 = candidate_decision("0.25", 3)
    high_return_050 = tuple(
        decision(symbol, "0.50", candidate_return="0.50")
        for symbol in ("SPY", "QQQ", "IWM")
    )
    pass_050 = CandidateTradeoffDecision.create(
        Decimal("0.50"),
        high_return_050,  # type: ignore[arg-type]
    )
    assert select_development_candidate(pass_025, pass_050) == "0.25"


def test_implementation_anomaly_blocks_normal_selection() -> None:
    anomaly_rows = tuple(
        decision(symbol, "0.25", transitions=5) for symbol in ("SPY", "QQQ", "IWM")
    )
    anomaly = CandidateTradeoffDecision.create(
        Decimal("0.25"),
        anomaly_rows,  # type: ignore[arg-type]
    )
    assert (
        select_development_candidate(anomaly, candidate_decision("0.50", 3))
        == "MECHANISM_IMPLEMENTATION_ANOMALY"
    )
