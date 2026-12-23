"""Alpaca Market Data-only smoke validation.

The HTTP client deliberately exposes no account, order, or trading operation.
Bulk responses are parsed per requested symbol so one malformed row cannot hide
valid evidence for another symbol.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Annotated, Literal, Protocol, Self, TypeAlias, cast
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from pydantic import BeforeValidator, Field, ValidationError, model_validator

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


class QuoteSideAvailability(StrEnum):
    BOTH_SIDES = "BOTH_SIDES"
    BID_ONLY = "BID_ONLY"
    ASK_ONLY = "ASK_ONLY"
    NO_VALID_SIDES = "NO_VALID_SIDES"


class AlpacaSmokeAuthenticationError(RuntimeError):
    """Sanitized Market Data authentication failure."""


class AlpacaSmokeFeedPermissionError(RuntimeError):
    """Sanitized Market Data feed-entitlement failure."""


class AlpacaSmokeRequestError(RuntimeError):
    """Sanitized Market Data transport or HTTP failure."""


class AlpacaSmokeContainerError(ValueError):
    """Sanitized structural failure for a bulk response container."""

    def __init__(self, reason_code: str) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code)


class AlpacaSmokeQuote(FeedSealedModel):
    """Provider evidence DTO; not a tradable/core quote domain object."""

    symbol: NonEmptyStr
    timestamp: UtcDateTime
    bid: NonNegativeDecimal
    ask: NonNegativeDecimal
    bid_size: NonNegativeDecimal = Decimal("1")
    ask_size: NonNegativeDecimal = Decimal("1")
    bid_exchange: str = "UNKNOWN"
    ask_exchange: str = "UNKNOWN"

    @property
    def side_availability(self) -> QuoteSideAvailability:
        bid_valid = (
            self.bid > 0 and self.bid_size > 0 and bool(self.bid_exchange.strip())
        )
        ask_valid = (
            self.ask > 0 and self.ask_size > 0 and bool(self.ask_exchange.strip())
        )
        if bid_valid and ask_valid:
            return QuoteSideAvailability.BOTH_SIDES
        if bid_valid:
            return QuoteSideAvailability.BID_ONLY
        if ask_valid:
            return QuoteSideAvailability.ASK_ONLY
        return QuoteSideAvailability.NO_VALID_SIDES

    @model_validator(mode="after")
    def two_sided_quote_is_not_crossed(self) -> Self:
        if (
            self.side_availability is QuoteSideAvailability.BOTH_SIDES
            and self.bid > self.ask
        ):
            raise ValueError("ALPACA_QUOTE_CROSSED")
        return self


class AlpacaSmokeBar(FeedSealedModel):
    symbol: NonEmptyStr
    timestamp: UtcDateTime
    open: PositiveDecimal
    high: PositiveDecimal
    low: PositiveDecimal
    close: PositiveDecimal
    volume: NonNegativeDecimal


class AlpacaSymbolParseIssue(FeedSealedModel):
    symbol: NonEmptyStr
    reason_code: NonEmptyStr


class AlpacaBulkQuoteResult(FeedSealedModel):
    quotes: tuple[AlpacaSmokeQuote, ...]
    issues: tuple[AlpacaSymbolParseIssue, ...] = ()


class AlpacaBulkBarResult(FeedSealedModel):
    bars: tuple[AlpacaSmokeBar, ...]
    issues: tuple[AlpacaSymbolParseIssue, ...] = ()


class AlpacaInstrumentSmokeEvidence(FeedSealedModel):
    symbol: NonEmptyStr
    quote_parse: SmokeCheckState
    quote_availability: QuoteSideAvailability | None = None
    bar_parse: SmokeCheckState
    quote_freshness: SmokeCheckState
    bar_freshness: SmokeCheckState
    mapping: SmokeCheckState

    @model_validator(mode="after")
    def availability_requires_parsed_quote(self) -> Self:
        if (self.quote_availability is not None) != (
            self.quote_parse is SmokeCheckState.PASS
        ):
            raise ValueError("ALPACA_QUOTE_AVAILABILITY_EVIDENCE_INVALID")
        return self


class AlpacaSmokeValidationReport(FeedSealedModel):
    """Step-level sanitized evidence; never retains a request or raw response."""

    result: ProviderSmokeValidationResult
    quote_check: SmokeCheckState
    bar_check: SmokeCheckState
    instrument_evidence: tuple[AlpacaInstrumentSmokeEvidence, ...]
    parse_issues: tuple[AlpacaSymbolParseIssue, ...] = ()
    raw_payload_retained: Literal[False] = False
    secret_values_retained: Literal[False] = False

    @property
    def quote_instruments(self) -> tuple[str, ...]:
        return tuple(
            item.symbol
            for item in self.instrument_evidence
            if item.quote_parse is SmokeCheckState.PASS
        )

    @property
    def bar_instruments(self) -> tuple[str, ...]:
        return tuple(
            item.symbol
            for item in self.instrument_evidence
            if item.bar_parse is SmokeCheckState.PASS
        )

    @model_validator(mode="after")
    def step_evidence_is_consistent(self) -> Self:
        if tuple(item.symbol for item in self.instrument_evidence) != _EXPECTED_SYMBOLS:
            raise ValueError("ALPACA_INSTRUMENT_EVIDENCE_INVALID")
        quote_passed = all(
            item.quote_parse is SmokeCheckState.PASS
            for item in self.instrument_evidence
        )
        bar_passed = all(
            item.bar_parse is SmokeCheckState.PASS
            for item in self.instrument_evidence
        )
        if (self.quote_check is SmokeCheckState.PASS) != quote_passed:
            raise ValueError("ALPACA_QUOTE_STEP_EVIDENCE_INVALID")
        if (self.bar_check is SmokeCheckState.PASS) != bar_passed:
            raise ValueError("ALPACA_BAR_STEP_EVIDENCE_INVALID")
        if self.result.outcome is ProviderSmokeOutcome.PASSED and not (
            quote_passed and bar_passed
        ):
            raise ValueError("ALPACA_SMOKE_STEP_EVIDENCE_INCOMPLETE")
        return self


QuoteClientResult: TypeAlias = (
    AlpacaBulkQuoteResult | tuple[AlpacaSmokeQuote, ...]
)
BarClientResult: TypeAlias = AlpacaBulkBarResult | tuple[AlpacaSmokeBar, ...]


class AlpacaReadOnlyClient(Protocol):
    @property
    def network_calls(self) -> int: ...

    async def latest_quotes(self, symbols: tuple[str, ...]) -> QuoteClientResult: ...

    async def latest_bars(self, symbols: tuple[str, ...]) -> BarClientResult: ...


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
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("ALPACA_SMOKE_SCHEMA_INVALID") from None


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("ALPACA_SMOKE_SCHEMA_INVALID")
    return value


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

    async def latest_quotes(self, symbols: tuple[str, ...]) -> AlpacaBulkQuoteResult:
        payload = await asyncio.to_thread(
            self._get, "/v2/stocks/quotes/latest", symbols
        )
        return self.parse_bulk_quotes(payload, symbols)

    async def latest_bars(self, symbols: tuple[str, ...]) -> AlpacaBulkBarResult:
        payload = await asyncio.to_thread(
            self._get, "/v2/stocks/bars/latest", symbols
        )
        return self.parse_bulk_bars(payload, symbols)

    async def recent_bars(
        self,
        symbols: tuple[str, ...],
        *,
        timeframe: Literal["1Day", "1Min"] = "1Day",
        limit: int = 20,
        start: datetime | None = None,
    ) -> dict[str, tuple[AlpacaSmokeBar, ...]]:
        """Fetch latest read-only bars per symbol without cross-symbol starvation.

        Alpaca's multi-symbol /v2/stocks/bars endpoint applies `limit` across all
        requested symbols combined, so querying one symbol per request with
        `sort=desc` guarantees every symbol receives its own latest `limit` bars.
        """
        if limit < 1 or limit > 1000:
            raise ValueError("ALPACA_RECENT_BARS_LIMIT_INVALID")
        start_dt = (
            start
            if start is not None
            else (
                datetime.now(timezone.utc)
                - timedelta(days=60 if timeframe == "1Day" else 7)
            )
        )
        params = {
            "timeframe": timeframe,
            "limit": str(limit),
            "start": start_dt.astimezone(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "adjustment": "raw",
            "sort": "desc",
        }
        result: dict[str, tuple[AlpacaSmokeBar, ...]] = {}
        for symbol in symbols:
            payload = await asyncio.to_thread(
                self._get, "/v2/stocks/bars", (symbol,), params
            )
            parsed = self.parse_multi_bars(payload, (symbol,))
            result[symbol] = parsed[symbol]
        return result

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
        """Fetch full read-only historical bars for one symbol via pagination."""
        if page_limit < 1 or page_limit > 10000:
            raise ValueError("ALPACA_PAGE_LIMIT_INVALID")
        collected: list[AlpacaSmokeBar] = []
        page_token: str | None = None
        for _ in range(max_pages):
            params: dict[str, str] = {
                "timeframe": timeframe,
                "limit": str(page_limit),
                "start": start.astimezone(timezone.utc).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                ),
                "adjustment": adjustment,
                "sort": "asc",
            }
            if end is not None:
                params["end"] = end.astimezone(timezone.utc).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                )
            if page_token is not None:
                params["page_token"] = page_token
            payload = await asyncio.to_thread(
                self._get, "/v2/stocks/bars", (symbol,), params
            )
            parsed = self.parse_multi_bars(payload, (symbol,))
            collected.extend(parsed[symbol])
            if isinstance(payload, dict) and isinstance(
                payload.get("next_page_token"), str
            ):
                page_token = payload["next_page_token"]
                if not page_token:
                    break
            else:
                break
        collected.sort(key=lambda item: item.timestamp)
        return tuple(collected)

    @staticmethod
    def parse_bulk_quotes(
        payload: object, symbols: tuple[str, ...]
    ) -> AlpacaBulkQuoteResult:
        rows = AlpacaMarketDataHttpClient._bulk_rows(
            payload,
            key="quotes",
            missing_code="ALPACA_QUOTES_CONTAINER_MISSING",
            invalid_code="ALPACA_QUOTES_CONTAINER_INVALID",
        )
        quotes: list[AlpacaSmokeQuote] = []
        issues = AlpacaMarketDataHttpClient._unexpected_issues(
            rows, symbols, "ALPACA_QUOTE_UNEXPECTED_SYMBOL"
        )
        for symbol in symbols:
            row = rows.get(symbol)
            if row is None:
                issues.append(
                    AlpacaSymbolParseIssue(
                        symbol=symbol,
                        reason_code="ALPACA_QUOTE_SYMBOL_MISSING",
                    )
                )
                continue
            if not isinstance(row, dict):
                issues.append(
                    AlpacaSymbolParseIssue(
                        symbol=symbol,
                        reason_code="ALPACA_QUOTE_SYMBOL_PAYLOAD_INVALID",
                    )
                )
                continue
            try:
                quotes.append(
                    AlpacaSmokeQuote(
                        symbol=symbol,
                        timestamp=_timestamp(row.get("t")),
                        bid=_decimal(row.get("bp")),
                        ask=_decimal(row.get("ap")),
                        bid_size=_decimal(row.get("bs")),
                        ask_size=_decimal(row.get("as")),
                        bid_exchange=_text(row.get("bx")),
                        ask_exchange=_text(row.get("ax")),
                    )
                )
            except (ValidationError, ValueError):
                issues.append(
                    AlpacaSymbolParseIssue(
                        symbol=symbol,
                        reason_code="ALPACA_QUOTE_SYMBOL_PAYLOAD_INVALID",
                    )
                )
        return AlpacaBulkQuoteResult(quotes=tuple(quotes), issues=tuple(issues))

    @staticmethod
    def parse_bulk_bars(
        payload: object, symbols: tuple[str, ...]
    ) -> AlpacaBulkBarResult:
        rows = AlpacaMarketDataHttpClient._bulk_rows(
            payload,
            key="bars",
            missing_code="ALPACA_BARS_CONTAINER_MISSING",
            invalid_code="ALPACA_BARS_CONTAINER_INVALID",
        )
        bars: list[AlpacaSmokeBar] = []
        issues = AlpacaMarketDataHttpClient._unexpected_issues(
            rows, symbols, "ALPACA_BAR_UNEXPECTED_SYMBOL"
        )
        for symbol in symbols:
            row = rows.get(symbol)
            if row is None:
                issues.append(
                    AlpacaSymbolParseIssue(
                        symbol=symbol,
                        reason_code="ALPACA_BAR_SYMBOL_MISSING",
                    )
                )
                continue
            if not isinstance(row, dict):
                issues.append(
                    AlpacaSymbolParseIssue(
                        symbol=symbol,
                        reason_code="ALPACA_BAR_SYMBOL_PAYLOAD_INVALID",
                    )
                )
                continue
            try:
                bars.append(
                    AlpacaSmokeBar(
                        symbol=symbol,
                        timestamp=_timestamp(row.get("t")),
                        open=_decimal(row.get("o")),
                        high=_decimal(row.get("h")),
                        low=_decimal(row.get("l")),
                        close=_decimal(row.get("c")),
                        volume=_decimal(row.get("v")),
                    )
                )
            except (ValidationError, ValueError):
                issues.append(
                    AlpacaSymbolParseIssue(
                        symbol=symbol,
                        reason_code="ALPACA_BAR_SYMBOL_PAYLOAD_INVALID",
                    )
                )
        return AlpacaBulkBarResult(bars=tuple(bars), issues=tuple(issues))

    @staticmethod
    def parse_multi_bars(
        payload: object, symbols: tuple[str, ...]
    ) -> dict[str, tuple[AlpacaSmokeBar, ...]]:
        """Parse /v2/stocks/bars multi-bar response with strict Decimal validation."""
        rows = AlpacaMarketDataHttpClient._bulk_rows(
            payload,
            key="bars",
            missing_code="ALPACA_BARS_CONTAINER_MISSING",
            invalid_code="ALPACA_BARS_CONTAINER_INVALID",
        )
        parsed: dict[str, tuple[AlpacaSmokeBar, ...]] = {}
        for symbol in symbols:
            raw_list = rows.get(symbol)
            if raw_list is None:
                parsed[symbol] = ()
                continue
            if not isinstance(raw_list, list):
                raise AlpacaSmokeContainerError("ALPACA_BAR_SYMBOL_PAYLOAD_INVALID")
            symbol_bars: list[AlpacaSmokeBar] = []
            for row in raw_list:
                if not isinstance(row, dict):
                    raise AlpacaSmokeContainerError("ALPACA_BAR_SYMBOL_PAYLOAD_INVALID")
                symbol_bars.append(
                    AlpacaSmokeBar(
                        symbol=symbol,
                        timestamp=_timestamp(row.get("t")),
                        open=_decimal(row.get("o")),
                        high=_decimal(row.get("h")),
                        low=_decimal(row.get("l")),
                        close=_decimal(row.get("c")),
                        volume=_decimal(row.get("v")),
                    )
                )
            symbol_bars.sort(key=lambda item: item.timestamp)
            parsed[symbol] = tuple(symbol_bars)
        return parsed

    def _get(
        self,
        path: str,
        symbols: tuple[str, ...],
        extra_params: Mapping[str, str] | None = None,
    ) -> object:
        feed = _FEED_QUERY_VALUES[self._feed]
        query: dict[str, str] = {"symbols": ",".join(symbols), "feed": feed}
        if extra_params:
            query.update(extra_params)
        url = self._endpoint + path + "?" + urlencode(query)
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
        except (TimeoutError, URLError, OSError, json.JSONDecodeError):
            raise AlpacaSmokeRequestError(
                "ALPACA_MARKET_DATA_TRANSPORT_FAILED"
            ) from None

    @staticmethod
    def _bulk_rows(
        payload: object, *, key: str, missing_code: str, invalid_code: str
    ) -> Mapping[str, object]:
        if not isinstance(payload, dict):
            raise AlpacaSmokeContainerError(invalid_code)
        if key not in payload:
            raise AlpacaSmokeContainerError(missing_code)
        if not isinstance(payload[key], dict):
            raise AlpacaSmokeContainerError(invalid_code)
        return cast(dict[str, object], payload[key])

    @staticmethod
    def _unexpected_issues(
        rows: Mapping[str, object], symbols: tuple[str, ...], reason_code: str
    ) -> list[AlpacaSymbolParseIssue]:
        if any(symbol not in symbols for symbol in rows):
            return [
                AlpacaSymbolParseIssue(
                    symbol="UNEXPECTED",
                    reason_code=reason_code,
                )
            ]
        return []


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
        quote_batch = AlpacaBulkQuoteResult(quotes=())
        bar_batch = AlpacaBulkBarResult(bars=())
        reason_codes: list[str] = []
        connectivity = SmokeCheckState.PASS
        authentication = SmokeCheckState.NOT_RUN
        quote_attempted = True
        bar_attempted = False

        try:
            quote_batch = self._normalize_quotes(
                await self._client.latest_quotes(symbols), symbols
            )
            authentication = SmokeCheckState.PASS
        except AlpacaSmokeAuthenticationError:
            authentication = SmokeCheckState.FAIL
            reason_codes.append("ALPACA_MARKET_DATA_AUTHENTICATION_FAILED")
            return self._report(
                validated_at=validated_at,
                quote_batch=quote_batch,
                bar_batch=bar_batch,
                connectivity=connectivity,
                authentication=authentication,
                reason_codes=reason_codes,
                quote_attempted=quote_attempted,
                bar_attempted=bar_attempted,
            )
        except AlpacaSmokeFeedPermissionError:
            authentication = SmokeCheckState.PASS
            reason_codes.append("ALPACA_MARKET_DATA_FEED_PERMISSION_FAILED")
        except AlpacaSmokeRequestError:
            connectivity = SmokeCheckState.FAIL
            reason_codes.append("ALPACA_QUOTE_REQUEST_FAILED")
        except AlpacaSmokeContainerError as exc:
            authentication = SmokeCheckState.PASS
            reason_codes.append(exc.reason_code)
        except Exception:
            authentication = SmokeCheckState.PASS
            reason_codes.append("ALPACA_QUOTE_RESPONSE_INVALID")

        bar_attempted = True
        try:
            bar_batch = self._normalize_bars(
                await self._client.latest_bars(symbols), symbols
            )
            if authentication is SmokeCheckState.NOT_RUN:
                authentication = SmokeCheckState.PASS
        except AlpacaSmokeAuthenticationError:
            reason_codes.append("ALPACA_BAR_AUTHENTICATION_FAILED")
        except AlpacaSmokeFeedPermissionError:
            reason_codes.append("ALPACA_BAR_FEED_PERMISSION_FAILED")
        except AlpacaSmokeRequestError:
            connectivity = SmokeCheckState.FAIL
            reason_codes.append("ALPACA_BAR_REQUEST_FAILED")
        except AlpacaSmokeContainerError as exc:
            reason_codes.append(exc.reason_code)
        except Exception:
            reason_codes.append("ALPACA_BAR_RESPONSE_INVALID")

        return self._report(
            validated_at=validated_at,
            quote_batch=quote_batch,
            bar_batch=bar_batch,
            connectivity=connectivity,
            authentication=authentication,
            reason_codes=reason_codes,
            quote_attempted=quote_attempted,
            bar_attempted=bar_attempted,
        )

    def _report(
        self,
        *,
        validated_at: datetime,
        quote_batch: AlpacaBulkQuoteResult,
        bar_batch: AlpacaBulkBarResult,
        connectivity: SmokeCheckState,
        authentication: SmokeCheckState,
        reason_codes: list[str],
        quote_attempted: bool,
        bar_attempted: bool,
    ) -> AlpacaSmokeValidationReport:
        quotes = {item.symbol: item for item in quote_batch.quotes}
        bars = {item.symbol: item for item in bar_batch.bars}
        issues = quote_batch.issues + bar_batch.issues
        reason_codes.extend(item.reason_code for item in issues)
        unexpected = any("UNEXPECTED_SYMBOL" in item.reason_code for item in issues)
        evidence: list[AlpacaInstrumentSmokeEvidence] = []
        for symbol in _EXPECTED_SYMBOLS:
            quote = quotes.get(symbol)
            bar = bars.get(symbol)
            quote_parse = self._attempt_state(
                value_present=quote is not None, attempted=quote_attempted
            )
            bar_parse = self._attempt_state(
                value_present=bar is not None, attempted=bar_attempted
            )
            quote_freshness = self._freshness_state(
                quote.timestamp if quote is not None else None, validated_at
            )
            bar_freshness = self._freshness_state(
                bar.timestamp if bar is not None else None, validated_at
            )
            mapping = (
                SmokeCheckState.PASS
                if quote is not None and bar is not None and not unexpected
                else SmokeCheckState.FAIL
            )
            if quote_freshness is SmokeCheckState.FAIL:
                reason_codes.append(f"ALPACA_{symbol}_QUOTE_FRESHNESS_FAILED")
            if bar_freshness is SmokeCheckState.FAIL:
                reason_codes.append(f"ALPACA_{symbol}_BAR_FRESHNESS_FAILED")
            evidence.append(
                AlpacaInstrumentSmokeEvidence(
                    symbol=symbol,
                    quote_parse=quote_parse,
                    quote_availability=(
                        quote.side_availability if quote is not None else None
                    ),
                    bar_parse=bar_parse,
                    quote_freshness=quote_freshness,
                    bar_freshness=bar_freshness,
                    mapping=mapping,
                )
            )

        quote_check = self._parse_check(item.quote_parse for item in evidence)
        bar_check = self._parse_check(item.bar_parse for item in evidence)
        freshness = self._aggregate(
            state
            for item in evidence
            for state in (item.quote_freshness, item.bar_freshness)
        )
        mapping = self._aggregate(item.mapping for item in evidence)
        unique_reasons = tuple(dict.fromkeys(reason_codes))
        passed = (
            connectivity is SmokeCheckState.PASS
            and authentication is SmokeCheckState.PASS
            and quote_check is SmokeCheckState.PASS
            and bar_check is SmokeCheckState.PASS
            and freshness is SmokeCheckState.PASS
            and mapping is SmokeCheckState.PASS
            and not unique_reasons
        )
        result = ProviderSmokeValidationResult(
            provider=OperationalProvider.ALPACA_MARKET_DATA,
            validated_at=validated_at,
            configuration_status="CONFIGURED",
            connectivity=connectivity,
            authentication=authentication,
            capability=self._feed.value,
            instruments=_EXPECTED_SYMBOLS if passed else (),
            freshness=freshness,
            mapping=mapping,
            network_calls=self._client.network_calls,
            outcome=(
                ProviderSmokeOutcome.PASSED
                if passed
                else ProviderSmokeOutcome.FAILED
            ),
            reason_codes=unique_reasons,
        )
        return AlpacaSmokeValidationReport(
            result=result,
            quote_check=quote_check,
            bar_check=bar_check,
            instrument_evidence=tuple(evidence),
            parse_issues=issues,
        )

    @staticmethod
    def _normalize_quotes(
        value: QuoteClientResult, symbols: tuple[str, ...]
    ) -> AlpacaBulkQuoteResult:
        if isinstance(value, AlpacaBulkQuoteResult):
            return value
        rows = {item.symbol: item for item in value}
        issues: list[AlpacaSymbolParseIssue] = []
        if any(symbol not in symbols for symbol in rows):
            issues.append(
                AlpacaSymbolParseIssue(
                    symbol="UNEXPECTED",
                    reason_code="ALPACA_QUOTE_UNEXPECTED_SYMBOL",
                )
            )
        for symbol in symbols:
            if symbol not in rows:
                issues.append(
                    AlpacaSymbolParseIssue(
                        symbol=symbol,
                        reason_code="ALPACA_QUOTE_SYMBOL_MISSING",
                    )
                )
        return AlpacaBulkQuoteResult(
            quotes=tuple(rows[symbol] for symbol in symbols if symbol in rows),
            issues=tuple(issues),
        )

    @staticmethod
    def _normalize_bars(
        value: BarClientResult, symbols: tuple[str, ...]
    ) -> AlpacaBulkBarResult:
        if isinstance(value, AlpacaBulkBarResult):
            return value
        rows = {item.symbol: item for item in value}
        issues: list[AlpacaSymbolParseIssue] = []
        if any(symbol not in symbols for symbol in rows):
            issues.append(
                AlpacaSymbolParseIssue(
                    symbol="UNEXPECTED",
                    reason_code="ALPACA_BAR_UNEXPECTED_SYMBOL",
                )
            )
        for symbol in symbols:
            if symbol not in rows:
                issues.append(
                    AlpacaSymbolParseIssue(
                        symbol=symbol,
                        reason_code="ALPACA_BAR_SYMBOL_MISSING",
                    )
                )
        return AlpacaBulkBarResult(
            bars=tuple(rows[symbol] for symbol in symbols if symbol in rows),
            issues=tuple(issues),
        )

    def _freshness_state(
        self, timestamp: datetime | None, now: datetime
    ) -> SmokeCheckState:
        if timestamp is None:
            return SmokeCheckState.NOT_RUN
        if timestamp <= now and now - timestamp <= self._freshness_limit:
            return SmokeCheckState.PASS
        return SmokeCheckState.FAIL

    @staticmethod
    def _parse_check(states: Iterable[SmokeCheckState]) -> SmokeCheckState:
        values = tuple(states)
        if any(state is SmokeCheckState.FAIL for state in values):
            return SmokeCheckState.FAIL
        if values and all(state is SmokeCheckState.PASS for state in values):
            return SmokeCheckState.PASS
        return SmokeCheckState.NOT_RUN

    @staticmethod
    def _attempt_state(*, value_present: bool, attempted: bool) -> SmokeCheckState:
        if value_present:
            return SmokeCheckState.PASS
        return SmokeCheckState.FAIL if attempted else SmokeCheckState.NOT_RUN

    @staticmethod
    def _aggregate(states: Iterable[SmokeCheckState]) -> SmokeCheckState:
        values = tuple(states)
        if any(state is SmokeCheckState.FAIL for state in values):
            return SmokeCheckState.FAIL
        if values and all(state is SmokeCheckState.PASS for state in values):
            return SmokeCheckState.PASS
        return SmokeCheckState.NOT_RUN
