"""Alpaca market-data-only smoke validator with a hard trading-endpoint guard."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Literal, Protocol, Self, cast
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from pydantic import BeforeValidator, Field, model_validator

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

_EXPECTED_SYMBOLS = ("SPY", "QQQ")
_MARKET_DATA_HOST = "data.alpaca.markets"
_TRADING_API_HOSTS = frozenset({"api.alpaca.markets", "paper-api.alpaca.markets"})
_FEED_QUERY_VALUES = {
    AlpacaFeedClass.IEX_LIMITED: "iex",
    AlpacaFeedClass.SIP_CONSOLIDATED: "sip",
}


class AlpacaSmokeAuthenticationError(RuntimeError):
    """Sanitized Market Data authentication failure."""


class AlpacaSmokeFeedPermissionError(RuntimeError):
    """Sanitized Market Data feed-entitlement failure."""


class AlpacaSmokeRequestError(RuntimeError):
    """Sanitized Market Data transport or HTTP failure."""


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


class AlpacaSmokeValidationReport(FeedSealedModel):
    """Step-level sanitized evidence; never retains a request or raw response."""

    result: ProviderSmokeValidationResult
    quote_check: SmokeCheckState
    bar_check: SmokeCheckState
    quote_instruments: tuple[NonEmptyStr, ...]
    bar_instruments: tuple[NonEmptyStr, ...]
    raw_payload_retained: Literal[False] = False
    secret_values_retained: Literal[False] = False

    @model_validator(mode="after")
    def step_evidence_is_consistent(self) -> Self:
        expected = set(_EXPECTED_SYMBOLS)
        quote_passed = (
            self.quote_check is SmokeCheckState.PASS
            and set(self.quote_instruments) == expected
            and len(self.quote_instruments) == len(expected)
        )
        bar_passed = (
            self.bar_check is SmokeCheckState.PASS
            and set(self.bar_instruments) == expected
            and len(self.bar_instruments) == len(expected)
        )
        if self.quote_check is SmokeCheckState.PASS and not quote_passed:
            raise ValueError("ALPACA_QUOTE_STEP_EVIDENCE_INVALID")
        if self.bar_check is SmokeCheckState.PASS and not bar_passed:
            raise ValueError("ALPACA_BAR_STEP_EVIDENCE_INVALID")
        if self.result.outcome is ProviderSmokeOutcome.PASSED and not (
            quote_passed and bar_passed
        ):
            raise ValueError("ALPACA_SMOKE_STEP_EVIDENCE_INCOMPLETE")
        return self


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
        if parsed.hostname in _TRADING_API_HOSTS:
            raise ValueError("ALPACA_TRADING_ENDPOINT_REJECTED")
        try:
            port = parsed.port
        except ValueError as exc:
            raise ValueError("ALPACA_MARKET_DATA_ENDPOINT_INVALID") from exc
        if (
            parsed.scheme != "https"
            or parsed.hostname != _MARKET_DATA_HOST
            or port not in {None, 443}
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or bool(parsed.params or parsed.query or parsed.fragment)
        ):
            raise ValueError("ALPACA_MARKET_DATA_ENDPOINT_INVALID")
        if feed not in _FEED_QUERY_VALUES:
            raise ValueError("ALPACA_FEED_SELECTION_REQUIRED")
        self._endpoint = f"https://{_MARKET_DATA_HOST}"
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
            self._get, "/v2/stocks/quotes/latest", symbols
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
        payload = await asyncio.to_thread(
            self._get, "/v2/stocks/bars/latest", symbols
        )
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
        feed = _FEED_QUERY_VALUES[self._feed]
        url = self._endpoint + path + "?" + urlencode(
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
        try:
            with urlopen(  # noqa: S310
                request, timeout=self._timeout_seconds
            ) as response:
                return json.loads(response.read(), parse_float=Decimal)
        except HTTPError as exc:
            if exc.code == 401:
                raise AlpacaSmokeAuthenticationError(
                    "ALPACA_MARKET_DATA_AUTHENTICATION_FAILED"
                ) from None
            if exc.code == 403:
                raise AlpacaSmokeFeedPermissionError(
                    "ALPACA_MARKET_DATA_FEED_PERMISSION_FAILED"
                ) from None
            raise AlpacaSmokeRequestError(
                "ALPACA_MARKET_DATA_HTTP_REQUEST_FAILED"
            ) from None
        except (TimeoutError, URLError, OSError):
            raise AlpacaSmokeRequestError(
                "ALPACA_MARKET_DATA_TRANSPORT_FAILED"
            ) from None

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
        if feed not in _FEED_QUERY_VALUES:
            raise ValueError("ALPACA_FEED_SELECTION_REQUIRED")
        self._client = client
        self._feed = feed
        self._clock = clock
        self._freshness_limit = freshness_limit

    async def validate(self) -> ProviderSmokeValidationResult:
        return (await self.validate_report()).result

    async def validate_report(self) -> AlpacaSmokeValidationReport:
        validated_at = self._clock()
        symbols = _EXPECTED_SYMBOLS
        try:
            quotes = await self._client.latest_quotes(symbols)
        except AlpacaSmokeAuthenticationError:
            return self._failed_report(
                validated_at=validated_at,
                connectivity=SmokeCheckState.PASS,
                authentication=SmokeCheckState.FAIL,
                quote_check=SmokeCheckState.FAIL,
                bar_check=SmokeCheckState.NOT_RUN,
                reason_code="ALPACA_MARKET_DATA_AUTHENTICATION_FAILED",
            )
        except AlpacaSmokeFeedPermissionError:
            return self._failed_report(
                validated_at=validated_at,
                connectivity=SmokeCheckState.PASS,
                authentication=SmokeCheckState.PASS,
                quote_check=SmokeCheckState.FAIL,
                bar_check=SmokeCheckState.NOT_RUN,
                reason_code="ALPACA_MARKET_DATA_FEED_PERMISSION_FAILED",
            )
        except AlpacaSmokeRequestError:
            return self._failed_report(
                validated_at=validated_at,
                connectivity=SmokeCheckState.FAIL,
                authentication=SmokeCheckState.NOT_RUN,
                quote_check=SmokeCheckState.FAIL,
                bar_check=SmokeCheckState.NOT_RUN,
                reason_code="ALPACA_QUOTE_REQUEST_FAILED",
            )
        except Exception:
            return self._failed_report(
                validated_at=validated_at,
                connectivity=SmokeCheckState.PASS,
                authentication=SmokeCheckState.PASS,
                quote_check=SmokeCheckState.FAIL,
                bar_check=SmokeCheckState.NOT_RUN,
                reason_code="ALPACA_QUOTE_RESPONSE_INVALID",
            )

        quote_instruments = tuple(item.symbol for item in quotes)
        if quote_instruments != symbols:
            return self._failed_report(
                validated_at=validated_at,
                connectivity=SmokeCheckState.PASS,
                authentication=SmokeCheckState.PASS,
                quote_check=SmokeCheckState.FAIL,
                bar_check=SmokeCheckState.NOT_RUN,
                quote_instruments=quote_instruments,
                mapping=SmokeCheckState.FAIL,
                reason_code="ALPACA_QUOTE_MAPPING_MISMATCH",
            )

        try:
            bars = await self._client.latest_bars(symbols)
        except AlpacaSmokeFeedPermissionError:
            return self._failed_report(
                validated_at=validated_at,
                connectivity=SmokeCheckState.PASS,
                authentication=SmokeCheckState.PASS,
                quote_check=SmokeCheckState.PASS,
                bar_check=SmokeCheckState.FAIL,
                quote_instruments=quote_instruments,
                reason_code="ALPACA_BAR_FEED_PERMISSION_FAILED",
            )
        except (AlpacaSmokeAuthenticationError, AlpacaSmokeRequestError):
            return self._failed_report(
                validated_at=validated_at,
                connectivity=SmokeCheckState.FAIL,
                authentication=SmokeCheckState.PASS,
                quote_check=SmokeCheckState.PASS,
                bar_check=SmokeCheckState.FAIL,
                quote_instruments=quote_instruments,
                reason_code="ALPACA_BAR_REQUEST_FAILED",
            )
        except Exception:
            return self._failed_report(
                validated_at=validated_at,
                connectivity=SmokeCheckState.PASS,
                authentication=SmokeCheckState.PASS,
                quote_check=SmokeCheckState.PASS,
                bar_check=SmokeCheckState.FAIL,
                quote_instruments=quote_instruments,
                reason_code="ALPACA_BAR_RESPONSE_INVALID",
            )

        bar_instruments = tuple(item.symbol for item in bars)
        if bar_instruments != symbols:
            return self._failed_report(
                validated_at=validated_at,
                connectivity=SmokeCheckState.PASS,
                authentication=SmokeCheckState.PASS,
                quote_check=SmokeCheckState.PASS,
                bar_check=SmokeCheckState.FAIL,
                quote_instruments=quote_instruments,
                bar_instruments=bar_instruments,
                mapping=SmokeCheckState.FAIL,
                reason_code="ALPACA_BAR_MAPPING_MISMATCH",
            )

        quote_times = tuple(item.timestamp for item in quotes)
        bar_times = tuple(item.timestamp for item in bars)
        if not self._fresh(quote_times, validated_at):
            return self._failed_report(
                validated_at=validated_at,
                connectivity=SmokeCheckState.PASS,
                authentication=SmokeCheckState.PASS,
                quote_check=SmokeCheckState.PASS,
                bar_check=SmokeCheckState.PASS,
                quote_instruments=quote_instruments,
                bar_instruments=bar_instruments,
                mapping=SmokeCheckState.PASS,
                freshness=SmokeCheckState.FAIL,
                reason_code="ALPACA_QUOTE_FRESHNESS_FAILED",
            )
        if not self._fresh(bar_times, validated_at):
            return self._failed_report(
                validated_at=validated_at,
                connectivity=SmokeCheckState.PASS,
                authentication=SmokeCheckState.PASS,
                quote_check=SmokeCheckState.PASS,
                bar_check=SmokeCheckState.PASS,
                quote_instruments=quote_instruments,
                bar_instruments=bar_instruments,
                mapping=SmokeCheckState.PASS,
                freshness=SmokeCheckState.FAIL,
                reason_code="ALPACA_BAR_FRESHNESS_FAILED",
            )

        result = ProviderSmokeValidationResult(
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
        return AlpacaSmokeValidationReport(
            result=result,
            quote_check=SmokeCheckState.PASS,
            bar_check=SmokeCheckState.PASS,
            quote_instruments=quote_instruments,
            bar_instruments=bar_instruments,
        )

    def _failed_report(
        self,
        *,
        validated_at: datetime,
        connectivity: SmokeCheckState,
        authentication: SmokeCheckState,
        quote_check: SmokeCheckState,
        bar_check: SmokeCheckState,
        reason_code: str,
        quote_instruments: tuple[str, ...] = (),
        bar_instruments: tuple[str, ...] = (),
        freshness: SmokeCheckState = SmokeCheckState.NOT_RUN,
        mapping: SmokeCheckState = SmokeCheckState.NOT_RUN,
    ) -> AlpacaSmokeValidationReport:
        result = ProviderSmokeValidationResult(
            provider=OperationalProvider.ALPACA_MARKET_DATA,
            validated_at=validated_at,
            configuration_status="CONFIGURED",
            connectivity=connectivity,
            authentication=authentication,
            capability=self._feed.value,
            instruments=(),
            freshness=freshness,
            mapping=mapping,
            network_calls=self._client.network_calls,
            outcome=ProviderSmokeOutcome.FAILED,
            reason_codes=(reason_code,),
        )
        return AlpacaSmokeValidationReport(
            result=result,
            quote_check=quote_check,
            bar_check=bar_check,
            quote_instruments=quote_instruments,
            bar_instruments=bar_instruments,
        )

    def _fresh(self, timestamps: tuple[datetime, ...], now: datetime) -> bool:
        return bool(timestamps) and all(
            timestamp <= now and now - timestamp <= self._freshness_limit
            for timestamp in timestamps
        )
