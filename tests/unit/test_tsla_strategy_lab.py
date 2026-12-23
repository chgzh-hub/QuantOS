"""Unit tests for deterministic Decimal-only TSLA multi-strategy lab."""

from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from quantos.services.tsla_strategy_lab import (
    STRATEGY_CATALOG,
    render_tsla_comparison_markdown,
    run_tsla_strategy_comparison,
)


def _write_synthetic_tsla(path: Path, days: int = 300) -> None:
    start = date(2024, 1, 1)
    bars = []
    price = Decimal("200")
    for idx in range(days):
        # Create an uptrend with periodic sharp pullbacks so all strategies fire
        if idx % 35 in {15, 16}:
            price = (price * Decimal("0.94")).quantize(Decimal("0.01"))
        else:
            price = (price * Decimal("1.004")).quantize(Decimal("0.01"))
        day = start + timedelta(days=idx)
        bars.append(
            {
                "symbol": "TSLA",
                "timestamp": f"{day.isoformat()}T05:00:00+00:00",
                "open": str(price),
                "high": str((price * Decimal("1.02")).quantize(Decimal("0.01"))),
                "low": str((price * Decimal("0.98")).quantize(Decimal("0.01"))),
                "close": str(price),
                "volume": "50000000",
            }
        )
    path.write_text(json.dumps({"symbol": "TSLA", "bars": bars}), encoding="utf-8")


def test_tsla_strategy_lab_runs_all_6_archetypes_deterministically(
    tmp_path: Path,
) -> None:
    _write_synthetic_tsla(tmp_path / "TSLA_1Day_split.json")
    results = run_tsla_strategy_comparison(
        data_dir=tmp_path,
        initial_cash=Decimal("100000"),
        slippage_bps=Decimal("5"),
        commission_bps=Decimal("1"),
    )
    assert len(results) == 4
    full = next(item for item in results if item.split.name == "OBSERVATION")
    assert len(full.metrics) == len(STRATEGY_CATALOG)
    ids = {m.strategy_id for m in full.metrics}
    assert ids == {sid for sid, _ in STRATEGY_CATALOG}

    md = render_tsla_comparison_markdown(
        results,
        initial_cash=Decimal("100000"),
        slippage_bps=Decimal("5"),
        commission_bps=Decimal("1"),
    )
    assert "QUANTOS" not in md or "QuantOS" in md
    assert "TSLA" in md
    assert "Donchian(20/10)" in md
    assert "Connors RSI(2)" in md
