"""Synthetic M1-26 Protocol, Seal, decision and access-guard tests."""

from __future__ import annotations

import inspect
import socket
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holding_constraint_development_protocol import ProtocolRange
from quantos.research.holding_constraint_validation_artifacts import (
    HoldingConstraintValidationProtocolStore,
)
from quantos.research.holding_constraint_validation_models import (
    CANDIDATE_3_PARAMETER_HASH,
    COMPARATOR_PARAMETER_HASH,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    HOLDING_CONSTRAINT_VALIDATION_PROTOCOL_VERSION,
    SELECTED_PARAMETER_HASH,
    STRATEGY_VERSION_ID,
    VALIDATION_SNAPSHOT_HASH,
    HoldingConstraintValidationAccessGuard,
    HoldingConstraintValidationExecutionAuthorization,
    HoldingConstraintValidationProtocol,
    HoldingConstraintValidationSeal,
    ValidationInstrument,
    ValidationMechanismFacts,
    instrument_validation_decision,
    validation_mechanism_decision,
)

SEALED_AT = datetime(2026, 9, 14, 9, 0, tzinfo=timezone.utc)
AUTHORIZED_AT = SEALED_AT + timedelta(minutes=1)
VALIDATION_RANGE = ProtocolRange(start=date(2018, 1, 1), end_exclusive=date(2022, 1, 1))
SPY = ValidationInstrument(symbol="SPY", exchange="ARCX")


def _protocol() -> HoldingConstraintValidationProtocol:
    return HoldingConstraintValidationProtocol.create(code_provenance="git:test")


def _seal(
    protocol: HoldingConstraintValidationProtocol | None = None,
) -> HoldingConstraintValidationSeal:
    return HoldingConstraintValidationSeal.create(
        protocol or _protocol(), sealed_at=SEALED_AT
    )


def _authorization(
    protocol: HoldingConstraintValidationProtocol | None = None,
    seal: HoldingConstraintValidationSeal | None = None,
) -> HoldingConstraintValidationExecutionAuthorization:
    frozen = protocol or _protocol()
    frozen_seal = seal or _seal(frozen)
    return HoldingConstraintValidationExecutionAuthorization.create(
        frozen,
        frozen_seal,
        created_at=AUTHORIZED_AT,
        code_provenance="git:test",
    )


def _require(
    *,
    protocol: HoldingConstraintValidationProtocol | None = None,
    seal: HoldingConstraintValidationSeal | None = None,
    authorization: HoldingConstraintValidationExecutionAuthorization | None = None,
    snapshot_hash: str = VALIDATION_SNAPSHOT_HASH,
    strategy_version_id: UUID = STRATEGY_VERSION_ID,
    parameter_hash: str = SELECTED_PARAMETER_HASH,
    role: str = "SELECTED_VALIDATION_CANDIDATE",
    instrument: ValidationInstrument = SPY,
    range_: ProtocolRange = VALIDATION_RANGE,
    access_source: str = "SNAPSHOT_ONLY",
) -> None:
    frozen = protocol or _protocol()
    HoldingConstraintValidationAccessGuard.require_access(
        protocol=frozen,
        seal=seal,
        authorization=authorization,
        snapshot_hash=snapshot_hash,
        strategy_version_id=strategy_version_id,
        parameter_hash=parameter_hash,
        role=role,
        instrument=instrument,
        range_=range_,
        access_source=access_source,
    )


def _facts(
    *,
    short_count: int = 10,
    ratio: str = "0.2",
    average_hold: str = "6",
    turnover: str = "10",
    cost: str = "5",
    raw: int = 20,
) -> ValidationMechanismFacts:
    return ValidationMechanismFacts(
        short_cycle_count=short_count,
        short_cycle_ratio=Decimal(ratio),
        average_holding_duration=Decimal(average_hold),
        turnover=Decimal(turnover),
        execution_cost=Decimal(cost),
        raw_regime_transition_count=raw,
    )


def test_selected_candidate_is_exactly_two() -> None:
    protocol = _protocol()
    assert protocol.selected_candidate.minimum_holding_bars == 2
    assert protocol.selected_candidate.parameter_hash == SELECTED_PARAMETER_HASH
    assert protocol.selected_candidate.role == "SELECTED_VALIDATION_CANDIDATE"


def test_comparator_is_exactly_zero_and_not_a_candidate() -> None:
    protocol = _protocol()
    assert protocol.comparator.minimum_holding_bars == 0
    assert protocol.comparator.parameter_hash == COMPARATOR_PARAMETER_HASH
    assert protocol.comparator.role == "FIXED_BASELINE_COMPARATOR"


def test_candidate_three_is_prohibited() -> None:
    protocol = _protocol()
    assert protocol.candidate_3.minimum_holding_bars == 3
    assert protocol.candidate_3.parameter_hash == CANDIDATE_3_PARAMETER_HASH
    assert protocol.candidate_3.role == "NOT_AUTHORIZED_FOR_VALIDATION"


def test_future_matrix_is_selected_three_comparator_three_benchmark_three() -> None:
    protocol = _protocol()
    assert [
        item.minimum_holding_bars for item in protocol.future_strategy_run_matrix
    ] == [
        2,
        2,
        2,
        0,
        0,
        0,
    ]
    assert len(protocol.future_benchmark_instruments) == 3
    assert protocol.validation_selected_runs == 0
    assert protocol.validation_comparator_runs == 0
    assert protocol.validation_benchmark_runs == 0


def test_exact_validation_snapshot_is_required() -> None:
    protocol = _protocol()
    seal = _seal(protocol)
    _require(
        protocol=protocol,
        seal=seal,
        authorization=_authorization(protocol, seal),
    )


def test_wrong_snapshot_is_rejected() -> None:
    protocol = _protocol()
    seal = _seal(protocol)
    with pytest.raises(ResearchProtocolError, match="authorization"):
        _require(
            protocol=protocol,
            seal=seal,
            authorization=_authorization(protocol, seal),
            snapshot_hash="0" * 64,
        )


def test_exact_strategy_version_is_required() -> None:
    protocol = _protocol()
    seal = _seal(protocol)
    with pytest.raises(ResearchProtocolError, match="authorization"):
        _require(
            protocol=protocol,
            seal=seal,
            authorization=_authorization(protocol, seal),
            strategy_version_id=STRATEGY_VERSION_ID.__class__(int=0),
        )


def test_counter_semantics_and_off_by_one_are_frozen() -> None:
    counter = _protocol().counter_semantics
    assert counter.entry_execution_bar_counts is False
    assert counter.warmup_bars_count is False
    assert counter.starts_on.endswith("AFTER_ENTRY_EXECUTION_COMPLETES")
    assert _protocol().exit_gate.endswith("COUNTER_GTE_2")


def test_raw_transition_mismatch_is_anomaly() -> None:
    assert (
        instrument_validation_decision(
            selected=_facts(raw=19), comparator=_facts(raw=20)
        )
        == "MECHANISM_IMPLEMENTATION_ANOMALY"
    )


def test_average_holding_decrease_is_anomaly() -> None:
    assert (
        instrument_validation_decision(
            selected=_facts(average_hold="5"),
            comparator=_facts(average_hold="6"),
        )
        == "MECHANISM_IMPLEMENTATION_ANOMALY"
    )


@pytest.mark.parametrize(
    ("decisions", "expected"),
    [
        (
            (
                "VALIDATION_MECHANISM_DIRECTION_SUPPORTED",
                "VALIDATION_MECHANISM_DIRECTION_SUPPORTED",
                "VALIDATION_MECHANISM_DIRECTION_SUPPORTED",
            ),
            "MECHANISM_CONFIRMED",
        ),
        (
            (
                "VALIDATION_MECHANISM_DIRECTION_SUPPORTED",
                "VALIDATION_MECHANISM_DIRECTION_SUPPORTED",
                "VALIDATION_MECHANISM_DIRECTION_NOT_SUPPORTED",
            ),
            "MECHANISM_CONFIRMED",
        ),
        (
            (
                "VALIDATION_MECHANISM_DIRECTION_SUPPORTED",
                "VALIDATION_MECHANISM_DIRECTION_NOT_SUPPORTED",
                "VALIDATION_MECHANISM_DIRECTION_NOT_SUPPORTED",
            ),
            "MECHANISM_NOT_CONFIRMED",
        ),
    ],
)
def test_cross_instrument_rule(decisions: tuple[str, str, str], expected: str) -> None:
    assert validation_mechanism_decision(decisions) == expected


def test_any_implementation_anomaly_blocks_decision() -> None:
    assert (
        validation_mechanism_decision(
            (
                "VALIDATION_MECHANISM_DIRECTION_SUPPORTED",
                "MECHANISM_IMPLEMENTATION_ANOMALY",
                "VALIDATION_MECHANISM_DIRECTION_SUPPORTED",
            )
        )
        == "VALIDATION_BLOCKED_BY_IMPLEMENTATION_ANOMALY"
    )


def test_equality_is_allowed_for_all_mechanism_criteria() -> None:
    facts = _facts()
    assert (
        instrument_validation_decision(selected=facts, comparator=facts)
        == "VALIDATION_MECHANISM_DIRECTION_SUPPORTED"
    )


def test_economic_outperformance_cannot_rescue_failure() -> None:
    decision = instrument_validation_decision(
        selected=_facts(cost="6"), comparator=_facts(cost="5")
    )
    hypothetical_return = Decimal("9")
    assert hypothetical_return > 0
    assert decision == "VALIDATION_MECHANISM_DIRECTION_NOT_SUPPORTED"


def test_economic_underperformance_cannot_negate_confirmation() -> None:
    decision = instrument_validation_decision(
        selected=_facts(cost="4"), comparator=_facts(cost="5")
    )
    hypothetical_return = Decimal("-0.9")
    assert hypothetical_return < 0
    assert decision == "VALIDATION_MECHANISM_DIRECTION_SUPPORTED"


def test_candidate_three_rescue_is_rejected() -> None:
    protocol = _protocol()
    seal = _seal(protocol)
    with pytest.raises(ResearchProtocolError, match="Candidate 3"):
        _require(
            protocol=protocol,
            seal=seal,
            authorization=_authorization(protocol, seal),
            parameter_hash=CANDIDATE_3_PARAMETER_HASH,
        )


def test_signal_persistence_combination_is_rejected_by_protocol() -> None:
    protocol = _protocol()
    assert "SIGNAL_PERSISTENCE" in protocol.anti_combination_rule
    assert "confirmation_bars" not in str(protocol.model_dump(mode="json"))


def test_pre_seal_access_is_rejected() -> None:
    with pytest.raises(ResearchProtocolError, match="Seal"):
        _require(seal=None, authorization=None)


def test_post_seal_without_authorization_is_rejected() -> None:
    with pytest.raises(ResearchProtocolError, match="authorization"):
        _require(seal=_seal(), authorization=None)


def test_wrong_protocol_is_rejected() -> None:
    protocol = _protocol().model_copy(update={"protocol_hash": "0" * 64})
    seal = _seal(_protocol())
    authorization = _authorization(_protocol(), seal)
    with pytest.raises(ResearchProtocolError, match="authorization"):
        _require(protocol=protocol, seal=seal, authorization=authorization)


def test_wrong_seal_is_rejected() -> None:
    protocol = _protocol()
    seal = _seal(protocol).model_copy(update={"seal_hash": "0" * 64})
    with pytest.raises(ResearchProtocolError, match="authorization"):
        _require(
            protocol=protocol,
            seal=seal,
            authorization=_authorization(protocol, _seal(protocol)),
        )


def test_wrong_parameter_is_rejected() -> None:
    protocol = _protocol()
    seal = _seal(protocol)
    with pytest.raises(ResearchProtocolError, match="parameter"):
        _require(
            protocol=protocol,
            seal=seal,
            authorization=_authorization(protocol, seal),
            parameter_hash="0" * 64,
        )


def test_no_generic_validation_bypass_exists() -> None:
    parameters = inspect.signature(
        HoldingConstraintValidationAccessGuard.require_access
    ).parameters
    assert "allow_validation" not in parameters
    assert "authorization" in parameters


def test_protocol_creation_makes_no_provider_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden_socket(*args: object, **kwargs: object) -> None:
        raise AssertionError("Network access is prohibited in M1-26.")

    monkeypatch.setattr(socket, "socket", forbidden_socket)
    assert _protocol().provider_calls == 0


def test_2027_remains_untouched() -> None:
    protocol = _protocol()
    assert protocol.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert protocol.year_2027_metadata_count == 0


def test_protocol_is_deterministic_and_has_no_ephemeral_identity() -> None:
    first = _protocol()
    second = _protocol()
    assert first.protocol_hash == second.protocol_hash
    assert first.protocol_id == second.protocol_id
    document = first.model_dump(mode="json")
    assert first.protocol_version == HOLDING_CONSTRAINT_VALIDATION_PROTOCOL_VERSION
    assert "created_at" not in document
    assert "operator" not in document
    assert "run_id" not in str(document)


def test_seal_hash_is_deterministic_across_seal_times() -> None:
    protocol = _protocol()
    first = HoldingConstraintValidationSeal.create(protocol, sealed_at=SEALED_AT)
    second = HoldingConstraintValidationSeal.create(
        protocol, sealed_at=SEALED_AT + timedelta(hours=1)
    )
    assert first.sealed_at != second.sealed_at
    assert first.seal_hash == second.seal_hash


def test_artifact_reload_and_tamper_detection(tmp_path: Path) -> None:
    protocol = _protocol()
    seal = _seal(protocol)
    store = HoldingConstraintValidationProtocolStore(tmp_path)
    store.write_protocol(protocol)
    store.write_seal(seal)
    assert store.load_protocol() == protocol
    assert store.load_seal() == seal
    store.protocol_path.write_text(
        store.protocol_path.read_text().replace(
            '"minimum_holding_bars": 2', '"minimum_holding_bars": 3', 1
        )
    )
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load_protocol()


def test_seal_cannot_be_written_before_protocol(tmp_path: Path) -> None:
    with pytest.raises(ResearchProtocolError, match="durable"):
        HoldingConstraintValidationProtocolStore(tmp_path).write_seal(_seal())


def test_authority_hashes_and_zero_side_effect_contract_are_frozen() -> None:
    protocol = _protocol()
    assert protocol.development_protocol_hash == DEVELOPMENT_PROTOCOL_HASH
    assert protocol.development_evaluation_hash == DEVELOPMENT_EVALUATION_HASH
    assert (
        protocol.development_runs,
        protocol.validation_selected_runs,
        protocol.validation_comparator_runs,
        protocol.validation_benchmark_runs,
        protocol.provider_calls,
    ) == (0, 0, 0, 0, 0)
    assert protocol.executable is False


def test_protocol_tampering_is_rejected() -> None:
    protocol = _protocol()
    with pytest.raises(ValidationError):
        HoldingConstraintValidationProtocol.model_validate(
            {**protocol.model_dump(), "development_evaluation_hash": "0" * 64}
        )
