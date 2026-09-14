"""Synthetic M1-27 authorization, decision, and artifact lifecycle tests."""

from __future__ import annotations

import inspect
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Literal, cast

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holding_constraint_development_models import (
    EconomicMetrics,
    MechanismMetrics,
)
from quantos.research.holding_constraint_development_protocol import ProtocolRange
from quantos.research.holding_constraint_validation_execution_artifacts import (
    HoldingConstraintValidationExecutionStore,
)
from quantos.research.holding_constraint_validation_execution_models import (
    HoldingValidationBenchmarkRunFacts,
    HoldingValidationEvaluationAttempt,
    HoldingValidationObservationRecord,
    HoldingValidationStrategyRunFacts,
    compare_holding_validation_runs,
    finalize_holding_validation_evaluation,
    finalize_holding_validation_replay,
)
from quantos.research.holding_constraint_validation_models import (
    CANDIDATE_3_PARAMETER_HASH,
    COMPARATOR_PARAMETER_HASH,
    SELECTED_PARAMETER_HASH,
    VALIDATION_SNAPSHOT_HASH,
    HoldingConstraintValidationAccessGuard,
    HoldingConstraintValidationExecutionAuthorization,
    HoldingConstraintValidationProtocol,
    HoldingConstraintValidationSeal,
    ValidationInstrument,
)

UTC = timezone.utc
NOW = datetime(2026, 9, 14, 10, 0, tzinfo=UTC)
SHA = "a" * 64
INSTRUMENTS = (("SPY", "ARCX"), ("QQQ", "XNAS"), ("IWM", "ARCX"))


def _authority() -> tuple[
    HoldingConstraintValidationProtocol,
    HoldingConstraintValidationSeal,
    HoldingConstraintValidationExecutionAuthorization,
]:
    protocol = HoldingConstraintValidationProtocol.create(code_provenance="git:test")
    seal = HoldingConstraintValidationSeal.create(protocol, sealed_at=NOW)
    authorization = HoldingConstraintValidationExecutionAuthorization.create(
        protocol,
        seal,
        created_at=NOW + timedelta(seconds=1),
        code_provenance="git:test",
    )
    return protocol, seal, authorization


def _mechanism(
    *,
    short_count: int = 2,
    short_ratio: str = "0.2",
    average_hold: str = "10",
    turnover: str = "2",
    cost: str = "20",
    raw: int = 8,
    suppressed: int = 1,
) -> MechanismMetrics:
    return MechanismMetrics(
        short_cycle_count=short_count,
        short_cycle_ratio=Decimal(short_ratio),
        round_trip_count=4,
        average_holding_duration=Decimal(average_hold),
        turnover=Decimal(turnover),
        execution_cost=Decimal(cost),
        raw_regime_transition_count=raw,
        eligible_position_transition_count=8,
        time_invested=Decimal("0.5"),
        average_capital_deployed=Decimal("0.49"),
        suppressed_exit_count=suppressed,
    )


def _economic(*, return_: str = "0.1") -> EconomicMetrics:
    return EconomicMetrics(
        total_return=Decimal(return_),
        cagr=Decimal("0.02"),
        max_drawdown=Decimal("-0.1"),
        annualized_volatility=Decimal("0.2"),
        sharpe_ratio=Decimal("0.1"),
        dividend_income=Decimal("50"),
        ending_equity=Decimal("11000"),
    )


def _run(
    symbol: str,
    exchange: str,
    role: Literal[
        "SELECTED_VALIDATION_CANDIDATE", "FIXED_BASELINE_COMPARATOR"
    ],
    *,
    mechanism: MechanismMetrics | None = None,
    return_: str = "0.1",
) -> HoldingValidationStrategyRunFacts:
    selected = role == "SELECTED_VALIDATION_CANDIDATE"
    return HoldingValidationStrategyRunFacts(
        instrument=cast(Literal["SPY", "QQQ", "IWM"], symbol),
        exchange=cast(Literal["ARCX", "XNAS"], exchange),
        role=role,
        minimum_holding_bars=2 if selected else 0,
        parameter_hash=(
            SELECTED_PARAMETER_HASH if selected else COMPARATOR_PARAMETER_HASH
        ),
        runtime_parameter_hash=SHA,
        input_hash=SHA,
        result_hash=SHA,
        metrics_hash=SHA,
        mechanism=mechanism
        or _mechanism(suppressed=1 if selected else 0),
        economic=_economic(return_=return_),
    )


def _evaluation_values(
    *, supported: int = 3, anomaly_at: int | None = None
) -> dict[str, object]:
    protocol, seal, authorization = _authority()
    selected = tuple(
        _run(
            symbol,
            exchange,
            "SELECTED_VALIDATION_CANDIDATE",
            mechanism=_mechanism(
                short_count=2 if index < supported else 5,
                average_hold="9" if anomaly_at == index else "10",
                raw=9 if anomaly_at == index else 8,
            ),
        )
        for index, (symbol, exchange) in enumerate(INSTRUMENTS)
    )
    comparator = tuple(
        _run(
            symbol,
            exchange,
            "FIXED_BASELINE_COMPARATOR",
            mechanism=_mechanism(short_count=3, suppressed=0),
        )
        for symbol, exchange in INSTRUMENTS
    )
    support = tuple(
        compare_holding_validation_runs(selected=left, comparator=right)
        for left, right in zip(selected, comparator, strict=True)
    )
    benchmarks = tuple(
        HoldingValidationBenchmarkRunFacts(
            instrument=cast(Literal["SPY", "QQQ", "IWM"], symbol),
            exchange=cast(Literal["ARCX", "XNAS"], exchange),
            runtime_parameter_hash=SHA,
            input_hash=SHA,
            result_hash=SHA,
            metrics_hash=SHA,
            economic=_economic(),
        )
        for symbol, exchange in INSTRUMENTS
    )
    anomalies = any(item.anomaly != "NONE" for item in support)
    count = sum(item.supported for item in support)
    decision = (
        "VALIDATION_BLOCKED_BY_IMPLEMENTATION_ANOMALY"
        if anomalies
        else ("MECHANISM_CONFIRMED" if count >= 2 else "MECHANISM_NOT_CONFIRMED")
    )
    return {
        "hypothesis_hash": protocol.hypothesis_hash,
        "readiness_hash": protocol.readiness_hash,
        "development_protocol_hash": protocol.development_protocol_hash,
        "development_evaluation_hash": protocol.development_evaluation_hash,
        "validation_protocol_hash": protocol.protocol_hash,
        "validation_seal_hash": seal.seal_hash,
        "authorization_hash": authorization.authorization_hash,
        "validation_snapshot_hash": protocol.validation_snapshot_hash,
        "strategy_version_id": protocol.strategy_version_id,
        "selected_parameter_hash": protocol.selected_candidate.parameter_hash,
        "comparator_parameter_hash": protocol.comparator.parameter_hash,
        "candidate_3_parameter_hash": protocol.candidate_3.parameter_hash,
        "universe": protocol.universe,
        "evaluation_start": datetime(2018, 1, 1, tzinfo=UTC),
        "evaluation_end": datetime(2022, 1, 1, tzinfo=UTC),
        "formal_selected_runs": selected,
        "formal_comparator_runs": comparator,
        "formal_benchmark_runs": benchmarks,
        "instrument_support": support,
        "supported_count": count,
        "implementation_anomaly_state": (
            "MECHANISM_IMPLEMENTATION_ANOMALY"
            if anomalies
            else "NO_IMPLEMENTATION_ANOMALY"
        ),
        "holding_gate_activation_state": "OBSERVED_HOLDING_GATE_ACTIVATION",
        "final_validation_decision": decision,
        "economic_evidence_state": "DESCRIPTIVE_ONLY",
        "cross_hypothesis_disclosure": (
            "2018-2021 was observed by Hypothesis 1.",
            "This is hypothesis-specific Validation.",
            "It is not a globally unseen strict holdout.",
        ),
        "candidate_3_formal_runs": 0,
        "candidate_3_replay_runs": 0,
        "candidate_3_untouched": True,
        "signal_persistence_runs": 0,
        "signal_persistence_untouched": True,
        "validation_observation_state": (
            "OBSERVED_FOR_HOLDING_CONSTRAINT_VALIDATION"
        ),
        "logical_validation_observations": 1,
        "provider_calls": 0,
        "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
        "year_2027_metadata_count": 0,
        "code_provenance": "git:test",
    }


def _require(**updates: object) -> None:
    protocol, seal, authorization = _authority()
    values: dict[str, object] = {
        "protocol": protocol,
        "seal": seal,
        "authorization": authorization,
        "snapshot_hash": VALIDATION_SNAPSHOT_HASH,
        "strategy_version_id": protocol.strategy_version_id,
        "parameter_hash": SELECTED_PARAMETER_HASH,
        "role": "SELECTED_VALIDATION_CANDIDATE",
        "instrument": protocol.universe[0],
        "range_": protocol.validation_range,
        "access_source": "SNAPSHOT_ONLY",
    }
    values.update(updates)
    HoldingConstraintValidationAccessGuard.require_access(**values)  # type: ignore[arg-type]


def test_authorization_is_deterministic_and_excludes_random_fields() -> None:
    protocol, seal, first = _authority()
    second = HoldingConstraintValidationExecutionAuthorization.create(
        protocol,
        seal,
        created_at=NOW + timedelta(minutes=2),
        code_provenance="git:test",
    )
    assert first.authorization_id != second.authorization_id
    assert first.authorization_hash == second.authorization_hash
    assert first.signal_persistence_access == "PROHIBITED"


def test_exact_protocol_seal_snapshot_and_selected_are_accepted() -> None:
    _require()


@pytest.mark.parametrize(
    "field",
    [
        "validation_protocol_hash",
        "validation_seal_hash",
        "validation_snapshot_hash",
        "selected_parameter_hash",
        "comparator_parameter_hash",
    ],
)
def test_wrong_authorization_identity_is_rejected(field: str) -> None:
    protocol, seal, authorization = _authority()
    changed = authorization.model_copy(update={field: "0" * 64})
    with pytest.raises(ResearchProtocolError):
        _require(protocol=protocol, seal=seal, authorization=changed)


def test_wrong_protocol_and_seal_are_rejected() -> None:
    protocol, seal, authorization = _authority()
    with pytest.raises(ResearchProtocolError):
        _require(
            protocol=protocol.model_copy(update={"protocol_hash": "0" * 64}),
            seal=seal,
            authorization=authorization,
        )
    with pytest.raises(ResearchProtocolError):
        _require(
            protocol=protocol,
            seal=seal.model_copy(update={"seal_hash": "0" * 64}),
            authorization=authorization,
        )


def test_wrong_snapshot_strategy_parameter_universe_and_range_are_rejected() -> None:
    protocol, _, _ = _authority()
    wrong_range = ProtocolRange(
        start=datetime(2027, 1, 1, tzinfo=UTC).date(),
        end_exclusive=datetime(2028, 1, 1, tzinfo=UTC).date(),
    )
    for update in (
        {"snapshot_hash": "0" * 64},
        {"strategy_version_id": __import__("uuid").uuid4()},
        {"parameter_hash": "0" * 64},
        {"instrument": ValidationInstrument(symbol="SPY", exchange="XNAS")},
        {"range_": wrong_range},
    ):
        with pytest.raises(ResearchProtocolError):
            _require(**update)
    assert protocol.validation_range != wrong_range


def test_comparator_is_accepted_only_for_comparator_role() -> None:
    _require(
        parameter_hash=COMPARATOR_PARAMETER_HASH,
        role="FIXED_BASELINE_COMPARATOR",
    )
    with pytest.raises(ResearchProtocolError, match="role"):
        _require(parameter_hash=COMPARATOR_PARAMETER_HASH)


def test_benchmark_requires_exact_authorization_and_universe() -> None:
    protocol, seal, authorization = _authority()
    HoldingConstraintValidationAccessGuard.require_benchmark_access(
        protocol=protocol,
        seal=seal,
        authorization=authorization,
        snapshot_hash=protocol.validation_snapshot_hash,
        strategy_version_id=protocol.benchmark_version_id,
        instrument=protocol.universe[0],
        range_=protocol.validation_range,
        access_source="SNAPSHOT_ONLY",
    )
    with pytest.raises(ResearchProtocolError):
        HoldingConstraintValidationAccessGuard.require_benchmark_access(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            snapshot_hash=protocol.validation_snapshot_hash,
            strategy_version_id=protocol.benchmark_version_id,
            instrument=ValidationInstrument(symbol="SPY", exchange="XNAS"),
            range_=protocol.validation_range,
            access_source="SNAPSHOT_ONLY",
        )


def test_candidate_3_provider_signal_persistence_and_2027_are_rejected() -> None:
    with pytest.raises(ResearchProtocolError, match="Candidate 3"):
        _require(parameter_hash=CANDIDATE_3_PARAMETER_HASH)
    with pytest.raises(ResearchProtocolError, match="Provider"):
        _require(access_source="PROVIDER")
    protocol, seal, authorization = _authority()
    changed = authorization.model_copy(update={"signal_persistence_access": "ALLOWED"})
    with pytest.raises(ResearchProtocolError):
        _require(protocol=protocol, seal=seal, authorization=changed)
    changed = authorization.model_copy(update={"year_2027_access": "ALLOWED"})
    with pytest.raises(ResearchProtocolError):
        _require(protocol=protocol, seal=seal, authorization=changed)


def test_no_generic_bypass_exists() -> None:
    parameters = inspect.signature(
        HoldingConstraintValidationAccessGuard.require_access
    ).parameters
    assert "allow_validation" not in parameters


def test_raw_mismatch_and_average_hold_decrease_block_validation() -> None:
    for values in (
        (_mechanism(raw=9), _mechanism(raw=8, suppressed=0)),
        (
            _mechanism(average_hold="9"),
            _mechanism(average_hold="10", suppressed=0),
        ),
    ):
        support = compare_holding_validation_runs(
            selected=_run(
                "SPY",
                "ARCX",
                "SELECTED_VALIDATION_CANDIDATE",
                mechanism=values[0],
            ),
            comparator=_run(
                "SPY",
                "ARCX",
                "FIXED_BASELINE_COMPARATOR",
                mechanism=values[1],
            ),
        )
        assert support.anomaly == "MECHANISM_IMPLEMENTATION_ANOMALY"
        assert not support.supported


@pytest.mark.parametrize(
    ("supported", "decision"),
    [
        (3, "MECHANISM_CONFIRMED"),
        (2, "MECHANISM_CONFIRMED"),
        (1, "MECHANISM_NOT_CONFIRMED"),
        (0, "MECHANISM_NOT_CONFIRMED"),
    ],
)
def test_cross_instrument_decisions(supported: int, decision: str) -> None:
    evaluation = finalize_holding_validation_evaluation(
        _evaluation_values(supported=supported)
    )
    assert evaluation.supported_count == supported
    assert evaluation.final_validation_decision == decision


def test_anomaly_blocks_cross_instrument_confirmation() -> None:
    evaluation = finalize_holding_validation_evaluation(
        _evaluation_values(supported=3, anomaly_at=0)
    )
    assert (
        evaluation.final_validation_decision
        == "VALIDATION_BLOCKED_BY_IMPLEMENTATION_ANOMALY"
    )


def test_equality_is_supported() -> None:
    selected = _run("SPY", "ARCX", "SELECTED_VALIDATION_CANDIDATE")
    comparator = _run("SPY", "ARCX", "FIXED_BASELINE_COMPARATOR")
    assert compare_holding_validation_runs(
        selected=selected, comparator=comparator
    ).supported


def test_economic_results_cannot_rescue_or_negate_mechanism() -> None:
    failure = compare_holding_validation_runs(
        selected=_run(
            "SPY",
            "ARCX",
            "SELECTED_VALIDATION_CANDIDATE",
            mechanism=_mechanism(short_count=5),
            return_="9",
        ),
        comparator=_run("SPY", "ARCX", "FIXED_BASELINE_COMPARATOR", return_="-0.9"),
    )
    success = compare_holding_validation_runs(
        selected=_run("SPY", "ARCX", "SELECTED_VALIDATION_CANDIDATE", return_="-0.9"),
        comparator=_run("SPY", "ARCX", "FIXED_BASELINE_COMPARATOR", return_="9"),
    )
    assert not failure.supported
    assert success.supported


def test_no_gate_activation_is_recorded_without_automatic_failure() -> None:
    values = _evaluation_values()
    formal_selected = cast(
        tuple[HoldingValidationStrategyRunFacts, ...],
        values["formal_selected_runs"],
    )
    selected = tuple(
        item.model_copy(
            update={
                "mechanism": item.mechanism.model_copy(
                    update={"suppressed_exit_count": 0}
                )
            }
        )
        for item in formal_selected
    )
    values["formal_selected_runs"] = selected
    values["holding_gate_activation_state"] = "NO_OBSERVED_HOLDING_GATE_ACTIVATION"
    evaluation = finalize_holding_validation_evaluation(values)
    assert evaluation.final_validation_decision == "MECHANISM_CONFIRMED"


def test_evaluation_is_deterministic_and_historical_identity_is_enforced() -> None:
    first = finalize_holding_validation_evaluation(_evaluation_values())
    second = finalize_holding_validation_evaluation(_evaluation_values())
    assert first.evaluation_id == second.evaluation_id
    assert first.evaluation_hash == second.evaluation_hash
    changed = _evaluation_values()
    changed["development_evaluation_hash"] = "0" * 64
    with pytest.raises(ValidationError, match="inconsistent"):
        finalize_holding_validation_evaluation(changed)


def test_candidate_3_signal_persistence_and_observation_are_exact() -> None:
    evaluation = finalize_holding_validation_evaluation(_evaluation_values())
    assert evaluation.candidate_3_formal_runs == 0
    assert evaluation.candidate_3_replay_runs == 0
    assert evaluation.signal_persistence_runs == 0
    assert evaluation.logical_validation_observations == 1
    assert (
        evaluation.validation_observation_state
        == "OBSERVED_FOR_HOLDING_CONSTRAINT_VALIDATION"
    )


def test_artifact_order_reload_tamper_and_replay(tmp_path: Path) -> None:
    protocol, seal, authorization = _authority()
    evaluation = finalize_holding_validation_evaluation(_evaluation_values())
    store = HoldingConstraintValidationExecutionStore(tmp_path)
    attempt = HoldingValidationEvaluationAttempt(
        started_at=NOW,
        authorization_hash=authorization.authorization_hash,
        validation_protocol_hash=protocol.protocol_hash,
        validation_seal_hash=seal.seal_hash,
        validation_snapshot_hash=VALIDATION_SNAPSHOT_HASH,
        state="HOLDING_CONSTRAINT_VALIDATION_EVALUATION_ATTEMPTED",
        fail_closed_observation_rule=(
            "must never revert to unopened after possible first Bar consumption"
        ),
    )
    with pytest.raises(ResearchProtocolError, match="authorization"):
        store.write_attempt(attempt)
    store.write_authorization(authorization)
    store.write_attempt(attempt)
    store.write_evaluation(evaluation)
    observation = HoldingValidationObservationRecord.create(
        evaluation, observed_at=NOW
    )
    store.write_observation(observation)
    replay = finalize_holding_validation_replay(
        {
            "formal_evaluation_hash": evaluation.evaluation_hash,
            "replayed_evaluation_hash": evaluation.evaluation_hash,
            "replay_selected_runs": evaluation.formal_selected_runs,
            "replay_comparator_runs": evaluation.formal_comparator_runs,
            "replay_benchmark_runs": evaluation.formal_benchmark_runs,
            "instrument_support": evaluation.instrument_support,
            "implementation_anomaly_state": evaluation.implementation_anomaly_state,
            "final_validation_decision": evaluation.final_validation_decision,
            "logical_observation_delta": 0,
            "candidate_3_runs": 0,
            "signal_persistence_runs": 0,
        }
    )
    store.write_replay(replay)
    assert store.is_complete()
    assert store.load_authorization() == authorization
    assert store.load_evaluation() == evaluation
    assert store.load_replay() == replay
    assert store.observation_count() == 1
    store.evaluation_path.write_text(
        store.evaluation_path.read_text().replace(SHA, "b" * 64, 1)
    )
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load_evaluation()
