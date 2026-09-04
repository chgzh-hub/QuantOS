"""Real Parquet and atomic Reference tests for actions and cumulative factors."""

import asyncio
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from quantos.core.enums import AdjustmentType, CorporateActionType
from quantos.core.models import AdjustmentFactor, CorporateAction
from quantos.data.exceptions import DataValidationError
from quantos.data.reference import (
    LocalAdjustmentFactorStore,
    LocalCorporateActionStore,
    LocalTradingCalendarStore,
    ReferenceDataConflictError,
    ReferenceDataStorageError,
)
from tests.unit.data.reference_helpers import make_reference_session

INSTRUMENT_ID = UUID("00000000-0000-0000-0000-000000000015")
ACTION_ID = UUID("00000000-0000-0000-0000-000000000115")
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def action(**changes: object) -> CorporateAction:
    values: dict[str, object] = {
        "action_id": ACTION_ID,
        "instrument_id": INSTRUMENT_ID,
        "symbol": "TEST_A",
        "exchange": "TESTEX",
        "action_type": CorporateActionType.CASH_DIVIDEND,
        "ex_date": date(2026, 1, 5),
        "cash_amount": Decimal("0.5"),
        "currency": "CNY",
        "source": "synthetic-actions",
        "created_at": NOW,
    }
    values.update(changes)
    return CorporateAction.model_validate(values)


def factor(**changes: object) -> AdjustmentFactor:
    values: dict[str, object] = {
        "factor_id": uuid4(),
        "instrument_id": INSTRUMENT_ID,
        "symbol": "TEST_A",
        "exchange": "TESTEX",
        "effective_date": date(2026, 1, 1),
        "adjustment_type": AdjustmentType.FORWARD,
        "factor": Decimal("0.9"),
        "source_action_ids": (ACTION_ID,),
        "source": "synthetic-factors",
        "created_at": NOW,
    }
    values.update(changes)
    return AdjustmentFactor.model_validate(values)


def test_action_store_writes_real_parquet_queries_and_skips_identical(
    tmp_path: Path,
) -> None:
    store = LocalCorporateActionStore(tmp_path)
    original = action()
    future = action(action_id=uuid4(), ex_date=date(2026, 1, 6))
    first = asyncio.run(
        store.write_corporate_actions(
            (future, original),
            source="synthetic-actions",
        )
    )
    second = asyncio.run(
        store.write_corporate_actions((original,), source="synthetic-actions")
    )
    selected = asyncio.run(
        store.list_corporate_actions(
            instrument_id=INSTRUMENT_ID,
            exchange="testex",
            start=date(2026, 1, 5),
            end=date(2026, 1, 5),
            action_type=CorporateActionType.CASH_DIVIDEND,
        )
    )
    entry = first.file_metadata[0]

    assert (store.root / entry.relative_path).read_bytes()[:4] == b"PAR1"
    assert entry.relative_path.startswith(
        "corporate_actions/exchange=TESTEX/year=2026/actions-"
    ) and entry.relative_path.endswith(".parquet")
    assert selected == (original,)
    assert second.records_written == 0
    assert second.records_skipped == 1
    assert asyncio.run(store.validate_store()).is_valid


def test_action_id_rebound_is_rejected_without_overwrite(tmp_path: Path) -> None:
    store = LocalCorporateActionStore(tmp_path)
    original = action()
    asyncio.run(store.write_corporate_actions((original,), source="synthetic-actions"))

    with pytest.raises(ReferenceDataConflictError):
        asyncio.run(
            store.write_corporate_actions(
                (original.model_copy(update={"cash_amount": Decimal("0.6")}),),
                source="synthetic-actions",
            )
        )

    assert asyncio.run(store.get_corporate_actions(INSTRUMENT_ID)) == (original,)


def test_factor_store_keeps_directions_separate_and_prevents_lookahead(
    tmp_path: Path,
) -> None:
    store = LocalAdjustmentFactorStore(tmp_path)
    forward_old = factor(effective_date=date(2026, 1, 1), factor=Decimal("0.8"))
    forward_new = factor(effective_date=date(2026, 1, 5), factor=Decimal("0.9"))
    backward = factor(
        adjustment_type=AdjustmentType.BACKWARD,
        factor=Decimal("1.2"),
    )
    result = asyncio.run(
        store.write_adjustment_factors(
            (forward_old, forward_new, backward), source="synthetic-factors"
        )
    )

    selected = asyncio.run(
        store.get_factor_for_date(
            INSTRUMENT_ID, date(2026, 1, 4), AdjustmentType.FORWARD
        )
    )
    before_first = asyncio.run(
        store.get_factor_for_date(
            INSTRUMENT_ID, date(2025, 12, 31), AdjustmentType.FORWARD
        )
    )
    on_effective_date = asyncio.run(
        store.get_factor_for_date(
            INSTRUMENT_ID, date(2026, 1, 5), AdjustmentType.FORWARD
        )
    )
    backward_selected = asyncio.run(
        store.get_factor_for_date(
            INSTRUMENT_ID, date(2026, 1, 4), AdjustmentType.BACKWARD
        )
    )

    assert selected == forward_old
    assert before_first is None
    assert backward_selected == backward
    assert on_effective_date == forward_new
    assert {item.adjustment_type for item in result.file_metadata} == {
        AdjustmentType.FORWARD,
        AdjustmentType.BACKWARD,
    }
    assert all(
        "adjustment=FORWARD" in item.relative_path
        or "adjustment=BACKWARD" in item.relative_path
        for item in result.file_metadata
    )


def test_factor_conflict_and_non_monotonic_batch_fail_closed(tmp_path: Path) -> None:
    store = LocalAdjustmentFactorStore(tmp_path)
    original = factor()
    asyncio.run(store.write_adjustment_factors((original,), source="synthetic-factors"))
    conflict = factor(
        effective_date=original.effective_date,
        factor=Decimal("0.7"),
    )
    with pytest.raises(ReferenceDataConflictError):
        asyncio.run(
            store.write_adjustment_factors((conflict,), source="synthetic-factors")
        )
    with pytest.raises(DataValidationError):
        asyncio.run(
            store.write_adjustment_factors(
                (
                    factor(effective_date=date(2026, 1, 6)),
                    factor(effective_date=date(2026, 1, 5)),
                ),
                source="synthetic-factors",
            )
        )


def test_reference_namespaces_share_manifest_without_erasing_calendar(
    tmp_path: Path,
) -> None:
    calendar = LocalTradingCalendarStore(tmp_path)
    actions = LocalCorporateActionStore(tmp_path)
    factors = LocalAdjustmentFactorStore(tmp_path)
    asyncio.run(
        calendar.write_sessions(
            (make_reference_session(),), source="synthetic-calendar"
        )
    )
    asyncio.run(
        actions.write_corporate_actions((action(),), source="synthetic-actions")
    )
    asyncio.run(
        factors.write_adjustment_factors((factor(),), source="synthetic-factors")
    )
    manifest = json.loads((actions.root / "manifest.json").read_text())

    assert {item["schema_name"] for item in manifest["files"]} == {
        "trading_sessions",
        "corporate_actions",
        "adjustment_factors",
    }
    assert len(asyncio.run(calendar.get_sessions("TESTEX", date(2026, 1, 5)))) == 1


def test_manifest_failure_rolls_back_factor_partition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = LocalAdjustmentFactorStore(tmp_path)
    original = factor()
    asyncio.run(store.write_adjustment_factors((original,), source="synthetic-factors"))

    def fail_manifest(*args: object, **kwargs: object) -> None:
        raise OSError("synthetic manifest failure")

    monkeypatch.setattr(store._files.atomic, "write_manifest_atomic", fail_manifest)
    with pytest.raises(ReferenceDataStorageError):
        asyncio.run(
            store.write_adjustment_factors(
                (factor(effective_date=date(2026, 1, 2)),),
                source="synthetic-factors",
            )
        )

    restored = asyncio.run(
        store.get_adjustment_factors(INSTRUMENT_ID, AdjustmentType.FORWARD)
    )
    assert restored == (original,)
