"""Alpaca market-data-only smoke validator with a hard trading-endpoint guard."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Protocol, cast
from urllib.parse import urlencode, urljoin, urlparse
from urllib.request import Request, urlopen

from pydantic import BeforeValidator, Field

from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.execution.paper_feed_models import FeedSealedModel
from quantos.providers.alpaca.adapter import AlpacaCredentials, AlpacaFeedClass
from quantos.providers.operational_models import OperationalProvider
from quantos.providers.smoke import (
    ProviderSmokeOutcome,
    ProviderSmokeValidationResult,
    SmokeCheckState,
)


def _decimal_not_float(value: object) -> object:
    if isinstance(value, (float, bool)):
        raise ValueError("ALPACA_SMOKE_SCHEMA_INVALID")
    return value


PositiveDecimal = Annotated[
    Decimal, BeforeValidator(_decimal_not_float), Field(gt=0, allow_inf_nan=False)
]
NonNegativeDecimal = Annotated[
    Decimal, BeforeValidator(_decimal_not_float), Field(ge=0, allow_inf_nan=False)
]


class AlpacaSmokeQuote(FeedSealedModel):
    symbol: NonEmptyStr
    timestamp: UtcDateTime
    bid: PositiveDecimal
    ask: PositiveDecimal


class AlpacaSmokeBar(FeedSealedModel):
    symbol: NonEmptyStr
    timestamp: UtcDateTime
    open: PositiveDecimal
    high: PositiveDecimal
    low: PositiveDecimal
    close: PositiveDecimal
    volume: NonNegativeDecimal


class AlpacaReadOnlyClient(Protocol):
    @property
    def network_calls(self) -> int: ...

    async def latest_quotes(
        self, symbols: tuple[str, ...]
    ) -> tuple[AlpacaSmokeQuote, ...]: ...

    async def latest_bars(
        self, symbols: tuple[str, ...]
    ) -> tuple[AlpacaSmokeBar, ...]: ...


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("ALPACA_SMOKE_SCHEMA_INVALID")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("ALPACA_SMOKE_TIMESTAMP_NAIVE")
    return parsed.astimezone(timezone.utc)


def _decimal(value: object) -> Decimal:
    if isinstance(value, (bool, float)) or value is None:
        raise ValueError("ALPACA_SMOKE_SCHEMA_INVALID")
    return Decimal(str(value))


class AlpacaMarketDataHttpClient:
    """Small HTTPS client that has no account, order, or trading methods."""

    def __init__(
        self,
        *,
        endpoint: str,
        feed: AlpacaFeedClass,
        credentials: AlpacaCredentials,
        timeout_seconds: int = 10,
    ) -> None:
        parsed = urlparse(endpoint)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("ALPACA_MARKET_DATA_ENDPOINT_INVALID")
        if parsed.hostname == "api.alpaca.markets":
            raise ValueError("ALPACA_TRADING_ENDPOINT_REJECTED")
        if feed not in {AlpacaFeedClass.IEX_LIMITED, AlpacaFeedClass.SIP_CONSOLIDATED}:
            raise ValueError("ALPACA_FEED_SELECTION_REQUIRED")
        self._endpoint = endpoint.rstrip("/") + "/"
        self._feed = feed
        self._credentials = credentials
        self._timeout_seconds = timeout_seconds
        self._network_calls = 0

    @property
    def network_calls(self) -> int:
        return self._network_calls

    async def latest_quotes(
        self, symbols: tuple[str, ...]
    ) -> tuple[AlpacaSmokeQuote, ...]:
        payload = await asyncio.to_thread(
            self._get, "v2/stocks/quotes/latest", symbols
        )
        rows = self._object_map(payload, "quotes")
        return tuple(
            AlpacaSmokeQuote(
                symbol=symbol,
                timestamp=_timestamp(row.get("t")),
                bid=_decimal(row.get("bp")),
                ask=_decimal(row.get("ap")),
            )
            for symbol, row in self._ordered_rows(rows, symbols)
        )

    async def latest_bars(
        self, symbols: tuple[str, ...]
    ) -> tuple[AlpacaSmokeBar, ...]:
        payload = await asyncio.to_thread(self._get, "v2/stocks/bars/latest", symbols)
        rows = self._object_map(payload, "bars")
        return tuple(
            AlpacaSmokeBar(
                symbol=symbol,
                timestamp=_timestamp(row.get("t")),
                open=_decimal(row.get("o")),
                high=_decimal(row.get("h")),
                low=_decimal(row.get("l")),
                close=_decimal(row.get("c")),
                volume=_decimal(row.get("v")),
            )
            for symbol, row in self._ordered_rows(rows, symbols)
        )

    def _get(self, path: str, symbols: tuple[str, ...]) -> object:
        feed = "iex" if self._feed is AlpacaFeedClass.IEX_LIMITED else "sip"
        url = urljoin(self._endpoint, path) + "?" + urlencode(
            {"symbols": ",".join(symbols), "feed": feed}
        )
        request = Request(
            url,
            headers={
                "APCA-API-KEY-ID": self._credentials.api_key.get_secret_value(),
                "APCA-API-SECRET-KEY": self._credentials.api_secret.get_secret_value(),
                "Accept": "application/json",
            },
            method="GET",
        )
        self._network_calls += 1
        with urlopen(request, timeout=self._timeout_seconds) as response:  # noqa: S310
            return json.loads(response.read())

    @staticmethod
    def _object_map(payload: object, key: str) -> Mapping[str, object]:
        if not isinstance(payload, dict) or not isinstance(payload.get(key), dict):
            raise ValueError("ALPACA_SMOKE_SCHEMA_INVALID")
        return cast(dict[str, object], payload[key])

    @staticmethod
    def _ordered_rows(
        rows: Mapping[str, object], symbols: tuple[str, ...]
    ) -> tuple[tuple[str, Mapping[str, object]], ...]:
        result: list[tuple[str, Mapping[str, object]]] = []
        for symbol in symbols:
            row = rows.get(symbol)
            if not isinstance(row, dict):
                raise ValueError("ALPACA_SMOKE_SYMBOL_MISSING")
            result.append((symbol, row))
        return tuple(result)


class AlpacaReadOnlyValidator:
    def __init__(
        self,
        *,
        client: AlpacaReadOnlyClient,
        feed: AlpacaFeedClass,
        clock: Callable[[], datetime],
        freshness_limit: timedelta = timedelta(days=7),
    ) -> None:
        if feed not in {AlpacaFeedClass.IEX_LIMITED, AlpacaFeedClass.SIP_CONSOLIDATED}:
            raise ValueError("ALPACA_FEED_SELECTION_REQUIRED")
        self._client = client
        self._feed = feed
        self._clock = clock
        self._freshness_limit = freshness_limit

    async def validate(self) -> ProviderSmokeValidationResult:
        validated_at = self._clock()
        symbols = ("SPY", "QQQ")
        try:
            quotes = await self._client.latest_quotes(symbols)
            bars = await self._client.latest_bars(symbols)
            observed = {item.symbol for item in quotes} | {
                item.symbol for item in bars
            }
            if observed != set(symbols) or len(quotes) != 2 or len(bars) != 2:
                raise ValueError("ALPACA_SMOKE_MAPPING_MISMATCH")
            timestamps = tuple(item.timestamp for item in (*quotes, *bars))
            if any(
                timestamp > validated_at
                or validated_at - timestamp > self._freshness_limit
                for timestamp in timestamps
            ):
                raise ValueError("ALPACA_SMOKE_STALE_MARKET_DATA")
        except Exception:
            return ProviderSmokeValidationResult(
                provider=OperationalProvider.ALPACA_MARKET_DATA,
                validated_at=validated_at,
                configuration_status="CONFIGURED",
                connectivity=SmokeCheckState.FAIL,
                authentication=SmokeCheckState.FAIL,
                capability=self._feed.value,
                instruments=(),
                freshness=SmokeCheckState.FAIL,
                mapping=SmokeCheckState.FAIL,
                network_calls=self._client.network_calls,
                outcome=ProviderSmokeOutcome.FAILED,
                reason_codes=("ALPACA_READ_ONLY_SMOKE_FAILED",),
            )
        return ProviderSmokeValidationResult(
            provider=OperationalProvider.ALPACA_MARKET_DATA,
            validated_at=validated_at,
            configuration_status="CONFIGURED",
            connectivity=SmokeCheckState.PASS,
            authentication=SmokeCheckState.PASS,
            capability=self._feed.value,
            instruments=symbols,
            freshness=SmokeCheckState.PASS,
            mapping=SmokeCheckState.PASS,
            network_calls=self._client.network_calls,
            outcome=ProviderSmokeOutcome.PASSED,
            reason_codes=(),
        )
