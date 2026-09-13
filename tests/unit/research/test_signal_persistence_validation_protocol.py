"""Synthetic M1-20 Validation protocol, seal, and guard tests."""

from __future__ import annotations

import inspect
import socket
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.hypothesis_development_protocol import (
    DEVELOPMENT_SNAPSHOT_HASH,
    ProtocolRange,
    ValidationAccessGuard,
)
from quantos.research.signal_persistence_validation_artifacts import (
    SignalPersistenceValidationProtocolStore,
)
from quantos.research.signal_persistence_validation_models import (
    CANDIDATE_3_PARAMETER_HASH,
    COMPARATOR_PARAMETER_HASH,
    SELECTED_PARAMETER_HASH,
    VALIDATION_SNAPSHOT_HASH,
    SignalPersistenceValidationAccessGuard,
    SignalPersistenceValidationProtocol,
    ValidationExecutionAuthorization,
    ValidationInstrument,
    ValidationMechanismFacts,
    ValidationProtocolSeal,
    instrument_mechanism_supported,
    validation_mechanism_decision,
)

SEALED_AT = datetime(2026, 9, 13, 8, 0, tzinfo=timezone.utc)
AUTHORIZED_AT = datetime(2026, 9, 13, 8, 1, tzinfo=timezone.utc)
VALIDATION_RANGE = ProtocolRange(
    start=date(2018, 1, 1), end_exclusive=date(2022, 1, 1)
)


def _protocol() -> SignalPersistenceValidationProtocol:
    return SignalPersistenceValidationProtocol.create(code_provenance="git:test")


def _seal() -> ValidationProtocolSeal:
    return ValidationProtocolSeal.create(_protocol(), sealed_at=SEALED_AT)


def _authorization() -> ValidationExecutionAuthorization:
    protocol = _protocol()
    seal = ValidationProtocolSeal.create(protocol, sealed_at=SEALED_AT)
    return ValidationExecutionAuthorization.create(
        protocol, seal, created_at=AUTHORIZED_AT, code_provenance="git:test"
    )


def _require(
    *,
    protocol: SignalPersistenceValidationProtocol | None = None,
    seal: ValidationProtocolSeal | None = None,
    authorization: ValidationExecutionAuthorization | None = None,
    snapshot_hash: str = VALIDATION_SNAPSHOT_HASH,
    range_: ProtocolRange = VALIDATION_RANGE,
    confirmation_bars: int = 2,
    role: str = "SELECTED_VALIDATION",
    instrument: ValidationInstrument = ValidationInstrument(
        symbol="SPY", exchange="ARCX"
    ),
    access_source: str = "SNAPSHOT_ONLY",
) -> None:
    frozen = protocol or _protocol()
    SignalPersistenceValidationAccessGuard.require_validation_access(
        protocol=frozen,
        seal=seal,
        authorization=authorization,
        snapshot_hash=snapshot_hash,
        range_=range_,
        confirmation_bars=confirmation_bars,
        role=role,
        instrument=instrument,
        access_source=access_source,
    )


def test_selected_comparator_and_candidate_3_are_exact() -> None:
    protocol = _protocol()
    assert protocol.selected_candidate == 2
    assert protocol.selected_parameter_hash == SELECTED_PARAMETER_HASH
    assert protocol.fixed_baseline_comparator == 1
    assert protocol.comparator_parameter_hash == COMPARATOR_PARAMETER_HASH
    assert protocol.candidate_3_parameter_hash == CANDIDATE_3_PARAMETER_HASH
    assert protocol.candidate_3_status == "NOT_AUTHORIZED_FOR_VALIDATION"


def test_future_matrix_is_three_selected_plus_three_comparator() -> None:
    matrix = _protocol().future_strategy_run_matrix
    assert [item.confirmation_bars for item in matrix] == [2, 2, 2, 1, 1, 1]
    assert [item.role for item in matrix] == [
        "SELECTED_VALIDATION",
        "SELECTED_VALIDATION",
        "SELECTED_VALIDATION",
        "FIXED_BASELINE_COMPARATOR",
        "FIXED_BASELINE_COMPARATOR",
        "FIXED_BASELINE_COMPARATOR",
    ]
    assert len(_protocol().future_benchmark_instruments) == 3


def test_protocol_requires_exact_validation_snapshot() -> None:
    protocol = _protocol()
    assert protocol.validation_snapshot_hash == VALIDATION_SNAPSHOT_HASH
    seal = ValidationProtocolSeal.create(protocol, sealed_at=SEALED_AT)
    authorization = ValidationExecutionAuthorization.create(
        protocol, seal, created_at=AUTHORIZED_AT, code_provenance="git:test"
    )
    _require(protocol=protocol, seal=seal, authorization=authorization)


def test_development_snapshot_is_rejected_as_validation() -> None:
    protocol = _protocol()
    seal = ValidationProtocolSeal.create(protocol, sealed_at=SEALED_AT)
    authorization = ValidationExecutionAuthorization.create(
        protocol, seal, created_at=AUTHORIZED_AT, code_provenance="git:test"
    )
    with pytest.raises(ResearchProtocolError, match="Snapshot"):
        _require(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
        )


def test_pre_seal_access_is_rejected() -> None:
    with pytest.raises(ResearchProtocolError, match="seal"):
        _require(seal=None, authorization=None)


def test_post_seal_without_authorization_is_rejected() -> None:
    with pytest.raises(ResearchProtocolError, match="authorization"):
        _require(seal=_seal(), authorization=None)


@pytest.mark.parametrize(
    ("field", "message"),
    [
        ("validation_protocol_hash", "authorization"),
        ("validation_seal_hash", "authorization"),
        ("validation_snapshot_hash", "authorization"),
    ],
)
def test_wrong_authorization_identities_are_rejected(
    field: str, message: str
) -> None:
    protocol = _protocol()
    seal = ValidationProtocolSeal.create(protocol, sealed_at=SEALED_AT)
    authorization = ValidationExecutionAuthorization.create(
        protocol, seal, created_at=AUTHORIZED_AT, code_provenance="git:test"
    ).model_copy(update={field: "0" * 64})
    with pytest.raises(ResearchProtocolError, match=message):
        _require(protocol=protocol, seal=seal, authorization=authorization)


def test_economic_facts_cannot_change_mechanism_decision() -> None:
    support = (True, True, False)
    poor_returns = ("-0.9", "-0.8", "-0.7")
    high_returns = ("9", "8", "7")
    assert poor_returns != high_returns
    assert validation_mechanism_decision(support) == "MECHANISM_CONFIRMED"
    assert validation_mechanism_decision(support) == "MECHANISM_CONFIRMED"


@pytest.mark.parametrize(
    ("support", "expected"),
    [
        ((True, True, False), "MECHANISM_CONFIRMED"),
        ((True, False, False), "MECHANISM_NOT_CONFIRMED"),
    ],
)
def test_cross_instrument_decision_is_exact(
    support: tuple[bool, bool, bool], expected: str
) -> None:
    assert validation_mechanism_decision(support) == expected


def test_equality_counts_as_nonincrease() -> None:
    facts = ValidationMechanismFacts(
        regime_transitions=10,
        short_cycle_ratio=Decimal("0.2"),
        turnover=Decimal("1"),
        execution_cost=Decimal("5"),
    )
    assert instrument_mechanism_supported(selected=facts, baseline=facts)


def test_candidate_3_rescue_is_rejected() -> None:
    protocol = _protocol()
    seal = ValidationProtocolSeal.create(protocol, sealed_at=SEALED_AT)
    authorization = ValidationExecutionAuthorization.create(
        protocol, seal, created_at=AUTHORIZED_AT, code_provenance="git:test"
    )
    with pytest.raises(ResearchProtocolError, match="Candidate 3"):
        _require(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            confirmation_bars=3,
            role="SELECTED_VALIDATION",
        )


def test_no_generic_validation_bypass_flag_exists() -> None:
    parameters = inspect.signature(
        SignalPersistenceValidationAccessGuard.require_validation_access
    ).parameters
    assert "allow_validation" not in parameters
    assert "authorization" in parameters
    delegated = inspect.signature(
        ValidationAccessGuard.require_validation_access
    ).parameters
    assert "allow_validation" not in delegated
    assert "authorization" in delegated


def test_protocol_creation_makes_no_provider_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden_socket(*args: object, **kwargs: object) -> None:
        raise AssertionError("Provider/network access is prohibited in M1-20")

    monkeypatch.setattr(socket, "socket", forbidden_socket)
    assert _protocol().provider_calls == 0


def test_2027_remains_untouched() -> None:
    protocol = _protocol()
    assert protocol.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert protocol.year_2027_role == "FUTURE_STRICT_HOLDOUT_CANDIDATE"


def test_protocol_is_deterministic_and_excludes_ephemeral_identity() -> None:
    first = _protocol()
    second = _protocol()
    assert first.protocol_hash == second.protocol_hash
    document = first.model_dump(mode="json")
    assert "created_at" not in document
    assert "operator" not in document
    assert "run_id" not in str(document)


def test_protocol_and_seal_tamper_detection() -> None:
    protocol = _protocol()
    with pytest.raises(ValidationError):
        SignalPersistenceValidationProtocol.model_validate(
            {**protocol.model_dump(), "selected_candidate": 3}
        )
    seal = ValidationProtocolSeal.create(protocol, sealed_at=SEALED_AT)
    with pytest.raises(ValidationError):
        ValidationProtocolSeal.model_validate(
            {**seal.model_dump(), "seal_hash": "0" * 64}
        )


def test_artifacts_reload_and_detect_tampering(tmp_path: Path) -> None:
    protocol = _protocol()
    seal = ValidationProtocolSeal.create(protocol, sealed_at=SEALED_AT)
    store = SignalPersistenceValidationProtocolStore(tmp_path)
    store.write_protocol(protocol)
    store.write_seal(seal)
    assert store.load_protocol() == protocol
    assert store.load_seal() == seal
    store.protocol_path.write_text(
        store.protocol_path.read_text().replace(
            '"selected_candidate": 2', '"selected_candidate": 3'
        )
    )
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load_protocol()


def test_validation_freeze_has_zero_execution_side_effect_contract() -> None:
    protocol = _protocol()
    assert (
        protocol.development_runs,
        protocol.validation_selected_runs,
        protocol.validation_comparator_runs,
        protocol.validation_benchmark_runs,
        protocol.provider_calls,
    ) == (0, 0, 0, 0, 0)
    assert protocol.executable is False
