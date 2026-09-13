"""M1-18 protocol identity, reservation, and artifact tests."""

import json
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.hypothesis_development_artifacts import (
    HypothesisDevelopmentProtocolStore,
)
from quantos.research.hypothesis_development_protocol import (
    DEVELOPMENT_SNAPSHOT_HASH,
    VALIDATION_SNAPSHOT_HASH,
    HypothesisDevelopmentProtocol,
    ProtocolRange,
    ValidationAccessGuard,
)


def protocol() -> HypothesisDevelopmentProtocol:
    return HypothesisDevelopmentProtocol.create(code_provenance="git:test")


def test_protocol_freezes_candidates_and_excludes_ephemeral_fields() -> None:
    item = protocol()
    assert tuple(value.confirmation_bars for value in item.candidates) == (1, 2, 3)
    assert len({value.parameter_hash for value in item.candidates}) == 3
    document = item.model_dump(mode="json")
    assert "created_at" not in document
    assert "operator" not in document
    assert "run_id" not in json.dumps(document)
    assert item.executable is False


def test_protocol_identity_is_deterministic_and_tamper_evident() -> None:
    first = protocol()
    second = protocol()
    assert first.protocol_hash == second.protocol_hash
    with pytest.raises(ValidationError):
        HypothesisDevelopmentProtocol.model_validate(
            {**first.model_dump(), "protocol_hash": "0" * 64}
        )


def test_artifact_round_trip_and_tamper_detection(tmp_path: Path) -> None:
    store = HypothesisDevelopmentProtocolStore(tmp_path)
    expected = protocol()
    store.write(expected)
    assert store.load() == expected
    store.path.write_text(store.path.read_text().replace("SPY", "DIA"))
    with pytest.raises(ResearchProtocolError):
        store.load()


def test_validation_snapshot_and_range_fail_closed() -> None:
    with pytest.raises(ResearchProtocolError):
        ValidationAccessGuard.require_development_access(
            snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            range_=ProtocolRange(
                start=date(2018, 1, 1), end_exclusive=date(2022, 1, 1)
            ),
        )
    with pytest.raises(ResearchProtocolError):
        ValidationAccessGuard.require_development_access(
            snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
            range_=ProtocolRange(
                start=date(2017, 12, 1), end_exclusive=date(2018, 2, 1)
            ),
        )


def test_exact_development_reservation_is_allowed() -> None:
    ValidationAccessGuard.require_development_access(
        snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
        range_=ProtocolRange(start=date(2010, 1, 1), end_exclusive=date(2018, 1, 1)),
    )
