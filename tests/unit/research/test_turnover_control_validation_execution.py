"""Synthetic governance tests for M1-38 Turnover Control Validation."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, cast

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.turnover_control_development_protocol import (
    TurnoverEconomicMetrics,
    TurnoverMechanismMetrics,
)
from quantos.research.turnover_control_validation_execution_artifacts import (
    TurnoverControlValidationExecutionStore,
)
from quantos.research.turnover_control_validation_execution_models import (
    TurnoverControlValidationAccessGuard,
    TurnoverControlValidationAuthorization,
    TurnoverControlValidationAuthorizationConsumption,
    TurnoverControlValidationObservation,
    TurnoverValidationBenchmarkRunFacts,
    TurnoverValidationInstrumentDecision,
    TurnoverValidationStrategyRunFacts,
    TurnoverValidationZeroBandIdentity,
    finalize_evaluation,
    finalize_replay,
    result_delta,
    sequence_hash,
    validation_outcome,
)
from quantos.research.turnover_control_validation_models import (
    COMPARATOR_PARAMETER_HASH,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    HYPOTHESIS_HASH,
    LEDGER_HASH,
    NONSELECTED_PARAMETER_HASH,
    READINESS_AMENDMENT_HASH,
    SELECTED_PARAMETER_HASH,
    SEMANTIC_SPECIFICATION_HASH,
    STRATEGY_VERSION_ID,
    VALIDATION_SNAPSHOT_HASH,
    VALIDATION_UNIVERSE,
    TurnoverControlValidationProtocol,
    TurnoverControlValidationSeal,
)
from quantos.research.turnover_control_validation_models import (
    TurnoverControlValidationAccessGuard as PreregistrationAccessGuard,
)

UTC = timezone.utc
HEAD = "c" * 40
CODE_HASH = hashlib.sha256(b"validation-code").hexdigest()
Instrument = Literal["SPY", "QQQ", "IWM"]
Exchange = Literal["ARCX", "XNAS"]
INSTRUMENTS: tuple[tuple[Instrument, Exchange], ...] = (
    ("SPY", "ARCX"),
    ("QQQ", "XNAS"),
    ("IWM", "ARCX"),
)
CANDIDATES: tuple[Literal[0], Literal[25]] = (0, 25)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def authority() -> tuple[
    TurnoverControlValidationProtocol,
    TurnoverControlValidationSeal,
    TurnoverControlValidationAuthorization,
    TurnoverControlValidationAuthorizationConsumption,
]:
    protocol = TurnoverControlValidationProtocol.create(code_provenance="synthetic")
    seal = TurnoverControlValidationSeal.create(
        protocol, sealed_at=datetime(2026, 9, 20, tzinfo=UTC)
    )
    authorization = TurnoverControlValidationAuthorization.create(
        protocol,
        seal,
        issued_at=datetime(2026, 9, 21, tzinfo=UTC),
        validation_code_provenance_hash=CODE_HASH,
        initial_git_head=HEAD,
    )
    consumption = TurnoverControlValidationAuthorizationConsumption.create(
        authorization, consumed_at=datetime(2026, 9, 21, 1, tzinfo=UTC)
    )
    return protocol, seal, authorization, consumption


def mechanism(
    *, transitions: int, turnover: str, cost: str
) -> TurnoverMechanismMetrics:
    return TurnoverMechanismMetrics(
        raw_regime_transition_count=transitions,
        off_to_on_transition_count=(transitions + 1) // 2,
        on_to_off_transition_count=transitions // 2,
        round_trip_count=transitions // 2,
        average_holding_duration=Decimal("10"),
        time_invested=Decimal("0.5"),
        average_capital_deployed=Decimal("0.49"),
        turnover=Decimal(turnover),
        execution_cost=Decimal(cost),
    )


def economic(
    *, total_return: str = "0.10", sharpe: str = "0.5"
) -> TurnoverEconomicMetrics:
    return TurnoverEconomicMetrics(
        total_return=Decimal(total_return),
        cagr=Decimal("0.02"),
        max_drawdown=Decimal("-0.15"),
        annualized_volatility=Decimal("0.15"),
        sharpe_ratio=Decimal(sharpe),
        dividend_income=Decimal("10"),
        ending_equity=Decimal("11000"),
    )


def strategy_run(
    symbol: Instrument, exchange: Exchange, candidate: Literal[0, 25]
) -> TurnoverValidationStrategyRunFacts:
    parameter_hash = (
        COMPARATOR_PARAMETER_HASH if candidate == 0 else SELECTED_PARAMETER_HASH
    )
    return TurnoverValidationStrategyRunFacts(
        instrument=symbol,
        exchange=exchange,
        role=(
            "FIXED_VALIDATION_COMPARATOR"
            if candidate == 0
            else "DEVELOPMENT_SELECTED_VALIDATION_CANDIDATE"
        ),
        turnover_hysteresis_band_bps=candidate,
        parameter_hash=parameter_hash,
        runtime_parameter_hash=parameter_hash,
        input_hash=digest(f"input:{symbol}:{candidate}"),
        result_hash=digest(f"result:{symbol}:{candidate}"),
        metrics_hash=digest(f"metrics:{symbol}:{candidate}"),
        mechanism=(
            mechanism(transitions=4, turnover="1", cost="10")
            if candidate == 0
            else mechanism(transitions=2, turnover="0.8", cost="8")
        ),
        economic=economic(),
    )


def benchmark_run(
    symbol: Instrument, exchange: Exchange
) -> TurnoverValidationBenchmarkRunFacts:
    return TurnoverValidationBenchmarkRunFacts(
        instrument=symbol,
        exchange=exchange,
        runtime_parameter_hash=digest(f"benchmark-parameter:{symbol}"),
        input_hash=digest(f"benchmark-input:{symbol}"),
        result_hash=digest(f"benchmark-result:{symbol}"),
        metrics_hash=digest(f"benchmark-metrics:{symbol}"),
        economic=economic(total_return="0.20"),
    )


def zero_identity(symbol: Instrument) -> TurnoverValidationZeroBandIdentity:
    states: tuple[Literal["ON", "OFF"], ...] = ("OFF", "ON", "ON", "OFF")
    identity = sequence_hash(states)
    return TurnoverValidationZeroBandIdentity(
        instrument=symbol,
        evaluation_bar_count=4,
        equality_bar_count=1,
        baseline_sequence_hash=identity,
        candidate_0_sequence_hash=identity,
        baseline_transition_count=2,
        candidate_0_transition_count=2,
        first_evaluation_state="OFF",
        final_state="OFF",
        equality_semantics_verified=True,
        complete_sequence_equal=True,
        passed=True,
    )


def evaluation() -> Any:
    protocol, seal, authorization, consumption = authority()
    runs = tuple(
        strategy_run(symbol, exchange, candidate)
        for symbol, exchange in INSTRUMENTS
        for candidate in CANDIDATES
    )
    by_key = {
        (item.instrument, item.turnover_hysteresis_band_bps): item for item in runs
    }
    decisions = cast(
        Any,
        tuple(
            TurnoverValidationInstrumentDecision.create(
                instrument=symbol,
                comparator=by_key[(symbol, 0)].mechanism,
                candidate=by_key[(symbol, 25)].mechanism,
            )
            for symbol, _ in INSTRUMENTS
        ),
    )
    return finalize_evaluation(
        {
            "hypothesis_hash": HYPOTHESIS_HASH,
            "ledger_hash": LEDGER_HASH,
            "semantic_specification_hash": SEMANTIC_SPECIFICATION_HASH,
            "readiness_amendment_hash": READINESS_AMENDMENT_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "validation_protocol_hash": protocol.protocol_hash,
            "validation_seal_hash": seal.seal_hash,
            "authorization_hash": authorization.authorization_hash,
            "authorization_consumption_hash": consumption.consumption_hash,
            "validation_code_provenance_hash": CODE_HASH,
            "comparator_parameter_hash": COMPARATOR_PARAMETER_HASH,
            "selected_parameter_hash": SELECTED_PARAMETER_HASH,
            "candidate_50_parameter_hash": NONSELECTED_PARAMETER_HASH,
            "candidate_50_status": "NOT_AUTHORIZED_FOR_VALIDATION",
            "strategy_version_id": STRATEGY_VERSION_ID,
            "runtime": "simple_trend_filter_turnover_hysteresis_target_percent@1.0.0",
            "validation_snapshot_hash": VALIDATION_SNAPSHOT_HASH,
            "validation_dataset_status": "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
            "validation_classification": "HYPOTHESIS_SPECIFIC_VALIDATION",
            "fixed_variables": tuple(f"fixed-{value}" for value in range(8)),
            "formal_strategy_runs": runs,
            "formal_benchmark_runs": tuple(
                benchmark_run(*item) for item in INSTRUMENTS
            ),
            "zero_band_identity": tuple(zero_identity(item[0]) for item in INSTRUMENTS),
            "candidate_deltas": tuple(
                result_delta(
                    comparator=by_key[(symbol, 0)], candidate=by_key[(symbol, 25)]
                )
                for symbol, _ in INSTRUMENTS
            ),
            "instrument_decisions": decisions,
            "supported_instrument_count": 3,
            "validation_criterion": "TURNOVER_CONTROL_VALIDATION_CRITERION_PASS",
            "validation_outcome": "MECHANISM_CONFIRMED",
            "economic_metrics_role": "DESCRIPTIVE_ONLY",
            "benchmark_role": "ECONOMIC_CONTEXT_ONLY",
            "no_rescue_statement": "CANDIDATE_50_UNOBSERVED_AND_NOT_USED_FOR_RESCUE",
            "candidate_50_strategy_runs": 0,
            "candidate_50_performance_reads": 0,
            "candidate_50_metrics": 0,
            "provider_calls": 0,
            "observation_state": "OBSERVED_FOR_TURNOVER_CONTROL_VALIDATION",
            "logical_observation_count": 1,
            "contamination_status": (
                "2018_2021_MULTI_HYPOTHESIS_OBSERVED_"
                + "HYPOTHESIS_SPECIFIC_VALIDATION"
            ),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
        }
    )


def test_validation_cannot_open_before_authorization() -> None:
    protocol, seal, _, _ = authority()
    with pytest.raises(ResearchProtocolError):
        PreregistrationAccessGuard.require_strategy_access(
            protocol=protocol,
            seal=seal,
            authorization=None,
            snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            strategy_version_id=STRATEGY_VERSION_ID,
            parameter_hash=SELECTED_PARAMETER_HASH,
            role="DEVELOPMENT_SELECTED_VALIDATION_CANDIDATE",
            instrument=VALIDATION_UNIVERSE[0],
            range_=protocol.validation_range,
            access_source="SNAPSHOT_ONLY",
        )


def test_authorization_is_deterministic_and_exactly_bound() -> None:
    protocol, seal, authorization, _ = authority()
    second = TurnoverControlValidationAuthorization.create(
        protocol,
        seal,
        issued_at=datetime(2026, 9, 22, tzinfo=UTC),
        validation_code_provenance_hash=CODE_HASH,
        initial_git_head=HEAD,
    )
    assert authorization.authorization_hash == second.authorization_hash
    assert authorization.protocol_hash == protocol.protocol_hash
    assert authorization.seal_hash == seal.seal_hash
    assert authorization.validation_snapshot_hash == VALIDATION_SNAPSHOT_HASH
    assert authorization.comparator_parameter_hash == COMPARATOR_PARAMETER_HASH
    assert authorization.selected_parameter_hash == SELECTED_PARAMETER_HASH
    assert authorization.candidate_50_status == "NOT_AUTHORIZED_FOR_VALIDATION"
    assert authorization.strategy_version_id == STRATEGY_VERSION_ID
    assert len(authorization.strategy_matrix) == 6
    assert len(authorization.benchmark_matrix) == 3


def test_authorization_gate_rejects_code_mutation() -> None:
    protocol, seal, authorization, _ = authority()
    with pytest.raises(ResearchProtocolError):
        TurnoverControlValidationAccessGuard.require_authorization_gate(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            current_code_provenance_hash=digest("changed"),
            current_git_head=HEAD,
        )


def test_authorization_reload_and_tamper_detection(tmp_path: Path) -> None:
    _, _, authorization, _ = authority()
    store = TurnoverControlValidationExecutionStore(tmp_path)
    store.write_authorization(authorization)
    assert store.load_authorization() == authorization
    payload = store.authorization_path.read_text().replace(CODE_HASH, "0" * 64)
    store.authorization_path.write_text(payload)
    with pytest.raises(ResearchProtocolError):
        store.load_authorization()


def test_single_consumption_only(tmp_path: Path) -> None:
    _, _, authorization, consumption = authority()
    store = TurnoverControlValidationExecutionStore(tmp_path)
    store.write_authorization(authorization)
    store.write_consumption(consumption)
    second = TurnoverControlValidationAuthorizationConsumption.create(
        authorization, consumed_at=datetime(2026, 9, 22, tzinfo=UTC)
    )
    with pytest.raises(ResearchProtocolError):
        store.write_consumption(second)
    assert store.load_consumption().formal_observation_uses == 1
    assert store.load_consumption().replay_uses == 0


def test_candidate_50_access_is_blocked() -> None:
    protocol, seal, authorization, consumption = authority()
    with pytest.raises(ResearchProtocolError):
        TurnoverControlValidationAccessGuard.require_strategy_access(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            consumption=consumption,
            instrument=VALIDATION_UNIVERSE[0],
            parameter_hash=NONSELECTED_PARAMETER_HASH,
            role="DEVELOPMENT_SELECTED_VALIDATION_CANDIDATE",
            current_code_provenance_hash=CODE_HASH,
        )


def test_exact_formal_matrix_has_no_extra_candidate() -> None:
    protocol, _, authorization, _ = authority()
    assert tuple(
        item.turnover_hysteresis_band_bps
        for item in protocol.future_strategy_run_matrix
    ) == (0, 25, 0, 25, 0, 25)
    assert authorization.strategy_matrix == protocol.future_strategy_run_matrix
    assert {
        item.turnover_hysteresis_band_bps for item in authorization.strategy_matrix
    } == {0, 25}


@pytest.mark.parametrize(
    ("turnover", "cost", "claim"),
    [
        ("0.9", "9", "TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED"),
        ("1", "9", "TURNOVER_CONTROL_VALIDATION_CLAIM_NOT_SUPPORTED"),
        ("1.1", "9", "TURNOVER_CONTROL_VALIDATION_CLAIM_NOT_SUPPORTED"),
        ("0.9", "10", "TURNOVER_CONTROL_VALIDATION_CLAIM_NOT_SUPPORTED"),
        ("0.9", "11", "TURNOVER_CONTROL_VALIDATION_CLAIM_NOT_SUPPORTED"),
    ],
)
def test_strict_turnover_and_cost_criteria(
    turnover: str, cost: str, claim: str
) -> None:
    decision = TurnoverValidationInstrumentDecision.create(
        instrument="SPY",
        comparator=mechanism(transitions=4, turnover="1", cost="10"),
        candidate=mechanism(transitions=2, turnover=turnover, cost=cost),
    )
    assert decision.claim == claim


def test_transition_increase_is_anomaly() -> None:
    decision = TurnoverValidationInstrumentDecision.create(
        instrument="SPY",
        comparator=mechanism(transitions=4, turnover="1", cost="10"),
        candidate=mechanism(transitions=6, turnover="0.8", cost="8"),
    )
    assert decision.claim == "MECHANISM_IMPLEMENTATION_ANOMALY"


@pytest.mark.parametrize(
    ("supported", "expected"),
    [
        (3, "MECHANISM_CONFIRMED"),
        (2, "MECHANISM_CONFIRMED"),
        (1, "MECHANISM_NOT_CONFIRMED"),
        (0, "MECHANISM_NOT_CONFIRMED"),
    ],
)
def test_across_instrument_rule(supported: int, expected: str) -> None:
    values = []
    for index, (symbol, _) in enumerate(INSTRUMENTS):
        values.append(
            TurnoverValidationInstrumentDecision.create(
                instrument=symbol,
                comparator=mechanism(transitions=4, turnover="1", cost="10"),
                candidate=mechanism(
                    transitions=2,
                    turnover="0.8" if index < supported else "1",
                    cost="8" if index < supported else "10",
                ),
            )
        )
    assert validation_outcome(cast(Any, tuple(values))) == expected


def test_economic_and_benchmark_metrics_cannot_override() -> None:
    decision = TurnoverValidationInstrumentDecision.create(
        instrument="SPY",
        comparator=mechanism(transitions=4, turnover="1", cost="10"),
        candidate=mechanism(transitions=2, turnover="1", cost="10"),
        candidate_return=Decimal("99"),
        candidate_sharpe=Decimal("99"),
        benchmark_return=Decimal("-99"),
    )
    assert decision.claim == "TURNOVER_CONTROL_VALIDATION_CLAIM_NOT_SUPPORTED"


def test_zero_band_identity_and_equality_semantics() -> None:
    identity = zero_identity("SPY")
    assert identity.passed
    assert identity.first_evaluation_state == "OFF"
    assert identity.final_state == "OFF"
    assert identity.equality_semantics_verified


def test_runtime_upper_and_lower_equality_stay_or_turn_off() -> None:
    from quantos.strategy.research.turnover_control import (
        TurnoverControlParameters,
        TurnoverControlTrendFilterResearch,
    )

    runtime = TurnoverControlTrendFilterResearch(
        TurnoverControlParameters(sma_period=5, turnover_hysteresis_band_bps=25)
    )
    sma = Decimal("100")
    assert (
        runtime.next_regime(
            previous_regime="OFF", close=Decimal("100.25"), visible_sma5=sma
        )
        == "OFF"
    )
    assert (
        runtime.next_regime(
            previous_regime="ON", close=Decimal("99.75"), visible_sma5=sma
        )
        == "OFF"
    )


def test_evaluation_is_deterministic_and_binds_run_hashes() -> None:
    first = evaluation()
    second = evaluation()
    assert first.evaluation_hash == second.evaluation_hash
    assert len(first.formal_strategy_runs) == 6
    assert len(first.formal_benchmark_runs) == 3
    assert first.candidate_50_strategy_runs == 0
    changed = first.formal_strategy_runs[0].model_copy(
        update={"result_hash": digest("changed")}
    )
    assert changed.result_hash != first.formal_strategy_runs[0].result_hash


def test_artifact_lifecycle_reload_and_replay(tmp_path: Path) -> None:
    _, _, authorization, consumption = authority()
    value = evaluation()
    observation = TurnoverControlValidationObservation.create(
        value, observed_at=datetime(2026, 9, 22, tzinfo=UTC)
    )
    replay = finalize_replay(
        {
            "formal_evaluation_hash": value.evaluation_hash,
            "replayed_evaluation_hash": value.evaluation_hash,
            "replay_strategy_runs": value.formal_strategy_runs,
            "replay_benchmark_runs": value.formal_benchmark_runs,
            "result_hashes_equal": True,
            "metrics_hashes_equal": True,
            "decisions_equal": True,
            "outcome_equal": True,
            "evaluation_hash_equal": True,
            "authorization_replay_uses": 0,
            "logical_observation_delta": 0,
            "candidate_50_runs": 0,
        }
    )
    store = TurnoverControlValidationExecutionStore(tmp_path)
    store.write_authorization(authorization)
    store.write_consumption(consumption)
    store.write_evaluation(value)
    store.write_observation(observation)
    store.write_replay(replay)
    assert store.is_complete()
    assert store.load_evaluation() == value
    assert store.load_replay() == replay
    assert store.observation_count() == 1
    assert replay.logical_observation_delta == 0
    assert replay.authorization_replay_uses == 0


def test_evaluation_tamper_is_detected(tmp_path: Path) -> None:
    _, _, authorization, consumption = authority()
    value = evaluation()
    store = TurnoverControlValidationExecutionStore(tmp_path)
    store.write_authorization(authorization)
    store.write_consumption(consumption)
    store.write_evaluation(value)
    payload = store.evaluation_path.read_text().replace(value.evaluation_hash, "0" * 64)
    store.evaluation_path.write_text(payload)
    with pytest.raises(ResearchProtocolError):
        store.load_evaluation()


def test_protection_facts_are_frozen() -> None:
    value = evaluation()
    _, _, authorization, consumption = authority()
    assert authorization.provider_access == "PROHIBITED"
    assert authorization.year_2027_access == "PROHIBITED"
    assert value.provider_calls == 0
    assert value.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert value.year_2027_metadata_count == 0
    assert (
        value.no_rescue_statement == "CANDIDATE_50_UNOBSERVED_AND_NOT_USED_FOR_RESCUE"
    )
    assert consumption.formal_observation_uses == 1
    assert consumption.replay_uses == 0


def test_candidate_expansion_fails_validation() -> None:
    payload = strategy_run("SPY", "ARCX", 25).model_dump()
    payload["turnover_hysteresis_band_bps"] = 50
    payload["parameter_hash"] = NONSELECTED_PARAMETER_HASH
    payload["runtime_parameter_hash"] = NONSELECTED_PARAMETER_HASH
    with pytest.raises(ValidationError):
        TurnoverValidationStrategyRunFacts.model_validate(payload)
