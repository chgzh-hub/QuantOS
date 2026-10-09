"""XtData-only runtime. No strategy, risk, execution, account, or order API."""

from __future__ import annotations

import hashlib
import importlib
import json
import threading
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from .config import GatewayConfig


def _now() -> datetime:
    return datetime.now(timezone.utc)


class XtDataRuntime:
    def __init__(self, config: GatewayConfig) -> None:
        self.config = config
        self.boot_id: UUID = uuid4()
        self.sequence = 0
        self.loaded = False
        self.connected = False
        self.subscription_ids: dict[tuple[str, str], int] = {}
        self.quotes: dict[str, dict[str, object]] = {}
        self.bars: dict[str, dict[str, object]] = {}
        self.last_source_at: datetime | None = None
        self._xtdata: Any = None
        self._lock = threading.Lock()

    def start(self) -> None:
        self._xtdata = importlib.import_module("xtquant.xtdata")
        self.loaded = True
        self._xtdata.connect()
        self.connected = True
        for symbol in self.config.allowed_symbols:
            tick_id = self._xtdata.subscribe_quote(
                symbol,
                period="tick",
                callback=lambda payload, item=symbol: self._on_quote(item, payload),
            )
            bar_id = self._xtdata.subscribe_quote(
                symbol,
                period="1m",
                callback=lambda payload, item=symbol: self._on_bar(item, payload),
            )
            self.subscription_ids[(symbol, "tick")] = int(tick_id)
            self.subscription_ids[(symbol, "1m")] = int(bar_id)

    def stop(self) -> None:
        if self._xtdata is not None:
            for subscription_id in tuple(self.subscription_ids.values()):
                self._xtdata.unsubscribe_quote(subscription_id)
        self.subscription_ids.clear()
        self.connected = False

    def _on_quote(self, symbol: str, payload: object) -> None:
        row = payload if isinstance(payload, dict) else {}
        timestamp = _now()
        normalized = {
            "symbol": symbol,
            "timestamp": timestamp.isoformat(),
            "last": row.get("lastPrice"),
            "bid": row.get("bidPrice"),
            "ask": row.get("askPrice"),
            "volume": row.get("volume"),
        }
        with self._lock:
            self.sequence += 1
            self.quotes[symbol] = normalized
            self.last_source_at = timestamp

    def _on_bar(self, symbol: str, payload: object) -> None:
        row = payload if isinstance(payload, dict) else {}
        timestamp = _now()
        normalized = {
            "symbol": symbol,
            "timestamp": timestamp.isoformat(),
            "timeframe": "1m",
            "open": row.get("open"),
            "high": row.get("high"),
            "low": row.get("low"),
            "close": row.get("close"),
            "volume": row.get("volume"),
        }
        with self._lock:
            self.sequence += 1
            self.bars[symbol] = normalized
            self.last_source_at = timestamp

    def health(self) -> dict[str, object]:
        return {
            "status": "ok",
            "xtdata_loaded": self.loaded,
            "provider_connected": self.connected,
        }

    def ready(self) -> dict[str, object]:
        required = set(self.config.allowed_symbols)
        active = {symbol for symbol, _ in self.subscription_ids}
        fresh = (
            self.last_source_at is not None
            and _now() - self.last_source_at
            <= timedelta(seconds=self.config.heartbeat_interval_seconds * 3)
        )
        ready = (
            self.loaded
            and self.connected
            and active == required
            and required <= self.quotes.keys()
            and required <= self.bars.keys()
            and fresh
        )
        return {"status": "ready" if ready else "not_ready"}

    def heartbeat(self) -> dict[str, object]:
        with self._lock:
            self.sequence += 1
            sequence = self.sequence
        payload: dict[str, object] = {
            "gateway_id": str(self.config.gateway_id),
            "boot_id": str(self.boot_id),
            "sequence": sequence,
            "timestamp": _now().isoformat(),
            "provider_connected": self.connected,
            "active_subscriptions": sorted(
                {symbol for symbol, _ in self.subscription_ids}
            ),
            "protocol_version": self.config.protocol_version,
        }
        payload["hash"] = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        return payload

    def quote(self, symbol: str) -> dict[str, object] | None:
        self._require_symbol(symbol)
        return self.quotes.get(symbol)

    def bar(self, symbol: str) -> dict[str, object] | None:
        self._require_symbol(symbol)
        return self.bars.get(symbol)

    def _require_symbol(self, symbol: str) -> None:
        if symbol not in self.config.allowed_symbols:
            raise ValueError("QMT_GATEWAY_SYMBOL_NOT_ALLOWED")
