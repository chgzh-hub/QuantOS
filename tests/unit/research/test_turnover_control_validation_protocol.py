"""Synthetic M1-37 Protocol, Seal, decision and access protection tests."""

from __future__ import annotations

import inspect
import socket
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import cast

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.turnover_control_development_protocol import ProtocolRange
from quantos.research.turnover_control_validation_artifacts import (
    TurnoverControlValidationProtocolStore,
)
from quantos.research.turnover_control_validation_models import (
    COMPARATOR_PARAMETER_HASH,
    NONSELECTED_PARAMETER_HASH,
    SELECTED_PARAMETER_HASH,
    STRATEGY_VERSION_ID,
    VALIDATION_SNAPSHOT_HASH,
    InstrumentDecision,
    TurnoverControlValidationAccessGuard,
    TurnoverControlValidationExecutionAuthorization,
    TurnoverControlValidationProtocol,
    TurnoverControlValidationSeal,
    TurnoverValidationMechanismFacts,
    ValidationInstrument,
    instrument_validation_decision,
    validation_outcome,
)

SEALED_AT = datetime(2026, 9, 21, 12, 0, tzinfo=timezone.utc)
AUTHORIZED_AT = SEALED_AT + timedelta(minutes=1)
VALIDATION_RANGE = ProtocolRange(start=date(2018, 1, 1), end_exclusive=date(2022, 1, 1))
SPY = ValidationInstrument(symbol="SPY", exchange="ARCX")


def _protocol() -> TurnoverControlValidationProtocol:
    return TurnoverControlValidationProtocol.create(code_provenance="git:test")


def _seal(
    protocol: TurnoverControlValidationProtocol | None = None,
    *,
    sealed_at: datetime = SEALED_AT,
) -> TurnoverControlValidationSeal:
    return TurnoverControlValidationSeal.create(
        protocol or _protocol(), sealed_at=sealed_at
    )


def _authorization(
    protocol: TurnoverControlValidationProtocol | None = None,
    seal: TurnoverControlValidationSeal | None = None,
) -> TurnoverControlValidationExecutionAuthorization:
    frozen = protocol or _protocol()
    frozen_seal = seal or _seal(frozen)
    return TurnoverControlValidationExecutionAuthorization.create(
        frozen,
        frozen_seal,
        issued_at=AUTHORIZED_AT,
    )


def _facts(
    *,
    raw: int = 10,
    turnover: str = "10",
    cost: str = "5",
) -> TurnoverValidationMechanismFacts:
    return TurnoverValidationMechanismFacts(
        raw_regime_transition_count=raw,
        off_to_on_transition_count=(raw + 1) // 2,
        on_to_off_transition_count=raw // 2,
        turnover=Decimal(turnover),
        execution_cost=Decimal(cost),
    )


def _require(
    *,
    protocol: TurnoverControlValidationProtocol | None = None,
    seal: TurnoverControlValidationSeal | None = None,
    authorization: TurnoverControlValidationExecutionAuthorization | None = None,
    snapshot_hash: str = VALIDATION_SNAPSHOT_HASH,
    parameter_hash: str = SELECTED_PARAMETER_HASH,
    role: str = "DEVELOPMENT_SELECTED_VALIDATION_CANDIDATE",
    access_source: str = "SNAPSHOT_ONLY",
) -> None:
    frozen = protocol or _protocol()
    TurnoverControlValidationAccessGuard.require_strategy_access(
        protocol=frozen,
        seal=seal,
        authorization=authorization,
        snapshot_hash=snapshot_hash,
        strategy_version_id=STRATEGY_VERSION_ID,
        parameter_hash=parameter_hash,
        role=role,
        instrument=SPY,
        range_=VALIDATION_RANGE,
        access_source=access_source,
    )


def test_candidate_governance_is_exact_and_candidate_50_is_forbidden() -> None:
    protocol = _protocol()
    assert protocol.validation_candidate_set == (0, 25)
    assert protocol.selected_candidate.turnover_hysteresis_band_bps == 25
    assert protocol.selected_candidate.parameter_hash == SELECTED_PARAMETER_HASH
    assert protocol.selected_candidate.development_support_count == 3
    assert protocol.comparator.turnover_hysteresis_band_bps == 0
    assert protocol.comparator.parameter_hash == COMPARATOR_PARAMETER_HASH
    assert protocol.nonselected_candidate.turnover_hysteresis_band_bps == 50
    assert protocol.nonselected_candidate.parameter_hash == NONSELECTED_PARAMETER_HASH
    assert (
        protocol.nonselected_candidate.validation_status
        == "NOT_AUTHORIZED_FOR_VALIDATION"
    )
    assert protocol.candidate_expansion_prohibited is True
    assert protocol.candidate_50_rescue_prohibited is True


def test_future_matrix_is_exact_six_strategy_three_benchmark() -> None:
    protocol = _protocol()
    assert [
        (item.instrument.symbol, item.turnover_hysteresis_band_bps)
        for item in protocol.future_strategy_run_matrix
    ] == [
        ("SPY", 0),
        ("SPY", 25),
        ("QQQ", 0),
        ("QQQ", 25),
        ("IWM", 0),
        ("IWM", 25),
    ]
    assert len(protocol.future_benchmark_matrix) == 3
    assert 50 not in {
        item.turnover_hysteresis_band_bps
        for item in protocol.future_strategy_run_matrix
    }


def test_threshold_equality_initial_state_and_mapping_are_frozen() -> None:
    protocol = _protocol()
    assert protocol.comparator_upper_threshold == "visible_SMA5"
    assert protocol.comparator_lower_threshold == "visible_SMA5"
    assert protocol.candidate_upper_threshold.endswith('Decimal("1.0025")')
    assert protocol.candidate_lower_threshold.endswith('Decimal("0.9975")')
    assert protocol.off_rule == "CLOSE_STRICTLY_ABOVE_UPPER_TRANSITIONS_TO_ON"
    assert protocol.on_rule == "CLOSE_AT_OR_BELOW_LOWER_TRANSITIONS_TO_OFF"
    assert "UPPER_EQUALITY_STAYS_OFF" in protocol.equality_semantics
    assert "LOWER_EQUALITY_TRANSITIONS_OFF" in protocol.equality_semantics
    assert protocol.initial_regime_state == "OFF"
    assert protocol.warmup_state_advance is False
    assert (protocol.on_target_percent, protocol.off_target_percent) == (1, 0)


def test_no_cross_hypothesis_or_forbidden_state_dependency() -> None:
    protocol = _protocol()
    constraints = set(protocol.anti_combination_constraints)
    assert "signal_persistence=DISABLED" in constraints
    assert "holding_constraint=DISABLED" in constraints
    assert "exposure_control=DISABLED" in constraints
    assert "cooldown=DISABLED" in constraints
    assert "cost_dependency=NONE" in constraints
    assert "portfolio_state_dependency=NONE" in constraints
    assert protocol.previous_regime_state_only is True


@pytest.mark.parametrize(
    ("turnover", "cost", "expected"),
    [
        ("9", "4", "TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED"),
        ("10", "4", "TURNOVER_CONTROL_VALIDATION_CLAIM_NOT_SUPPORTED"),
        ("11", "4", "TURNOVER_CONTROL_VALIDATION_CLAIM_NOT_SUPPORTED"),
        ("9", "5", "TURNOVER_CONTROL_VALIDATION_CLAIM_NOT_SUPPORTED"),
        ("9", "6", "TURNOVER_CONTROL_VALIDATION_CLAIM_NOT_SUPPORTED"),
    ],
)
def test_strict_turnover_and_cost_are_both_required(
    turnover: str,
    cost: str,
    expected: str,
) -> None:
    assert (
        instrument_validation_decision(
            candidate=_facts(turnover=turnover, cost=cost),
            comparator=_facts(turnover="10", cost="5"),
        )
        == expected
    )


@pytest.mark.parametrize(
    ("supported", "expected"),
    [
        (3, "MECHANISM_CONFIRMED"),
        (2, "MECHANISM_CONFIRMED"),
        (1, "MECHANISM_NOT_CONFIRMED"),
        (0, "MECHANISM_NOT_CONFIRMED"),
    ],
)
def test_two_of_three_validation_rule(supported: int, expected: str) -> None:
    decisions = cast(
        tuple[InstrumentDecision, InstrumentDecision, InstrumentDecision],
        tuple(
            "TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED"
            if index < supported
            else "TURNOVER_CONTROL_VALIDATION_CLAIM_NOT_SUPPORTED"
            for index in range(3)
        ),
    )
    assert validation_outcome(decisions) == expected


def test_transition_increase_is_anomaly_and_blocks_outcome() -> None:
    decision = instrument_validation_decision(
        candidate=_facts(raw=12, turnover="9", cost="4"),
        comparator=_facts(raw=10, turnover="10", cost="5"),
    )
    assert decision == "MECHANISM_IMPLEMENTATION_ANOMALY"
    assert (
        validation_outcome(
            (
                "TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED",
                decision,
                "TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED",
            )
        )
        == "VALIDATION_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY"
    )


def test_transition_decomposition_is_mandatory() -> None:
    with pytest.raises(ValidationError, match="Directional transitions"):
        TurnoverValidationMechanismFacts(
            raw_regime_transition_count=10,
            off_to_on_transition_count=7,
            on_to_off_transition_count=2,
            turnover=Decimal("9"),
            execution_cost=Decimal("4"),
        )


def test_return_sharpe_and_benchmark_cannot_override_claim() -> None:
    failed = instrument_validation_decision(
        candidate=_facts(turnover="10", cost="4"),
        comparator=_facts(),
        candidate_return=Decimal("99"),
        candidate_sharpe=Decimal("99"),
        benchmark_return=Decimal("-99"),
    )
    passed = instrument_validation_decision(
        candidate=_facts(turnover="9", cost="4"),
        comparator=_facts(),
        candidate_return=Decimal("-99"),
        candidate_sharpe=Decimal("-99"),
        benchmark_return=Decimal("99"),
    )
    assert failed == "TURNOVER_CONTROL_VALIDATION_CLAIM_NOT_SUPPORTED"
    assert passed == "TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED"


def test_protocol_and_seal_hashes_are_deterministic() -> None:
    first = _protocol()
    second = _protocol()
    assert first == second
    assert (
        _seal(first).seal_hash
        == _seal(second, sealed_at=SEALED_AT + timedelta(days=1)).seal_hash
    )


def test_artifact_reload_tamper_conflict_and_binding(tmp_path: Path) -> None:
    protocol = _protocol()
    seal = _seal(protocol)
    store = TurnoverControlValidationProtocolStore(tmp_path)
    store.write_protocol(protocol)
    store.write_seal(protocol, seal)
    assert store.load_protocol() == protocol
    assert store.load_seal(protocol) == seal
    with pytest.raises(ResearchProtocolError, match="identity conflict"):
        store.write_protocol(
            protocol.model_copy(update={"code_provenance": "git:other"})
        )
    store.seal_path.write_text(
        store.seal_path.read_text().replace(
            "VALIDATION_PROTOCOL_SEALED_UNOPENED",
            "VALIDATION_PROTOCOL_TAMPERED",
        )
    )
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load_seal(protocol)


def test_pre_authorization_access_and_candidate_50_rescue_are_rejected() -> None:
    protocol = _protocol()
    seal = _seal(protocol)
    with pytest.raises(ResearchProtocolError, match="authorization"):
        _require(protocol=protocol, seal=seal, authorization=None)
    with pytest.raises(ResearchProtocolError, match="Candidate 50"):
        _require(
            protocol=protocol,
            seal=seal,
            authorization=None,
            parameter_hash=NONSELECTED_PARAMETER_HASH,
        )


def test_exact_future_authorization_contract_can_unlock_only_frozen_identity() -> None:
    protocol = _protocol()
    seal = _seal(protocol)
    authorization = _authorization(protocol, seal)
    _require(protocol=protocol, seal=seal, authorization=authorization)
    with pytest.raises(ResearchProtocolError, match="Provider"):
        _require(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            access_source="PROVIDER",
        )
    with pytest.raises(ResearchProtocolError, match="authorization"):
        _require(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            snapshot_hash="0" * 64,
        )


def test_m1_37_has_no_authorization_or_observation() -> None:
    protocol = _protocol()
    seal = _seal(protocol)
    assert protocol.authorization_issued is False
    assert protocol.validation_performance_access == 0
    assert protocol.validation_observation_count == 0
    assert protocol.current_strategy_runs == 0
    assert protocol.current_benchmark_runs == 0
    assert seal.authorization_state == "NOT_ISSUED"
    assert seal.first_validation_performance_bar_consumed is False


def test_creation_makes_no_provider_call(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden_socket(*args: object, **kwargs: object) -> None:
        raise AssertionError((args, kwargs))

    monkeypatch.setattr(socket, "create_connection", forbidden_socket)
    protocol = _protocol()
    assert protocol.provider_calls == 0
    assert protocol.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"


def test_freeze_script_has_no_bar_provider_or_backtest_access() -> None:
    source = (
        Path(__file__).parents[3] / "scripts" / "freeze_turnover_control_validation.py"
    ).read_text()
    forbidden = (
        "SnapshotDataProvider",
        "BacktestService",
        "execute_strategy_version",
        "PerformanceAnalyzer",
        "pyarrow",
        "read_parquet",
    )
    assert all(term not in source for term in forbidden)


def test_access_guard_has_no_generic_bypass() -> None:
    parameters = inspect.signature(
        TurnoverControlValidationAccessGuard.require_strategy_access
    ).parameters
    assert "authorization" in parameters
    assert "allow_validation" not in parameters
