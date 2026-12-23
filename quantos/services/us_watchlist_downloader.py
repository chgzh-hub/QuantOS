"""Read-only US research watchlist batch downloader (Alpaca raw market data).

Downloads historical raw OHLCV daily bars for the user-predeclared US research
watchlist into `data/raw/us_watchlist/` (gitignored) without ever calling any
Trading API endpoint or retaining credentials.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Protocol

from quantos.providers.alpaca.read_only_validator import AlpacaSmokeBar

DEFAULT_US_WATCHLIST_DIR = Path("data/raw/us_watchlist")

# User-predeclared US research watchlist (Magnificent 7 + PDD, CRCL, NBIS, BRK.B)
DEFAULT_US_WATCHLIST_SYMBOLS: tuple[str, ...] = (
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
)


class PaginatedBarsClient(Protocol):
    @property
    def network_calls(self) -> int: ...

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
    ) -> tuple[AlpacaSmokeBar, ...]: ...


def _serialize_bar(bar: AlpacaSmokeBar) -> dict[str, str]:
    return {
        "symbol": bar.symbol,
        "timestamp": bar.timestamp.isoformat(),
        "open": str(bar.open),
        "high": str(bar.high),
        "low": str(bar.low),
        "close": str(bar.close),
        "volume": str(bar.volume),
    }


async def download_us_watchlist_history(
    *,
    client: PaginatedBarsClient,
    symbols: Sequence[str] = DEFAULT_US_WATCHLIST_SYMBOLS,
    start: datetime = datetime(2020, 1, 1, tzinfo=timezone.utc),
    end: datetime | None = None,
    timeframe: Literal["1Day", "1Min"] = "1Day",
    adjustment: Literal["raw", "split"] = "raw",
    output_dir: Path = DEFAULT_US_WATCHLIST_DIR,
) -> dict[str, object]:
    """Download bars for each predeclared US symbol; split-adjusted stays separate."""
    output_dir.mkdir(parents=True, exist_ok=True)
    summary_rows: list[dict[str, object]] = []
    downloaded_at = datetime.now(timezone.utc)
    suffix = "" if adjustment == "raw" else f"_{adjustment}"

    for raw_symbol in symbols:
        symbol = raw_symbol.strip().upper()
        if not symbol:
            continue
        try:
            bars = await client.historical_bars_paginated(
                symbol,
                start=start,
                end=end,
                timeframe=timeframe,
                adjustment=adjustment,
            )
            file_name = f"{symbol.replace('.', '_')}_{timeframe}{suffix}.json"
            out_file = output_dir / file_name
            payload = {
                "schema": "quantos.raw_us_watchlist_bars.v1"
                if adjustment == "raw"
                else "quantos.split_adjusted_us_watchlist_bars.v1",
                "symbol": symbol,
                "timeframe": timeframe,
                "adjustment": adjustment,
                "provider_adjusted_not_raw": adjustment != "raw",
                "downloaded_at": downloaded_at.isoformat(),
                "bar_count": len(bars),
                "start_timestamp": bars[0].timestamp.isoformat() if bars else None,
                "end_timestamp": bars[-1].timestamp.isoformat() if bars else None,
                "trading_api_calls": 0,
                "bars": [_serialize_bar(item) for item in bars],
            }
            out_file.write_text(
                json.dumps(payload, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            summary_rows.append(
                {
                    "symbol": symbol,
                    "status": "OK" if bars else "EMPTY",
                    "bar_count": len(bars),
                    "start_date": str(bars[0].timestamp.date()) if bars else None,
                    "end_date": str(bars[-1].timestamp.date()) if bars else None,
                    "file": str(out_file),
                }
            )
        except Exception as exc:
            summary_rows.append(
                {
                    "symbol": symbol,
                    "status": "FAILED",
                    "bar_count": 0,
                    "error": type(exc).__name__,
                }
            )

    manifest: dict[str, object] = {
        "schema": "quantos.us_watchlist_manifest.v1",
        "downloaded_at": downloaded_at.isoformat(),
        "timeframe": timeframe,
        "adjustment": adjustment,
        "provider_adjusted_not_raw": adjustment != "raw",
        "requested_start": start.isoformat(),
        "requested_end": end.isoformat() if end is not None else None,
        "network_calls": client.network_calls,
        "trading_api_calls": 0,
        "symbols": summary_rows,
    }
    manifest_name = "manifest.json" if adjustment == "raw" else f"manifest{suffix}.json"
    manifest_path = output_dir / manifest_name
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest
