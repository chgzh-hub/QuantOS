"""Unit tests for US market observability and strategy runtime observables."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from quantos.governance.us_paper_readiness import SanitizedAlpacaSmokeEvidence
from quantos.providers.alpaca.adapter import AlpacaFeedClass
from quantos.providers.smoke import ProviderSmokeOutcome, SmokeCheckState
from quantos.services.us_market_observability import (
    StrategyRuntimeObservableSnapshot,
    UsMarketObservabilityRegistry,
    inspect_alpaca_smoke_evidence_file,
)

NOW = datetime(2026, 12, 23, 6, 44, tzinfo=timezone.utc)


def test_strategy_observable_rejects_float_and_credential_keys() -> None:
    with pytest.raises(ValueError, match="OBSERVABLE_FLOAT_VALUE_REJECTED"):
        StrategyRuntimeObservableSnapshot(
            strategy_name="us_trend_v1",
            strategy_version="1.0.0",
            market="US",
            state="OBSERVING",
            symbols=("SPY", "QQQ"),
            observables={"fast_ma": 100.5},  # type: ignore[dict-item]
        )

    with pytest.raises(ValueError, match="OBSERVABLE_CREDENTIAL_KEY_REJECTED"):
        StrategyRuntimeObservableSnapshot(
            strategy_name="us_trend_v1",
            strategy_version="1.0.0",
            market="US",
            state="OBSERVING",
            symbols=("SPY", "QQQ"),
            observables={"alpaca_api_key": "should_never_be_here"},
        )


def test_registry_records_and_inspects_us_observability(tmp_path: Path) -> None:
    evidence_path = tmp_path / "alpaca_smoke.json"
    missing_state, missing_ev = inspect_alpaca_smoke_evidence_file(evidence_path)
    assert missing_state.evidence_status == "MISSING"
    assert missing_ev is None

    evidence = SanitizedAlpacaSmokeEvidence(
        validated_at=NOW,
        feed_capability=AlpacaFeedClass.IEX_LIMITED,
        authentication=SmokeCheckState.PASS,
        freshness=SmokeCheckState.PASS,
        mapping=SmokeCheckState.PASS,
        outcome=ProviderSmokeOutcome.PASSED,
        symbols_checked=("SPY", "QQQ"),
        network_calls=2,
    )
    evidence_path.write_text(
        json.dumps(evidence.model_dump(mode="json"), sort_keys=True),
        encoding="utf-8",
    )

    registry = UsMarketObservabilityRegistry(alpaca_evidence_path=evidence_path)
    registry.record_strategy_snapshot(
        StrategyRuntimeObservableSnapshot(
            strategy_name="us_dual_etf_trend",
            strategy_version="0.1.0",
            market="US",
            state="OBSERVING",
            symbols=("SPY", "QQQ"),
            observables={
                "spy_sma_20": Decimal("580.25"),
                "signal_ready": True,
                "warmup_bars": 20,
            },
            last_bar_time=NOW,
            updated_at=NOW,
        )
    )

    snap = registry.snapshot()
    assert snap["read_only"] is True
    assert snap["paper_enabled"] is False
    assert snap["live_enabled"] is False
    assert snap["us_feed"]["evidence_status"] == "VALIDATED"
    assert snap["us_feed"]["outcome"] == "PASSED"
    assert snap["us_feed"]["feed_capability"] == "IEX_LIMITED"
    assert snap["us_feed"]["trading_api_calls"] == 0
    assert len(snap["strategies"]) == 1
    assert snap["strategies"][0]["observables"]["spy_sma_20"] == "580.25"
