"""Unit tests for deterministic Decimal-only US watchlist research backtest."""

from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from quantos.services.us_watchlist_backtest import (
    render_watchlist_backtest_markdown,
    run_us_watchlist_backtest,
)


def _write_bars(
    path: Path,
    symbol: str,
    start: date,
    closes: list[Decimal],
) -> None:
    bars = []
    for idx, close in enumerate(closes):
        day = start + timedelta(days=idx)
        bars.append(
            {
                "symbol": symbol,
                "timestamp": f"{day.isoformat()}T05:00:00+00:00",
                "open": str(close),
                "high": str(close + Decimal("1")),
                "low": str(close - Decimal("1")),
                "close": str(close),
                "volume": "1000000",
            }
        )
    path.write_text(
        json.dumps({"symbol": symbol, "bars": bars}),
        encoding="utf-8",
    )


def test_raw_unadjusted_split_fails_closed(tmp_path: Path) -> None:
    closes = [Decimal("400")] * 70 + [Decimal("100")] * 20
    _write_bars(tmp_path / "NVDA_1Day.json", "NVDA", date(2021, 1, 1), closes)
    results = run_us_watchlist_backtest(
        symbols=("NVDA",),
        data_dir=tmp_path,
        adjustment="raw",
    )
    assert len(results) == 1
    assert results[0].status == "BLOCKED_RAW_SPLIT"
    assert results[0].splits == ()


def test_split_adjusted_backtest_produces_deterministic_benchmark_comparison(
    tmp_path: Path,
) -> None:
    # Rising prices over 90 days in CRCL observation window
    closes = [Decimal("50") + Decimal(idx) for idx in range(90)]
    _write_bars(
        tmp_path / "CRCL_1Day_split.json",
        "CRCL",
        date(2025, 6, 5),
        closes,
    )
    results = run_us_watchlist_backtest(
        symbols=("CRCL",),
        data_dir=tmp_path,
        adjustment="split",
        initial_cash=Decimal("100000"),
        slippage_bps=Decimal("5"),
        commission_bps=Decimal("1"),
    )
    assert len(results) == 1
    res = results[0]
    assert res.status == "OK"
    assert len(res.splits) == 1
    cmp = res.splits[0]
    assert cmp.split.name == "OBSERVATION"
    assert cmp.strategy.trades >= 1
    assert cmp.strategy.total_cost > Decimal("0")
    assert cmp.benchmark.trades == 1
    assert cmp.strategy.total_return_pct > Decimal("0")
    assert cmp.benchmark.total_return_pct > Decimal("0")

    md = render_watchlist_backtest_markdown(
        results,
        adjustment="split",
        initial_cash=Decimal("100000"),
        slippage_bps=Decimal("5"),
        commission_bps=Decimal("1"),
    )
    assert "CRCL" in md
    assert "Buy & Hold" in md
