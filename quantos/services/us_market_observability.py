"""Read-only US market feed observability and strategy runtime observable snapshots.

Inspired by VeighNa's explicit separation of strategy parameters vs runtime
variables, while enforcing QuantOS safety boundaries:
- Strictly read-only snapshots (no order, risk, position, or broker mutation)
- Rejects float values (use Decimal strings, int, bool, or str)
- Rejects credential-like observable names
- Keeps PAPER_ENABLED and LIVE_ENABLED disabled
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import ConfigDict, Field, field_validator, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.governance.us_paper_readiness import (
    SanitizedAlpacaSmokeEvidence,
    load_sanitized_alpaca_smoke_evidence,
)

DEFAULT_ALPACA_SMOKE_EVIDENCE_PATH = Path("data/evidence/alpaca_smoke_sanitized.json")
DEFAULT_SHADOW_OBSERVABLES_PATH = Path("data/evidence/us_shadow_observables.json")

_FORBIDDEN_KEY_FRAGMENTS = (
    "secret",
    "password",
    "token",
    "api_key",
    "apikey",
    "private_key",
    "authorization",
    "credential",
)

ObservableValue = str | int | bool | Decimal


class StrategyRuntimeObservableSnapshot(DomainModel):
    """Immutable read-only runtime variable snapshot for one strategy instance."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    strategy_name: NonEmptyStr
    strategy_version: NonEmptyStr
    market: Literal["US", "CN"]
    state: Literal["IDLE", "WARMING_UP", "OBSERVING", "PAUSED", "HALTED"]
    symbols: tuple[NonEmptyStr, ...] = Field(min_length=1)
    observables: dict[str, ObservableValue] = Field(default_factory=dict)
    last_bar_time: UtcDateTime | None = None
    updated_at: UtcDateTime = Field(default_factory=lambda: datetime.now(timezone.utc))
    read_only: Literal[True] = True

    @field_validator("observables", mode="before")
    @classmethod
    def reject_raw_float_values(cls, value: object) -> object:
        if isinstance(value, dict):
            for key, item in value.items():
                if isinstance(item, float):
                    raise ValueError(f"OBSERVABLE_FLOAT_VALUE_REJECTED:{key}")
        return value

    @model_validator(mode="after")
    def validate_observable_safety(self) -> Self:
        for key, value in self.observables.items():
            lowered = key.lower()
            if any(fragment in lowered for fragment in _FORBIDDEN_KEY_FRAGMENTS):
                raise ValueError(f"OBSERVABLE_CREDENTIAL_KEY_REJECTED:{key}")
            if isinstance(value, float):
                raise ValueError(f"OBSERVABLE_FLOAT_VALUE_REJECTED:{key}")
        return self


class UsFeedObservationState(DomainModel):
    """Sanitized read-only US market-data observation status."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_path: str
    evidence_status: Literal["VALIDATED", "MISSING", "TAMPERED_OR_INVALID"]
    outcome: str | None = None
    feed_capability: str | None = None
    validated_at: UtcDateTime | None = None
    symbols_checked: tuple[str, ...] = ()
    evidence_hash: str | None = None
    trading_api_calls: Literal[0] = 0
    error_code: str | None = None


def inspect_alpaca_smoke_evidence_file(
    path: Path | None = None,
) -> tuple[UsFeedObservationState, SanitizedAlpacaSmokeEvidence | None]:
    """Inspect and tamper-verify the sanitized Alpaca smoke evidence file."""
    target = DEFAULT_ALPACA_SMOKE_EVIDENCE_PATH if path is None else path
    if not target.exists():
        return (
            UsFeedObservationState(
                evidence_path=str(target),
                evidence_status="MISSING",
            ),
            None,
        )
    try:
        evidence = load_sanitized_alpaca_smoke_evidence(target)
    except Exception as exc:
        return (
            UsFeedObservationState(
                evidence_path=str(target),
                evidence_status="TAMPERED_OR_INVALID",
                error_code=str(exc) or type(exc).__name__,
            ),
            None,
        )
    return (
        UsFeedObservationState(
            evidence_path=str(target),
            evidence_status="VALIDATED",
            outcome=evidence.outcome.value,
            feed_capability=evidence.feed_capability.value,
            validated_at=evidence.validated_at,
            symbols_checked=tuple(evidence.symbols_checked),
            evidence_hash=evidence.content_hash,
        ),
        evidence,
    )


class UsMarketObservabilityRegistry:
    """Thread-safe in-memory store for read-only strategy observable snapshots."""

    def __init__(
        self,
        *,
        alpaca_evidence_path: Path | None = None,
        shadow_observables_path: Path | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._alpaca_evidence_path = (
            DEFAULT_ALPACA_SMOKE_EVIDENCE_PATH
            if alpaca_evidence_path is None
            else alpaca_evidence_path
        )
        self._shadow_observables_path = (
            DEFAULT_SHADOW_OBSERVABLES_PATH
            if shadow_observables_path is None
            else shadow_observables_path
        )
        self._strategies: dict[tuple[str, str], StrategyRuntimeObservableSnapshot] = {}

    def record_strategy_snapshot(
        self, snapshot: StrategyRuntimeObservableSnapshot
    ) -> None:
        key = (snapshot.strategy_name, snapshot.strategy_version)
        with self._lock:
            self._strategies[key] = snapshot

    def _load_persisted_shadow_snapshots(
        self,
    ) -> tuple[StrategyRuntimeObservableSnapshot, ...]:
        if not self._shadow_observables_path.exists():
            return ()
        try:
            raw = json.loads(
                self._shadow_observables_path.read_text(encoding="utf-8")
            )
            if not isinstance(raw, dict):
                return ()
            items = raw.get("snapshots", [])
            if not isinstance(items, list):
                return ()
            return tuple(
                StrategyRuntimeObservableSnapshot.model_validate(item)
                for item in items
            )
        except Exception:
            return ()

    def list_strategy_snapshots(self) -> tuple[StrategyRuntimeObservableSnapshot, ...]:
        with self._lock:
            items = list(self._strategies.values())
        if not items:
            items = list(self._load_persisted_shadow_snapshots())
        items.sort(key=lambda item: (item.strategy_name, item.strategy_version))
        return tuple(items)

    def snapshot(self) -> dict[str, Any]:
        feed_state, _ = inspect_alpaca_smoke_evidence_file(self._alpaca_evidence_path)
        strategies = self.list_strategy_snapshots()
        return {
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "scope_mode": "US_ONLY_CN_RESERVED",
            "read_only": True,
            "paper_enabled": False,
            "live_enabled": False,
            "us_feed": feed_state.model_dump(mode="json"),
            "strategies": [item.model_dump(mode="json") for item in strategies],
        }
