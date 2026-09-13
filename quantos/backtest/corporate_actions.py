"""Frozen Snapshot-bound Corporate Action ledger for deterministic backtests."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from datetime import date, datetime
from typing import Literal

import pyarrow.parquet as pq  # type: ignore[import-untyped]

from quantos.backtest.exceptions import (
    CorporateActionAccountingError,
    CorporateActionSnapshotError,
    UnsupportedCorporateActionError,
)
from quantos.core.enums import (
    AdjustmentType,
    CorporateActionAccountingMode,
    CorporateActionType,
)
from quantos.core.models import CorporateAction, Instrument
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import UtcDateTime
from quantos.data.calendar import TradingSession
from quantos.data.reference import CorporateActionParquetCodec
from quantos.data.snapshot import (
    DatasetComponent,
    DatasetComponentType,
    DatasetSnapshot,
    DatasetSnapshotStore,
)
from quantos.data.snapshot.exceptions import DatasetSnapshotError
from quantos.data.snapshot.hashing import canonical_json_bytes

CORPORATE_ACTION_ACCOUNTING_VERSION: Literal[1] = 1
_SUPPORTED_ACTION_TYPES = frozenset(
    {
        CorporateActionType.CASH_DIVIDEND,
        CorporateActionType.SPLIT,
        CorporateActionType.REVERSE_SPLIT,
    }
)


def _hash(value: object) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


NO_CORPORATE_ACTION_COMPONENT_HASH: Sha256Hex = _hash(
    {
        "accounting_version": CORPORATE_ACTION_ACCOUNTING_VERSION,
        "mode": CorporateActionAccountingMode.NONE.value,
        "source": "no_corporate_action_accounting",
    }
)


class CorporateActionProvenance(DomainModel):
    """Path-free identity for the frozen action inputs used by one run."""

    mode: CorporateActionAccountingMode
    accounting_version: int
    component_hash: Sha256Hex
    component_count: int
    source_record_count: int


class ScheduledCorporateAction(DomainModel):
    """One action assigned to an explicit trading-session opening timestamp."""

    action: CorporateAction
    effective_timestamp: UtcDateTime
    source_action_hash: Sha256Hex


class CorporateActionLedger:
    """Deterministic exactly-once view over validated frozen action components."""

    def __init__(
        self,
        *,
        provenance: CorporateActionProvenance,
        actions: tuple[CorporateAction, ...],
    ) -> None:
        self.provenance = provenance
        self._actions = actions
        self._schedule: dict[
            tuple[str, date], tuple[ScheduledCorporateAction, ...]
        ] = {}
        self._processed: set[str] = set()

    @classmethod
    def none(cls) -> "CorporateActionLedger":
        return cls(
            provenance=CorporateActionProvenance(
                mode=CorporateActionAccountingMode.NONE,
                accounting_version=CORPORATE_ACTION_ACCOUNTING_VERSION,
                component_hash=NO_CORPORATE_ACTION_COMPONENT_HASH,
                component_count=0,
                source_record_count=0,
            ),
            actions=(),
        )

    @classmethod
    def from_snapshot(
        cls,
        *,
        snapshot: DatasetSnapshot,
        store: DatasetSnapshotStore,
        mode: CorporateActionAccountingMode,
        instrument_identity: tuple[str, str] | None = None,
    ) -> "CorporateActionLedger":
        if mode is CorporateActionAccountingMode.NONE:
            return cls.none()
        if snapshot.scope.adjustment is not AdjustmentType.NONE:
            raise CorporateActionSnapshotError(
                "Explicit Corporate Action accounting requires raw/NONE data."
            )
        try:
            validated = store.require_valid(snapshot.snapshot_id)
        except DatasetSnapshotError as error:
            raise CorporateActionSnapshotError(
                "Dataset Snapshot failed validation before action loading."
            ) from error
        if validated.snapshot_hash != snapshot.snapshot_hash:
            raise CorporateActionSnapshotError(
                "Corporate Action Snapshot identity changed during validation."
            )
        components = tuple(
            component
            for component in snapshot.components
            if component.component_type is DatasetComponentType.CORPORATE_ACTION_FILE
        )
        if not components:
            raise CorporateActionSnapshotError(
                (
                    "Explicit Corporate Action accounting requires a frozen "
                    "action component."
                )
            )
        ordered_components = tuple(
            sorted(components, key=lambda item: (item.relative_path, item.content_hash))
        )
        component_document: dict[str, object] = {
            "accounting_version": CORPORATE_ACTION_ACCOUNTING_VERSION,
            "components": [
                _component_document(item) for item in ordered_components
            ],
            "mode": mode.value,
        }
        if instrument_identity is not None:
            if instrument_identity not in {
                (item.symbol, item.exchange) for item in snapshot.scope.instruments
            }:
                raise CorporateActionSnapshotError(
                    "Corporate Action instrument scope is outside the Snapshot."
                )
            component_document["instrument_scope"] = {
                "exchange": instrument_identity[1],
                "symbol": instrument_identity[0],
            }
        component_hash = _hash(component_document)
        codec = CorporateActionParquetCodec()
        loaded: list[CorporateAction] = []
        try:
            for component in ordered_components:
                loaded.extend(
                    codec.table_to_actions(
                        pq.read_table(store.component_path(component))
                    )
                )
        except Exception as error:
            raise CorporateActionSnapshotError(
                "Frozen Corporate Action component could not be decoded."
            ) from error
        actions = _validate_and_select_actions(tuple(loaded), snapshot)
        if instrument_identity is not None:
            actions = tuple(
                item
                for item in actions
                if (item.symbol, item.exchange) == instrument_identity
            )
        return cls(
            provenance=CorporateActionProvenance(
                mode=mode,
                accounting_version=CORPORATE_ACTION_ACCOUNTING_VERSION,
                component_hash=component_hash,
                component_count=len(components),
                source_record_count=(
                    len(actions)
                    if instrument_identity is not None
                    else sum(item.record_count for item in components)
                ),
            ),
            actions=actions,
        )

    def prepare(
        self,
        *,
        start: datetime,
        end: datetime,
        sessions: tuple[TradingSession, ...],
        instruments: tuple[Instrument, ...],
        base_currency: str,
    ) -> None:
        """Bind in-range facts to session opens without applying warmup actions."""
        self._processed = set()
        if self.provenance.mode is CorporateActionAccountingMode.NONE:
            self._schedule = {}
            return
        currency_by_identity = {
            (item.symbol, item.exchange): (item.currency, item.instrument_id)
            for item in instruments
        }
        sessions_by_key = {
            (item.exchange, item.trading_date): item
            for item in sessions
            if item.session_name == "regular"
        }
        grouped: dict[tuple[str, date], list[ScheduledCorporateAction]] = defaultdict(
            list
        )
        for action in self._actions:
            if not (start.date() <= action.ex_date < end.date()):
                continue
            identity = (action.symbol, action.exchange)
            if identity not in currency_by_identity:
                raise CorporateActionAccountingError(
                    "Corporate Action instrument is outside the frozen scope."
                )
            if action.instrument_id != currency_by_identity[identity][1]:
                raise CorporateActionAccountingError(
                    "Corporate Action instrument ID differs from the frozen Instrument."
                )
            session = sessions_by_key.get((action.exchange, action.ex_date))
            if session is None:
                raise CorporateActionAccountingError(
                    "Corporate Action date has no matching frozen trading session."
                )
            if action.action_type is CorporateActionType.CASH_DIVIDEND and (
                action.currency != currency_by_identity[identity][0]
                or action.currency != base_currency
            ):
                raise CorporateActionAccountingError(
                    "Corporate Action currency differs from the frozen Instrument."
                )
            grouped[(action.exchange, action.ex_date)].append(
                ScheduledCorporateAction(
                    action=action,
                    effective_timestamp=session.open_time,
                    source_action_hash=corporate_action_hash(action),
                )
            )
        schedule: dict[tuple[str, date], tuple[ScheduledCorporateAction, ...]] = {}
        for key, facts in grouped.items():
            types = {item.action.action_type for item in facts}
            if len(types) > 1:
                raise CorporateActionAccountingError(
                    (
                        "Mixed Corporate Action types on one date have no declared "
                        "sequence."
                    )
                )
            schedule[key] = tuple(
                sorted(facts, key=lambda item: item.action.action_id.hex)
            )
        self._schedule = schedule

    def actions_for(
        self, *, exchange: str, trading_date: date
    ) -> tuple[ScheduledCorporateAction, ...]:
        scheduled = self._schedule.get((exchange, trading_date), ())
        return tuple(
            item for item in scheduled if item.source_action_hash not in self._processed
        )

    def mark_applied(self, item: ScheduledCorporateAction) -> None:
        if item.source_action_hash in self._processed:
            raise CorporateActionAccountingError(
                "Corporate Action was already applied in this run."
            )
        self._processed.add(item.source_action_hash)


def _component_document(component: DatasetComponent) -> dict[str, object]:
    return {
        "content_hash": component.content_hash,
        "exchange": component.exchange,
        "record_count": component.record_count,
        "schema": component.schema_name,
        "schema_version": component.schema_version,
        "source": component.source,
        "year": component.year,
    }


def corporate_action_hash(action: CorporateAction) -> str:
    """Return the stable content identity used by events and idempotency checks."""
    return _hash(action.model_dump(mode="json"))


def _validate_and_select_actions(
    actions: tuple[CorporateAction, ...], snapshot: DatasetSnapshot
) -> tuple[CorporateAction, ...]:
    identities = {
        (instrument.symbol, instrument.exchange)
        for instrument in snapshot.scope.instruments
    }
    selected = tuple(
        item
        for item in actions
        if (item.symbol, item.exchange) in identities
        and snapshot.scope.start.date() <= item.ex_date < snapshot.scope.end.date()
    )
    action_ids = [item.action_id for item in selected]
    if len(action_ids) != len(set(action_ids)):
        raise CorporateActionSnapshotError("Corporate Action IDs are duplicated.")
    hashes = [corporate_action_hash(item) for item in selected]
    if len(hashes) != len(set(hashes)):
        raise CorporateActionSnapshotError("Corporate Action facts are duplicated.")
    unsupported = {item.action_type for item in selected} - _SUPPORTED_ACTION_TYPES
    if unsupported:
        raise UnsupportedCorporateActionError(
            "Frozen Snapshot contains an unsupported Corporate Action type."
        )
    return tuple(
        sorted(
            selected,
            key=lambda item: (
                item.ex_date,
                item.exchange,
                item.symbol,
                item.action_type.value,
                item.action_id.hex,
            ),
        )
    )
