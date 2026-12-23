"""Unit tests for M6-11 US read-only shadow strategy observer."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from quantos.services.us_market_observability import UsMarketObservabilityRegistry
from quantos.services.us_shadow_observer import (
    ShadowSignalDirection,
    UsShadowBar,
    UsShadowSmaObserver,
    write_shadow_observable_snapshot,
)

BASE_TS = datetime(2026, 12, 23, 14, 30, tzinfo=timezone.utc)


def test_shadow_observer_warmup_then_deterministic_decimal_signal() -> None:
    observer = UsShadowSmaObserver(fast_window=2, slow_window=3)
    closes = (Decimal("500.00"), Decimal("502.00"), Decimal("510.00"))
    records = [
        observer.observe_bar(
            UsShadowBar(
                symbol="SPY",
                exchange="ARCX",
                timestamp=BASE_TS + timedelta(minutes=idx),
                close=price,
            )
        )
        for idx, price in enumerate(closes)
    ]

    assert records[0].direction is ShadowSignalDirection.WARMING_UP
    assert records[0].fast_sma is None
    assert records[1].direction is ShadowSignalDirection.WARMING_UP
    assert records[1].slow_sma is None
    assert records[2].direction is ShadowSignalDirection.LONG_TARGET
    assert records[2].fast_sma == Decimal("506.0000")
    assert records[2].slow_sma == Decimal("504.0000")
    assert all(rec.order_submitted is False for rec in records)
    assert all(rec.trading_api_calls == 0 for rec in records)

    snap = observer.to_runtime_observable_snapshot(updated_at=BASE_TS)
    assert snap.state == "OBSERVING"
    assert snap.observables["spy_direction"] == "LONG_TARGET"
    assert snap.observables["order_submitted"] is False


def test_shadow_observer_rejects_float_out_of_order_and_exchange_mismatch() -> None:
    with pytest.raises(ValueError, match="US_SHADOW_FLOAT_REJECTED"):
        UsShadowBar(
            symbol="SPY",
            exchange="ARCX",
            timestamp=BASE_TS,
            close=500.1,  # type: ignore[arg-type]
        )

    with pytest.raises(ValueError, match="US_SHADOW_SYMBOL_EXCHANGE_MISMATCH"):
        UsShadowBar(
            symbol="SPY",
            exchange="XNAS",
            timestamp=BASE_TS,
            close=Decimal("500.00"),
        )

    observer = UsShadowSmaObserver(fast_window=2, slow_window=3)
    observer.observe_bar(
        UsShadowBar(
            symbol="QQQ",
            exchange="XNAS",
            timestamp=BASE_TS + timedelta(minutes=2),
            close=Decimal("420.00"),
        )
    )
    with pytest.raises(ValueError, match="US_SHADOW_NON_MONOTONIC_BAR"):
        observer.observe_bar(
            UsShadowBar(
                symbol="QQQ",
                exchange="XNAS",
                timestamp=BASE_TS + timedelta(minutes=1),
                close=Decimal("421.00"),
            )
        )


def test_persisted_shadow_observables_load_into_registry(tmp_path: Path) -> None:
    observer = UsShadowSmaObserver(fast_window=2, slow_window=3)
    for idx, price in enumerate((Decimal("400"), Decimal("402"), Decimal("405"))):
        observer.observe_bar(
            UsShadowBar(
                symbol="QQQ",
                exchange="XNAS",
                timestamp=BASE_TS + timedelta(minutes=idx),
                close=price,
            )
        )
    snap = observer.to_runtime_observable_snapshot(updated_at=BASE_TS)
    out_file = write_shadow_observable_snapshot(
        snap, path=tmp_path / "us_shadow_observables.json"
    )
    registry = UsMarketObservabilityRegistry(
        alpaca_evidence_path=tmp_path / "missing_smoke.json",
        shadow_observables_path=out_file,
    )
    listed = registry.list_strategy_snapshots()
    assert len(listed) == 1
    assert listed[0].strategy_name == "us_etf_sma_shadow"
    assert listed[0].observables["qqq_direction"] == "LONG_TARGET"
