"""Deterministic Dataset Snapshot model and content-hash tests."""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.core.enums import AdjustmentType, AssetType, Timeframe
from quantos.core.models import Instrument
from quantos.data.snapshot import (
    DATASET_SNAPSHOT_SCHEMA_VERSION,
    DatasetComponent,
    DatasetComponentType,
    DatasetSnapshotRequest,
    InstrumentKey,
    canonical_instrument_records,
    compute_instrument_fingerprint,
    compute_snapshot_hash,
)

START = datetime(2026, 1, 5, tzinfo=timezone.utc)
END = datetime(2026, 1, 6, tzinfo=timezone.utc)


def instrument(*, name: str = "Version A", lot_size: str = "100") -> Instrument:
    return Instrument(
        instrument_id=UUID("00000000-0000-0000-0000-000000000016"),
        symbol="TEST_A",
        exchange="TESTEX",
        name=name,
        asset_type=AssetType.STOCK,
        currency="CNY",
        lot_size=Decimal(lot_size),
        tick_size=Decimal("0.01"),
    )


def request(**changes: object) -> DatasetSnapshotRequest:
    values: dict[str, object] = {
        "name": "dataset A",
        "description": "first",
        "created_by": "test-suite",
        "instruments": (InstrumentKey(symbol="TEST_A", exchange="testex"),),
        "start": START,
        "end": END,
        "timeframe": Timeframe.ONE_DAY,
        "adjustment": AdjustmentType.NONE,
    }
    values.update(changes)
    return DatasetSnapshotRequest.model_validate(values)


def component(**changes: object) -> DatasetComponent:
    values: dict[str, object] = {
        "component_type": DatasetComponentType.BAR_FILE,
        "source": "synthetic",
        "relative_path": "bars/exchange=TESTEX/part.parquet",
        "content_hash": "a" * 64,
        "schema_name": "bars",
        "schema_version": 1,
        "record_count": 1,
        "exchange": "TESTEX",
        "timeframe": Timeframe.ONE_DAY,
        "year": 2026,
    }
    values.update(changes)
    return DatasetComponent.model_validate(values)


def test_snapshot_models_are_frozen_and_schema_version_is_explicit() -> None:
    value = request()

    with pytest.raises(ValidationError):
        setattr(value, "name", "changed")
    assert DATASET_SNAPSHOT_SCHEMA_VERSION == 1


def test_request_requires_aware_ordered_time_and_unique_instruments() -> None:
    with pytest.raises(ValidationError):
        request(start=datetime(2026, 1, 5), end=END)
    with pytest.raises(ValidationError):
        request(start=END, end=START)
    key = InstrumentKey(symbol="TEST_A", exchange="TESTEX")
    with pytest.raises(ValidationError):
        request(instruments=(key, key))


def test_instrument_key_normalizes_exchange_without_guessing() -> None:
    key = InstrumentKey(symbol="TEST_A", exchange=" testex ")

    assert key.exchange == "TESTEX"


def test_component_rejects_traversal_absolute_and_invalid_factor_shape() -> None:
    with pytest.raises(ValidationError):
        component(relative_path="../secret")
    with pytest.raises(ValidationError):
        component(relative_path="/absolute/path")
    with pytest.raises(ValidationError):
        component(
            component_type=DatasetComponentType.ADJUSTMENT_FACTOR_FILE,
            timeframe=None,
            adjustment_type=AdjustmentType.NONE,
        )


def test_instrument_canonicalization_is_sorted_and_domain_only() -> None:
    other = instrument().model_copy(
        update={
            "instrument_id": UUID("00000000-0000-0000-0000-000000000017"),
            "symbol": "AAA",
        }
    )

    records = canonical_instrument_records((instrument(), other))

    assert [item["symbol"] for item in records] == ["AAA", "TEST_A"]
    assert records[1]["lot_size"] == "100"
    assert "dsn" not in records[1]
    assert "orm" not in records[1]


def test_instrument_fingerprint_is_deterministic_and_decimal_sensitive() -> None:
    original = instrument()

    assert compute_instrument_fingerprint((original,)) == (
        compute_instrument_fingerprint((original,))
    )
    assert compute_instrument_fingerprint((original,)) != (
        compute_instrument_fingerprint((instrument(lot_size="100.01"),))
    )


def test_same_data_different_metadata_has_same_snapshot_hash() -> None:
    first = request()
    second = request(
        name="another name",
        description="another description",
        created_by="human:user",
    )

    assert compute_snapshot_hash(scope=first, components=(component(),)) == (
        compute_snapshot_hash(scope=second, components=(component(),))
    )


def test_component_content_change_changes_snapshot_hash() -> None:
    scope = request()

    first = compute_snapshot_hash(scope=scope, components=(component(),))
    second = compute_snapshot_hash(
        scope=scope,
        components=(component(content_hash="b" * 64),),
    )

    assert first != second


def test_component_order_does_not_change_snapshot_hash() -> None:
    scope = request()
    calendar = DatasetComponent(
        component_type=DatasetComponentType.TRADING_CALENDAR_FILE,
        source="synthetic",
        relative_path="reference/calendar.parquet",
        content_hash="b" * 64,
        schema_name="trading_sessions",
        schema_version=1,
        record_count=1,
        exchange="TESTEX",
        year=2026,
    )

    assert compute_snapshot_hash(
        scope=scope, components=(component(), calendar)
    ) == compute_snapshot_hash(scope=scope, components=(calendar, component()))


def test_schema_alias_serializes_as_schema() -> None:
    payload = component().model_dump(mode="json", by_alias=True)

    assert payload["schema"] == "bars"
    assert "schema_name" not in payload
