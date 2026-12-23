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
        self.reconnect_count = 0
        self.last_reconnect_at: datetime | None = None
        self._xtdata: Any = None
        self._lock = threading.Lock()

    def start(self) -> None:
        self._xtdata = importlib.import_module("xtquant.xtdata")
        self.loaded = True
        self._xtdata.connect()
        self.connected = True
        self._subscribe_allowed_symbols()

    def _subscribe_allowed_symbols(self) -> None:
        assert self._xtdata is not None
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

    def reconnect_and_resubscribe(self) -> dict[str, object]:
        """Reconnect XtData and resubscribe allowed market-data symbols only."""
        if self._xtdata is None:
            self._xtdata = importlib.import_module("xtquant.xtdata")
            self.loaded = True
        with self._lock:
            old_ids = tuple(self.subscription_ids.values())
            self.subscription_ids.clear()
        for subscription_id in old_ids:
            self._xtdata.unsubscribe_quote(subscription_id)
        self._xtdata.connect()
        self.connected = True
        self._subscribe_allowed_symbols()
        with self._lock:
            self.reconnect_count += 1
            self.last_reconnect_at = _now()
            self.sequence += 1
        return self.diagnostics()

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

    def diagnostics(self) -> dict[str, object]:
        """Return sanitized runtime diagnostics without secrets or raw payloads."""
        required = set(self.config.allowed_symbols)
        with self._lock:
            active = {symbol for symbol, _ in self.subscription_ids}
            quote_symbols = sorted(self.quotes.keys())
            bar_symbols = sorted(self.bars.keys())
            last_source_at = self.last_source_at
            reconnect_count = self.reconnect_count
            last_reconnect_at = self.last_reconnect_at
            sequence = self.sequence
        age_seconds = (
            round((_now() - last_source_at).total_seconds(), 3)
            if last_source_at is not None
            else None
        )
        return {
            "gateway_id": str(self.config.gateway_id),
            "boot_id": str(self.boot_id),
            "protocol_version": self.config.protocol_version,
            "xtdata_loaded": self.loaded,
            "provider_connected": self.connected,
            "ready": self.ready()["status"] == "ready",
            "sequence": sequence,
            "active_subscriptions": sorted(active),
            "missing_subscriptions": sorted(required - active),
            "quote_symbols": quote_symbols,
            "bar_symbols": bar_symbols,
            "reconnect_count": reconnect_count,
            "last_reconnect_at": (
                last_reconnect_at.isoformat() if last_reconnect_at is not None else None
            ),
            "last_source_age_seconds": age_seconds,
            "trading_functions_enabled": False,
        }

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
