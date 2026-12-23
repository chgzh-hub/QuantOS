"""Unit tests for US predeclared watchlist batch downloader."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Literal

from quantos.providers.alpaca.read_only_validator import AlpacaSmokeBar
from quantos.services.us_watchlist_downloader import (
    DEFAULT_US_WATCHLIST_SYMBOLS,
    download_us_watchlist_history,
)


class _FakePaginatedClient:
    def __init__(self) -> None:
        self._calls = 0

    @property
    def network_calls(self) -> int:
        return self._calls

    async def historical_bars_paginated(
        self,
        symbol: str,
        *,
        start: datetime,
        end: datetime | None = None,
        timeframe: Literal["1Day", "1Min"] = "1Day",
        adjustment: Literal["raw", "split"] = "raw",
        page_limit: int = 1000,
        max_pages: int = 50,
    ) -> tuple[AlpacaSmokeBar, ...]:
        self._calls += 1
        if symbol == "CRCL":
            return (
                AlpacaSmokeBar(
                    symbol="CRCL",
                    timestamp=datetime(2025, 6, 5, 4, 0, tzinfo=timezone.utc),
                    open=Decimal("69.00"),
                    high=Decimal("103.75"),
                    low=Decimal("64.00"),
                    close=Decimal("83.23"),
                    volume=Decimal("45000000"),
                ),
            )
        return (
            AlpacaSmokeBar(
                symbol=symbol,
                timestamp=datetime(2026, 12, 22, 5, 0, tzinfo=timezone.utc),
                open=Decimal("100.00"),
                high=Decimal("102.00"),
                low=Decimal("99.50"),
                close=Decimal("101.25"),
                volume=Decimal("1000000"),
            ),
        )


def test_default_watchlist_contains_all_11_user_symbols() -> None:
    assert len(DEFAULT_US_WATCHLIST_SYMBOLS) == 11
    assert set(DEFAULT_US_WATCHLIST_SYMBOLS) == {
        "AAPL",
        "MSFT",
        "GOOGL",
        "AMZN",
        "NVDA",
        "META",
        "TSLA",
        "PDD",
        "CRCL",
        "NBIS",
        "BRK.B",
    }


def test_download_us_watchlist_history_writes_files_and_manifest(
    tmp_path: Path,
) -> None:
    client = _FakePaginatedClient()
    manifest = asyncio.run(
        download_us_watchlist_history(
            client=client,
            symbols=("NVDA", "BRK.B", "CRCL"),
            output_dir=tmp_path,
        )
    )
    assert manifest["trading_api_calls"] == 0
    assert manifest["network_calls"] == 3
    assert (tmp_path / "manifest.json").exists()
    assert (tmp_path / "BRK_B_1Day.json").exists()
    brk_data = json.loads((tmp_path / "BRK_B_1Day.json").read_text(encoding="utf-8"))
    assert brk_data["symbol"] == "BRK.B"
    assert brk_data["bar_count"] == 1
    assert brk_data["bars"][0]["close"] == "101.25"
