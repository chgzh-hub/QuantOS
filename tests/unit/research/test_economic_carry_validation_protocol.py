"""Synthetic M1-44 Protocol, Seal, decision, and access safety tests."""

from __future__ import annotations

import inspect
import socket
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import cast

import pytest

from quantos.research.economic_carry_development_protocol import ProtocolRange
from quantos.research.economic_carry_validation_artifacts import (
    EconomicCarryValidationProtocolStore,
)
from quantos.research.economic_carry_validation_models import (
    COMPARATOR_PARAMETER_HASH,
    FORBIDDEN_PARAMETER_HASH,
    SELECTED_PARAMETER_HASH,
    STRATEGY_VERSION_ID,
    VALIDATION_SNAPSHOT_HASH,
    VALIDATION_SNAPSHOT_ID,
    EconomicCarryValidationAccessGuard,
    EconomicCarryValidationExecutionAuthorization,
    EconomicCarryValidationFacts,
    EconomicCarryValidationProtocol,
    EconomicCarryValidationSeal,
    InstrumentDecision,
    ValidationInstrument,
    instrument_validation_decision,
    validation_outcome,
)
from quantos.research.exceptions import ResearchProtocolError

SEALED_AT = datetime(2026, 9, 23, 12, 0, tzinfo=timezone.utc)
AUTHORIZED_AT = SEALED_AT + timedelta(minutes=1)
VALIDATION_RANGE = ProtocolRange(start=date(2018, 1, 1), end_exclusive=date(2022, 1, 1))
SPY = ValidationInstrument(symbol="SPY", exchange="ARCX")


def _protocol() -> EconomicCarryValidationProtocol:
    return EconomicCarryValidationProtocol.create(code_provenance="git:test")


def _seal(
    protocol: EconomicCarryValidationProtocol | None = None,
    *,
    sealed_at: datetime = SEALED_AT,
) -> EconomicCarryValidationSeal:
    return EconomicCarryValidationSeal.create(
        protocol or _protocol(),
        sealed_at=sealed_at,
    )


def _authorization(
    protocol: EconomicCarryValidationProtocol | None = None,
    seal: EconomicCarryValidationSeal | None = None,
) -> EconomicCarryValidationExecutionAuthorization:
    frozen = protocol or _protocol()
    frozen_seal = seal or _seal(frozen)
    return EconomicCarryValidationExecutionAuthorization.create(
        frozen,
        frozen_seal,
        issued_at=AUTHORIZED_AT,
        expected_git_commit="9d2cc39c07095d84ee85e9ee88b087d166302603",
        expected_code_hash="1" * 64,
    )


def _facts(
    *,
    transitions: int = 10,
    invested: int = 100,
    events: int = 5,
) -> EconomicCarryValidationFacts:
    return EconomicCarryValidationFacts(
        executed_state_transition_count=transitions,
        continuous_invested_bar_count=invested,
        dividend_entitlement_event_count=events,
    )


def _require(
    *,
    protocol: EconomicCarryValidationProtocol | None = None,
    seal: EconomicCarryValidationSeal | None = None,
    authorization: EconomicCarryValidationExecutionAuthorization | None = None,
    snapshot_hash: str = VALIDATION_SNAPSHOT_HASH,
    parameter_hash: str = SELECTED_PARAMETER_HASH,
    role: str = "DEVELOPMENT_SELECTED_VALIDATION_CANDIDATE",
    access_source: str = "SNAPSHOT_ONLY",
) -> None:
    frozen = protocol or _protocol()
    EconomicCarryValidationAccessGuard.require_strategy_access(
        protocol=frozen,
        seal=seal,
        authorization=authorization,
        snapshot_id=VALIDATION_SNAPSHOT_ID,
        snapshot_hash=snapshot_hash,
        strategy_version_id=STRATEGY_VERSION_ID,
        parameter_hash=parameter_hash,
        role=role,
        instrument=SPY,
        range_=VALIDATION_RANGE,
        access_source=access_source,
    )


def test_candidate_governance_is_exact_and_candidate_2_is_forbidden() -> None:
    protocol = _protocol()
    assert protocol.validation_candidate_set == (0, 1)
    assert protocol.comparator.exit_continuity_grace_bars == 0
    assert protocol.comparator.parameter_hash == COMPARATOR_PARAMETER_HASH
    assert protocol.selected_candidate.exit_continuity_grace_bars == 1
    assert protocol.selected_candidate.parameter_hash == SELECTED_PARAMETER_HASH
    assert protocol.selected_candidate.development_support_count == 3
    assert protocol.forbidden_candidate.exit_continuity_grace_bars == 2
    assert protocol.forbidden_candidate.parameter_hash == FORBIDDEN_PARAMETER_HASH
    assert (
        protocol.forbidden_candidate.validation_status
        == "NOT_AUTHORIZED_FOR_VALIDATION"
    )
    assert protocol.candidate_2_rescue_prohibited is True
    assert protocol.candidate_expansion_prohibited is True


def test_future_matrix_is_exact_six_strategy_zero_benchmark() -> None:
    protocol = _protocol()
    assert [
        (item.instrument.symbol, item.exit_continuity_grace_bars)
        for item in protocol.future_strategy_run_matrix
    ] == [
        ("SPY", 0),
        ("SPY", 1),
        ("QQQ", 0),
        ("QQQ", 1),
        ("IWM", 0),
        ("IWM", 1),
    ]
    assert protocol.future_benchmark_runs == 0
    assert 2 not in {
        item.exit_continuity_grace_bars
        for item in protocol.future_strategy_run_matrix
    }


def test_grace_semantics_and_immediate_entry_are_frozen() -> None:
    protocol = _protocol()
    assert protocol.mechanism_type == "EXIT_ONLY_CONTINUITY_GRACE"
    assert protocol.entry_rule == "OFF_AND_RAW_ON_TRANSITIONS_IMMEDIATELY_TO_ON"
    assert protocol.on_raw_on_rule == "RESET_COUNT_TO_ZERO_AND_REMAIN_ON"
    assert (
        protocol.on_raw_off_rule
        == "INCREMENT_COUNT_THEN_OFF_IFF_COUNT_STRICTLY_EXCEEDS_GRACE"
    )
    assert protocol.allowed_state == ("ON_OFF", "consecutive_raw_off_count")
    assert protocol.baseline_guard.endswith("SIMPLE_TREND_FILTER_BASELINE")


def test_no_position_age_or_h1_to_h4_combination() -> None:
    constraints = set(_protocol().anti_combination_constraints)
    assert "position_age_dependency=NONE" in constraints
    assert "entry_timestamp_dependency=NONE" in constraints
    assert "signal_persistence=DISABLED" in constraints
    assert "holding_constraint=DISABLED" in constraints
    assert "exposure_control=DISABLED" in constraints
    assert "turnover_control=DISABLED" in constraints


def test_corporate_action_runtime_and_accounting_boundary_are_exact() -> None:
    protocol = _protocol()
    assert protocol.corporate_action_runtime_blind is True
    assert protocol.accounting_sequence == (
        "market_data",
        "strategy_path",
        "execution",
        "frozen_position_history",
        "corporate_action_accounting_v1",
        "entitlement_metrics",
    )
    assert "ex_date" in protocol.forbidden_corporate_action_inputs
    assert protocol.corporate_action_source == "tiingo:eod:v1"
    assert protocol.corporate_action_accounting == "Corporate Action Accounting v1"


@pytest.mark.parametrize(
    ("events", "expected"),
    [
        (6, "ECONOMIC_CARRY_VALIDATION_CLAIM_SUPPORTED"),
        (5, "ECONOMIC_CARRY_VALIDATION_CLAIM_NOT_SUPPORTED"),
        (4, "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"),
    ],
)
def test_strict_entitlement_decision(
    events: int,
    expected: InstrumentDecision,
) -> None:
    assert (
        instrument_validation_decision(
            candidate=_facts(events=events),
            comparator=_facts(events=5),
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
            "ECONOMIC_CARRY_VALIDATION_CLAIM_SUPPORTED"
            if index < supported
            else "ECONOMIC_CARRY_VALIDATION_CLAIM_NOT_SUPPORTED"
            for index in range(3)
        ),
    )
    assert validation_outcome(decisions) == expected


@pytest.mark.parametrize(
    "candidate",
    [
        _facts(transitions=11, invested=100, events=6),
        _facts(transitions=10, invested=99, events=6),
    ],
)
def test_mechanism_sanity_anomaly_blocks_outcome(
    candidate: EconomicCarryValidationFacts,
) -> None:
    decision = instrument_validation_decision(
        candidate=candidate,
        comparator=_facts(),
    )
    assert decision == "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"
    assert (
        validation_outcome(
            (
                "ECONOMIC_CARRY_VALIDATION_CLAIM_SUPPORTED",
                decision,
                "ECONOMIC_CARRY_VALIDATION_CLAIM_SUPPORTED",
            )
        )
        == "VALIDATION_BLOCKED_BY_MECHANISM_OR_ACCOUNTING_ANOMALY"
    )


def test_ca_blindness_and_identity_failure_are_anomalies() -> None:
    assert (
        instrument_validation_decision(
            candidate=_facts(events=6),
            comparator=_facts(),
            runtime_corporate_action_blind=False,
        )
        == "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"
    )
    assert (
        instrument_validation_decision(
            candidate=_facts(events=6),
            comparator=_facts(),
            accounting_identity_consistent=False,
        )
        == "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"
    )


def test_dividend_income_return_and_sharpe_cannot_override() -> None:
    failed = instrument_validation_decision(
        candidate=_facts(events=5),
        comparator=_facts(events=5),
        dividend_income=Decimal("999"),
        total_return=Decimal("99"),
        sharpe_ratio=Decimal("99"),
    )
    passed = instrument_validation_decision(
        candidate=_facts(events=6),
        comparator=_facts(events=5),
        dividend_income=Decimal("0"),
        total_return=Decimal("-99"),
        sharpe_ratio=Decimal("-99"),
    )
    assert failed == "ECONOMIC_CARRY_VALIDATION_CLAIM_NOT_SUPPORTED"
    assert passed == "ECONOMIC_CARRY_VALIDATION_CLAIM_SUPPORTED"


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
    store = EconomicCarryValidationProtocolStore(tmp_path)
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


def test_pre_authorization_access_and_candidate_2_rescue_are_rejected() -> None:
    protocol = _protocol()
    seal = _seal(protocol)
    with pytest.raises(ResearchProtocolError, match="authorization"):
        _require(protocol=protocol, seal=seal, authorization=None)
    with pytest.raises(ResearchProtocolError, match="Candidate 2"):
        _require(
            protocol=protocol,
            seal=seal,
            authorization=None,
            parameter_hash=FORBIDDEN_PARAMETER_HASH,
        )


def test_future_authorization_unlocks_only_exact_frozen_identity() -> None:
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


def test_m1_44_has_no_authorization_or_observation() -> None:
    protocol = _protocol()
    seal = _seal(protocol)
    assert protocol.authorization_issued is False
    assert protocol.validation_performance_access == 0
    assert protocol.validation_accounting_runs == 0
    assert protocol.validation_entitlement_metrics == 0
    assert protocol.validation_observation_count == 0
    assert protocol.current_strategy_runs == 0
    assert protocol.current_benchmark_runs == 0
    assert protocol.backtest_delta == 0
    assert protocol.metrics_delta == 0
    assert seal.authorization_state == "NOT_ISSUED"
    assert seal.first_validation_performance_bar_consumed is False


def test_creation_makes_no_provider_call(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden_socket(*args: object, **kwargs: object) -> None:
        raise AssertionError((args, kwargs))

    monkeypatch.setattr(socket, "create_connection", forbidden_socket)
    protocol = _protocol()
    assert protocol.provider_calls == 0
    assert protocol.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert protocol.year_2027_metadata_count == 0


def test_freeze_script_has_no_validation_data_or_backtest_execution_access() -> None:
    source = (
        Path(__file__).parents[3] / "scripts" / "freeze_economic_carry_validation.py"
    ).read_text()
    forbidden = (
        "SnapshotDataProvider",
        "BacktestService",
        "execute_strategy_version",
        "load_bars",
        "load_actions",
        "Tiingo",
        "AlphaVantage",
    )
    assert not any(item in source for item in forbidden)
    assert "QUANTOS_TIINGO_API_TOKEN" in source
    assert "QUANTOS_ALPHA_VANTAGE_API_KEY" in source


def test_future_authorization_contract_is_not_instantiated_by_freeze_script() -> None:
    import scripts.freeze_economic_carry_validation as freeze_script

    source = inspect.getsource(freeze_script)
    assert "EconomicCarryValidationExecutionAuthorization" not in source
