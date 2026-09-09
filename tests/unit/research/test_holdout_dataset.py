"""M1-13 qualification, binding, state, and tamper tests."""

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from quantos.core.enums import CorporateActionType
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holdout_dataset_artifacts import HoldoutDatasetArtifactStore
from quantos.research.holdout_dataset_models import (
    EXPECTED_WARMUP_TIMESTAMPS,
    BoundHoldoutDataset,
    HoldoutDatasetEligibility,
    HoldoutDatasetQualification,
)

UTC = timezone.utc
PROTOCOL_HASH = "a" * 64


def qualification(**changes: object) -> HoldoutDatasetQualification:
    values: dict[str, object] = {
        "created_at": datetime(2026, 1, 2, tzinfo=UTC),
        "created_by": "test-suite",
        "protocol_hash": PROTOCOL_HASH,
        "expected_sessions": 250,
        "received_sessions": 250,
        "missing_count": 0,
        "duplicate_count": 0,
        "invalid_count": 0,
        "coverage_ratio": Decimal("1"),
        "calendar_source": "nyse-2025:reviewed-v1",
        "calendar_hash": "b" * 64,
        "calendar_integrity": True,
        "instrument_integrity": True,
        "corporate_action_count": 4,
        "cash_dividend_count": 4,
        "split_count": 0,
        "unsupported_action_count": 0,
        "action_types": (CorporateActionType.CASH_DIVIDEND,),
        "action_component_hash": "c" * 64,
        "authoritative_action_component": True,
        "snapshot_id": uuid4(),
        "snapshot_hash": "d" * 64,
        "snapshot_integrity": True,
        "warmup_timestamps": EXPECTED_WARMUP_TIMESTAMPS,
        "offline_reproducible": True,
        "protocol_integrity": True,
        "eligibility": (
            HoldoutDatasetEligibility.ELIGIBLE_FOR_ECONOMIC_BACKTEST_RESEARCH
        ),
    }
    values.update(changes)
    return HoldoutDatasetQualification.create(**values)


def test_complete_qualification_is_immutable_and_deterministic() -> None:
    first = qualification()
    second = qualification(
        created_at=datetime(2026, 2, 2, tzinfo=UTC),
        created_by="another-operator",
        snapshot_id=uuid4(),
    )

    assert first.eligibility is (
        HoldoutDatasetEligibility.ELIGIBLE_FOR_ECONOMIC_BACKTEST_RESEARCH
    )
    assert first.qualification_hash == second.qualification_hash
    with pytest.raises(ValidationError):
        setattr(first, "received_sessions", 249)


@pytest.mark.parametrize(
    "changes",
    [
        {
            "received_sessions": 249,
            "missing_count": 1,
            "coverage_ratio": Decimal("0.996"),
        },
        {"duplicate_count": 1},
        {"invalid_count": 1},
        {"calendar_integrity": False},
        {"snapshot_integrity": False},
        {"offline_reproducible": False},
    ],
)
def test_each_dataset_gate_blocks_eligibility(changes: dict[str, object]) -> None:
    blocked = qualification(
        **changes,
        eligibility=HoldoutDatasetEligibility.BLOCKED,
    )

    assert blocked.eligibility is HoldoutDatasetEligibility.BLOCKED


def test_unsupported_action_blocks_and_explicit_empty_can_qualify() -> None:
    unsupported = qualification(
        corporate_action_count=1,
        cash_dividend_count=0,
        unsupported_action_count=1,
        action_types=(CorporateActionType.STOCK_DIVIDEND,),
        eligibility=HoldoutDatasetEligibility.BLOCKED,
    )
    empty = qualification(
        corporate_action_count=0,
        cash_dividend_count=0,
        action_types=(),
    )

    assert unsupported.eligibility is HoldoutDatasetEligibility.BLOCKED
    assert empty.authoritative_action_component
    assert empty.eligibility is (
        HoldoutDatasetEligibility.ELIGIBLE_FOR_ECONOMIC_BACKTEST_RESEARCH
    )


def test_binding_transitions_only_to_fetched_not_evaluated() -> None:
    qualified = qualification()
    binding = BoundHoldoutDataset.create(
        qualification=qualified,
        created_at=datetime(2026, 1, 2, tzinfo=UTC),
        created_by="test-suite",
    )
    document = binding.model_dump()
    document["final_state"] = "evaluated"

    assert binding.initial_state.name == "NOT_FETCHED"
    assert binding.final_state.name == "FETCHED_NOT_EVALUATED"
    with pytest.raises(ValidationError):
        BoundHoldoutDataset.model_validate(document)


def test_binding_hash_ignores_only_instance_metadata() -> None:
    qualified = qualification()
    first = BoundHoldoutDataset.create(
        qualification=qualified,
        created_at=datetime(2026, 1, 2, tzinfo=UTC),
        created_by="one",
    )
    second = BoundHoldoutDataset.create(
        qualification=qualified.model_copy(update={"snapshot_id": uuid4()}),
        created_at=datetime(2026, 3, 2, tzinfo=UTC),
        created_by="two",
    )

    assert first.binding_id != second.binding_id
    assert first.bound_dataset_hash == second.bound_dataset_hash


def test_artifact_reload_idempotency_and_tamper_detection(tmp_path: Path) -> None:
    qualified = qualification()
    binding = BoundHoldoutDataset.create(
        qualification=qualified,
        created_at=datetime(2026, 1, 2, tzinfo=UTC),
        created_by="test-suite",
    )
    store = HoldoutDatasetArtifactStore(tmp_path)
    first = store.create(qualified, binding)
    second = store.create(qualified, binding)

    assert first == second == store.load()
    store.lock_path.write_text(
        store.lock_path.read_text(encoding="utf-8").replace(
            '"provider":"tiingo"',
            '"provider":"tampered"',
        ),
        encoding="utf-8",
    )
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load()
