"""Read-only Mac-to-Windows QMT gateway contract validation."""

from __future__ import annotations

import asyncio
import json
import os
import ssl
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Protocol
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen
from uuid import UUID

from pydantic import model_validator

from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.execution.paper_feed_models import FeedSealedModel
from quantos.providers.operational_models import OperationalProvider
from quantos.providers.smoke import (
    ProviderSmokeOutcome,
    ProviderSmokeValidationResult,
    SmokeCheckState,
)


class QmtGatewayContractSnapshot(FeedSealedModel):
    gateway_id: UUID
    boot_id: UUID
    sequence: int
    timestamp: UtcDateTime
    provider_connected: bool
    active_subscriptions: tuple[NonEmptyStr, ...]
    health: bool
    ready: bool
    quote_symbols: tuple[NonEmptyStr, ...]
    bar_symbols: tuple[NonEmptyStr, ...]
    latest_market_timestamp: UtcDateTime | None
    trading_functions_present: bool = False

    @model_validator(mode="after")
    def safe_gateway(self) -> "QmtGatewayContractSnapshot":
        if self.sequence < 0 or self.trading_functions_present:
            raise ValueError("QMT_GATEWAY_CONTRACT_UNSAFE")
        return self


class QmtGatewayReadOnlyClient(Protocol):
    @property
    def network_calls(self) -> int: ...

    async def snapshot(
        self, symbols: tuple[str, ...]
    ) -> QmtGatewayContractSnapshot: ...


def _mapping(value: object) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise ValueError("QMT_GATEWAY_RESPONSE_SCHEMA_INVALID")
    return value


class QmtGatewayHttpClient:
    """HTTP GET-only client. It exposes no order, cancel, or account operation."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        expected_gateway_id: UUID,
        security_reference: str,
        timeout_seconds: int = 5,
    ) -> None:
        if not 1 <= port <= 65535 or not host.strip():
            raise ValueError("QMT_GATEWAY_ENDPOINT_INVALID")
        self._base = f"https://{host}:{port}"
        self._gateway_id = expected_gateway_id
        self._token = self._resolve_env_reference(security_reference)
        self._timeout_seconds = timeout_seconds
        self._network_calls = 0

    @property
    def network_calls(self) -> int:
        return self._network_calls

    async def snapshot(
        self, symbols: tuple[str, ...]
    ) -> QmtGatewayContractSnapshot:
        health = _mapping(await asyncio.to_thread(self._get, "/health"))
        ready = _mapping(await asyncio.to_thread(self._get, "/ready"))
        heartbeat = _mapping(await asyncio.to_thread(self._get, "/heartbeat"))
        quote_symbols: list[str] = []
        bar_symbols: list[str] = []
        market_times: list[datetime] = []
        for symbol in symbols:
            query = "?" + urlencode({"symbol": symbol})
            quote = _mapping(await asyncio.to_thread(self._get, "/quote" + query))
            bar = _mapping(await asyncio.to_thread(self._get, "/bar" + query))
            if quote.get("symbol") == symbol:
                quote_symbols.append(symbol)
                market_times.append(self._timestamp(quote.get("timestamp")))
            if bar.get("symbol") == symbol:
                bar_symbols.append(symbol)
                market_times.append(self._timestamp(bar.get("timestamp")))
        gateway_id = UUID(str(heartbeat.get("gateway_id")))
        if gateway_id != self._gateway_id:
            raise ValueError("QMT_GATEWAY_IDENTITY_MISMATCH")
        raw_sequence = heartbeat.get("sequence")
        raw_subscriptions = heartbeat.get("active_subscriptions")
        if not isinstance(raw_sequence, int) or isinstance(raw_sequence, bool):
            raise ValueError("QMT_GATEWAY_RESPONSE_SCHEMA_INVALID")
        if not isinstance(raw_subscriptions, list) or not all(
            isinstance(value, str) for value in raw_subscriptions
        ):
            raise ValueError("QMT_GATEWAY_RESPONSE_SCHEMA_INVALID")
        return QmtGatewayContractSnapshot(
            gateway_id=gateway_id,
            boot_id=UUID(str(heartbeat.get("boot_id"))),
            sequence=raw_sequence,
            timestamp=self._timestamp(heartbeat.get("timestamp")),
            provider_connected=bool(heartbeat.get("provider_connected")),
            active_subscriptions=tuple(raw_subscriptions),
            health=health.get("status") == "ok",
            ready=ready.get("status") == "ready",
            quote_symbols=tuple(quote_symbols),
            bar_symbols=tuple(bar_symbols),
            latest_market_timestamp=max(market_times) if market_times else None,
            trading_functions_present=False,
        )

    def _get(self, path: str) -> object:
        parsed = urlparse(self._base + path)
        if parsed.scheme != "https":
            raise ValueError("QMT_GATEWAY_TLS_REQUIRED")
        request = Request(
            self._base + path,
            headers={"X-QuantOS-Gateway-Token": self._token},
            method="GET",
        )
        self._network_calls += 1
        with urlopen(
            request,
            timeout=self._timeout_seconds,
            context=ssl.create_default_context(),
        ) as response:
            return json.loads(response.read())

    @staticmethod
    def _resolve_env_reference(reference: str) -> str:
        if not reference.startswith("ENV:"):
            raise ValueError("QMT_GATEWAY_SECURITY_REFERENCE_UNSUPPORTED")
        value = os.environ.get(reference.removeprefix("ENV:"))
        if not value:
            raise ValueError("QMT_GATEWAY_SECURITY_REFERENCE_MISSING")
        return value

    @staticmethod
    def _timestamp(value: object) -> datetime:
        if not isinstance(value, str):
            raise ValueError("QMT_GATEWAY_RESPONSE_SCHEMA_INVALID")
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("QMT_GATEWAY_TIMESTAMP_NAIVE")
        return parsed


class QmtGatewayReadOnlyValidator:
    def __init__(
        self,
        *,
        client: QmtGatewayReadOnlyClient,
        expected_gateway_id: UUID,
        clock: Callable[[], datetime],
        freshness_limit: timedelta = timedelta(minutes=15),
    ) -> None:
        self._client = client
        self._expected_gateway_id = expected_gateway_id
        self._clock = clock
        self._freshness_limit = freshness_limit

    async def validate(self) -> ProviderSmokeValidationResult:
        now = self._clock()
        symbols = ("510300.SH", "159915.SZ")
        try:
            first = await self._client.snapshot(symbols)
            second = await self._client.snapshot(symbols)
            complete = (
                first.health
                and first.ready
                and first.provider_connected
                and first.gateway_id == self._expected_gateway_id
                and second.boot_id == first.boot_id
                and second.sequence > first.sequence
                and set(second.active_subscriptions) == set(symbols)
                and set(second.quote_symbols) == set(symbols)
                and set(second.bar_symbols) == set(symbols)
                and second.latest_market_timestamp is not None
                and second.latest_market_timestamp <= now
                and now - second.latest_market_timestamp <= self._freshness_limit
            )
            if not complete:
                raise ValueError("QMT_GATEWAY_READ_ONLY_SMOKE_FAILED")
        except Exception:
            return ProviderSmokeValidationResult(
                provider=OperationalProvider.QMT_GATEWAY,
                validated_at=now,
                configuration_status="CONFIGURED",
                connectivity=SmokeCheckState.FAIL,
                authentication=SmokeCheckState.FAIL,
                capability="QMT_XTDATA_MARKET_DATA_ONLY",
                instruments=(),
                freshness=SmokeCheckState.FAIL,
                mapping=SmokeCheckState.FAIL,
                network_calls=self._client.network_calls,
                outcome=ProviderSmokeOutcome.FAILED,
                reason_codes=("QMT_GATEWAY_READ_ONLY_SMOKE_FAILED",),
            )
        return ProviderSmokeValidationResult(
            provider=OperationalProvider.QMT_GATEWAY,
            validated_at=now,
            configuration_status="CONFIGURED",
            connectivity=SmokeCheckState.PASS,
            authentication=SmokeCheckState.PASS,
            capability="QMT_XTDATA_MARKET_DATA_ONLY",
            instruments=symbols,
            freshness=SmokeCheckState.PASS,
            mapping=SmokeCheckState.PASS,
            network_calls=self._client.network_calls,
            outcome=ProviderSmokeOutcome.PASSED,
            reason_codes=(),
        )
