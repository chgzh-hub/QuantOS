"""Deterministic JSON and content identities for Dataset Snapshots."""

import hashlib
import json
from collections.abc import Sequence

from quantos.core.models import Instrument
from quantos.data.snapshot.models import (
    DatasetComponent,
    DatasetComponentType,
    DatasetSnapshotRequest,
)


def canonical_json_bytes(value: object) -> bytes:
    """Encode a JSON-compatible value deterministically as UTF-8."""
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def canonical_instrument_records(
    instruments: Sequence[Instrument],
) -> list[dict[str, object]]:
    """Return stable Domain-only Instrument facts in deterministic order."""
    ordered = sorted(
        instruments,
        key=lambda item: (item.exchange, item.symbol, str(item.instrument_id)),
    )
    return [
        {
            "asset_type": item.asset_type.value,
            "currency": item.currency,
            "delisting_date": (
                None if item.delisting_date is None else item.delisting_date.isoformat()
            ),
            "exchange": item.exchange,
            "instrument_id": str(item.instrument_id),
            "listing_date": (
                None if item.listing_date is None else item.listing_date.isoformat()
            ),
            "lot_size": str(item.lot_size),
            "name": item.name,
            "symbol": item.symbol,
            "tick_size": str(item.tick_size),
        }
        for item in ordered
    ]


def instrument_document(instruments: Sequence[Instrument]) -> dict[str, object]:
    return {
        "schema": "quantos.instrument_snapshot",
        "schema_version": 1,
        "instruments": canonical_instrument_records(instruments),
    }


def compute_instrument_fingerprint(instruments: Sequence[Instrument]) -> str:
    records = canonical_instrument_records(instruments)
    return hashlib.sha256(canonical_json_bytes(records)).hexdigest()


def _component_identity(component: DatasetComponent) -> dict[str, object]:
    """Describe content, not a particular physical snapshot instance."""
    return {
        "adjustment_type": (
            None
            if component.adjustment_type is None
            else component.adjustment_type.value
        ),
        "component_type": component.component_type.value,
        "content_hash": component.content_hash,
        "exchange": component.exchange,
        "record_count": component.record_count,
        "schema": component.schema_name,
        "schema_version": component.schema_version,
        "timeframe": (
            None if component.timeframe is None else component.timeframe.value
        ),
        "year": component.year,
    }


def compute_snapshot_hash(
    *,
    scope: DatasetSnapshotRequest,
    components: Sequence[DatasetComponent],
) -> str:
    """Hash logical scope and content; exclude instance and descriptive metadata."""
    ordered = sorted(
        components,
        key=lambda item: (
            item.component_type.value,
            item.exchange or "",
            item.timeframe.value if item.timeframe is not None else "",
            item.year or 0,
            item.adjustment_type.value if item.adjustment_type is not None else "",
            item.content_hash,
        ),
    )
    payload = {
        "components": [_component_identity(item) for item in ordered],
        "schema_version": 1,
        "scope": {
            "adjustment": scope.adjustment.value,
            "end": scope.end.isoformat(),
            "instruments": [
                {"exchange": item.exchange, "symbol": item.symbol}
                for item in sorted(
                    scope.instruments, key=lambda key: (key.exchange, key.symbol)
                )
            ],
            "start": scope.start.isoformat(),
            "timeframe": scope.timeframe.value,
        },
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def instrument_component(
    *, snapshot_id: object, instruments: Sequence[Instrument]
) -> DatasetComponent:
    payload = canonical_json_bytes(instrument_document(instruments))
    return DatasetComponent(
        component_type=DatasetComponentType.INSTRUMENT_MASTER,
        source="postgresql:instruments:frozen-domain-copy",
        relative_path=f"snapshots/{snapshot_id}/instruments.json",
        content_hash=hashlib.sha256(payload).hexdigest(),
        schema_name="quantos.instrument_snapshot",
        schema_version=1,
        record_count=len(instruments),
    )
