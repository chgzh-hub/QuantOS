"""Read-only US shadow strategy observer for SPY/QQQ (zero order submission).

Provides deterministic, Decimal-only point-in-time indicator and shadow-signal
observation without ever submitting orders, mutating portfolio/positions, or
bypassing RiskEngine. Strictly enforces:
- Monotonic timestamp ordering per symbol (no look-ahead / out-of-order bars)
- Explicit warmup state when history < slow_window (never silently shortens)
- Decimal arithmetic only (floats rejected)
- order_submitted = False, trading_api_calls = 0
"""

from __future__ import annotations

import json
from collections import deque
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BeforeValidator, ConfigDict, Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.providers.alpaca.read_only_validator import AlpacaSmokeBar
from quantos.services.us_market_observability import (
    ObservableValue,
    StrategyRuntimeObservableSnapshot,
)

DEFAULT_US_SHADOW_OBSERVABLES_PATH = Path("data/evidence/us_shadow_observables.json")


def _reject_float(value: object) -> object:
    if isinstance(value, (float, bool)):
        raise ValueError("US_SHADOW_FLOAT_REJECTED")
    return value


PositiveDecimal = Annotated[
    Decimal, BeforeValidator(_reject_float), Field(gt=0, allow_inf_nan=False)
]


class ShadowSignalDirection(StrEnum):
    WARMING_UP = "WARMING_UP"
    LONG_TARGET = "LONG_TARGET"
    FLAT = "FLAT"


class UsShadowBar(DomainModel):
    """Minimal immutable US bar input for read-only shadow observation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    symbol: Literal["SPY", "QQQ"]
    exchange: Literal["ARCX", "XNAS"]
    timestamp: UtcDateTime
    close: PositiveDecimal

    @model_validator(mode="after")
    def validate_symbol_exchange_pair(self) -> Self:
        expected = {"SPY": "ARCX", "QQQ": "XNAS"}[self.symbol]
        if self.exchange != expected:
            raise ValueError("US_SHADOW_SYMBOL_EXCHANGE_MISMATCH")
        return self


class ShadowObservationRecord(DomainModel):
    """Immutable audit record of one read-only shadow observation step."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    strategy_name: NonEmptyStr
    strategy_version: NonEmptyStr
    symbol: Literal["SPY", "QQQ"]
    exchange: Literal["ARCX", "XNAS"]
    bar_timestamp: UtcDateTime
    close: PositiveDecimal
    bars_observed: int = Field(ge=1)
    fast_sma: Decimal | None = None
    slow_sma: Decimal | None = None
    direction: ShadowSignalDirection
    order_submitted: Literal[False] = False
    trading_api_calls: Literal[0] = 0


class UsShadowSmaObserver:
    """Deterministic Decimal-only SMA shadow observer for US ETFs (SPY/QQQ)."""

    def __init__(
        self,
        *,
        fast_window: int = 3,
        slow_window: int = 5,
        strategy_name: str = "us_etf_sma_shadow",
        strategy_version: str = "0.1.0",
    ) -> None:
        if fast_window < 1 or slow_window <= fast_window:
            raise ValueError("US_SHADOW_SMA_WINDOWS_INVALID")
        self._fast_window = fast_window
        self._slow_window = slow_window
        self._strategy_name = strategy_name
        self._strategy_version = strategy_version
        self._history: dict[str, deque[Decimal]] = {
            "SPY": deque(maxlen=slow_window),
            "QQQ": deque(maxlen=slow_window),
        }
        self._last_timestamp: dict[str, datetime] = {}
        self._latest_records: dict[str, ShadowObservationRecord] = {}

    def observe_bar(self, bar: UsShadowBar) -> ShadowObservationRecord:
        prev_ts = self._last_timestamp.get(bar.symbol)
        if prev_ts is not None and bar.timestamp <= prev_ts:
            raise ValueError(f"US_SHADOW_NON_MONOTONIC_BAR:{bar.symbol}")
        self._last_timestamp[bar.symbol] = bar.timestamp
        window = self._history[bar.symbol]
        window.append(bar.close)

        if len(window) < self._slow_window:
            record = ShadowObservationRecord(
                strategy_name=self._strategy_name,
                strategy_version=self._strategy_version,
                symbol=bar.symbol,
                exchange=bar.exchange,
                bar_timestamp=bar.timestamp,
                close=bar.close,
                bars_observed=len(window),
                fast_sma=None,
                slow_sma=None,
                direction=ShadowSignalDirection.WARMING_UP,
            )
            self._latest_records[bar.symbol] = record
            return record

        closes = tuple(window)
        fast_slice = closes[-self._fast_window :]
        fast_avg = sum(fast_slice, Decimal("0")) / Decimal(self._fast_window)
        fast_sma = fast_avg.quantize(Decimal("0.0001"))
        slow_sma = (sum(closes, Decimal("0")) / Decimal(self._slow_window)).quantize(
            Decimal("0.0001")
        )
        direction = (
            ShadowSignalDirection.LONG_TARGET
            if fast_sma > slow_sma
            else ShadowSignalDirection.FLAT
        )
        record = ShadowObservationRecord(
            strategy_name=self._strategy_name,
            strategy_version=self._strategy_version,
            symbol=bar.symbol,
            exchange=bar.exchange,
            bar_timestamp=bar.timestamp,
            close=bar.close,
            bars_observed=len(window),
            fast_sma=fast_sma,
            slow_sma=slow_sma,
            direction=direction,
        )
        self._latest_records[bar.symbol] = record
        return record

    def to_runtime_observable_snapshot(
        self,
        *,
        updated_at: datetime | None = None,
        data_source: Literal["OFFLINE_DRILL", "ALPACA_READ_ONLY"] = "OFFLINE_DRILL",
        timeframe: str = "1Day",
    ) -> StrategyRuntimeObservableSnapshot:
        observables: dict[str, ObservableValue] = {
            "data_source": data_source,
            "timeframe": timeframe,
            "fast_window": self._fast_window,
            "slow_window": self._slow_window,
            "order_submitted": False,
        }
        last_bar_time: datetime | None = None
        any_ready = False
        for symbol in ("SPY", "QQQ"):
            rec = self._latest_records.get(symbol)
            if rec is None:
                observables[f"{symbol.lower()}_state"] = "NO_DATA"
                continue
            observables[f"{symbol.lower()}_bars"] = rec.bars_observed
            observables[f"{symbol.lower()}_direction"] = rec.direction.value
            observables[f"{symbol.lower()}_close"] = rec.close
            if rec.fast_sma is not None and rec.slow_sma is not None:
                observables[f"{symbol.lower()}_fast_sma"] = rec.fast_sma
                observables[f"{symbol.lower()}_slow_sma"] = rec.slow_sma
                any_ready = True
            if last_bar_time is None or rec.bar_timestamp > last_bar_time:
                last_bar_time = rec.bar_timestamp

        state: Literal["IDLE", "WARMING_UP", "OBSERVING", "PAUSED", "HALTED"]
        if not self._latest_records:
            state = "IDLE"
        elif any_ready:
            state = "OBSERVING"
        else:
            state = "WARMING_UP"

        return StrategyRuntimeObservableSnapshot(
            strategy_name=self._strategy_name,
            strategy_version=self._strategy_version,
            market="US",
            state=state,
            symbols=("SPY", "QQQ"),
            observables=observables,
            last_bar_time=last_bar_time,
            updated_at=(
                updated_at if updated_at is not None else datetime.now(timezone.utc)
            ),
        )


def observe_alpaca_bars(
    bars_by_symbol: Mapping[str, Sequence[AlpacaSmokeBar]],
    *,
    fast_window: int = 3,
    slow_window: int = 5,
    timeframe: str = "1Day",
    updated_at: datetime | None = None,
) -> StrategyRuntimeObservableSnapshot:
    """Run read-only US shadow SMA observation over Alpaca historical bars."""
    observer = UsShadowSmaObserver(
        fast_window=fast_window,
        slow_window=slow_window,
    )
    exchanges: dict[Literal["SPY", "QQQ"], Literal["ARCX", "XNAS"]] = {
        "SPY": "ARCX",
        "QQQ": "XNAS",
    }
    for symbol, exchange in exchanges.items():
        for bar in bars_by_symbol.get(symbol, ()):
            observer.observe_bar(
                UsShadowBar(
                    symbol=symbol,
                    exchange=exchange,
                    timestamp=bar.timestamp,
                    close=bar.close,
                )
            )
    return observer.to_runtime_observable_snapshot(
        updated_at=updated_at,
        data_source="ALPACA_READ_ONLY",
        timeframe=timeframe,
    )


def write_shadow_observable_snapshot(
    snapshot: StrategyRuntimeObservableSnapshot,
    path: Path = DEFAULT_US_SHADOW_OBSERVABLES_PATH,
) -> Path:
    """Persist one read-only strategy observable snapshot for ops dashboard display."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": "quantos.us_shadow_observables.v1",
        "read_only": True,
        "paper_enabled": False,
        "live_enabled": False,
        "snapshots": [snapshot.model_dump(mode="json")],
    }
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path
