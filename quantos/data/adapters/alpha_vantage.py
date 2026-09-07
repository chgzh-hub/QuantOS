"""Read-only Alpha Vantage raw daily Bar adapter with no trading capability."""

from __future__ import annotations

import asyncio
import json
import math
import os
from collections.abc import Mapping
from datetime import date, timedelta, timezone
from typing import Protocol
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from pydantic import field_validator

from quantos.core.enums import DataSourceType, Timeframe
from quantos.core.models.base import DomainModel
from quantos.core.types import NonEmptyStr
from quantos.data.adapters.base import DataSourceAdapter
from quantos.data.calendar import TradingSession
from quantos.data.contracts import DataSourceInfo
from quantos.data.exceptions import DataProviderError
from quantos.data.ingestion import IngestionRequest, RawBarRecord
from quantos.data.real_market.models import (
    PROVIDER_ADAPTER_VERSION,
    ProviderInstrumentMapping,
)
from quantos.data.reference import LocalTradingCalendarStore

ALPHA_VANTAGE_ENDPOINT = "https://www.alphavantage.co/query"
ALPHA_VANTAGE_DAILY_FUNCTION = "TIME_SERIES_DAILY"


class ExternalDataProviderError(DataProviderError):
    """Safe provider failure that never includes URLs, payloads, or credentials."""


class JsonHttpTransport(Protocol):
    """Narrow injectable HTTP boundary used only by the external adapter."""

    async def get_json(self, url: str, *, timeout_seconds: float) -> object: ...


class UrllibJsonTransport:
    """Small standard-library JSON transport with one request and no retry."""

    async def get_json(self, url: str, *, timeout_seconds: float) -> object:
        return await asyncio.to_thread(self._get_json, url, timeout_seconds)

    @staticmethod
    def _get_json(url: str, timeout_seconds: float) -> object:
        request = Request(url, headers={"User-Agent": "QuantOS-research-data/1"})
        try:
            with urlopen(request, timeout=timeout_seconds) as response:  # noqa: S310
                if response.headers.get_content_type() != "application/json":
                    raise ExternalDataProviderError(
                        "Alpha Vantage response content type is invalid."
                    )
                raw = response.read()
            return json.loads(raw)
        except (OSError, URLError, UnicodeDecodeError, json.JSONDecodeError):
            raise ExternalDataProviderError(
                "Alpha Vantage request failed safely."
            ) from None


ProviderNumber = str | int | float


class AlphaVantageDailyRecord(DomainModel):
    """Controlled provider record converted to stable numeric strings."""

    trading_date: date
    open: NonEmptyStr
    high: NonEmptyStr
    low: NonEmptyStr
    close: NonEmptyStr
    volume: NonEmptyStr

    @field_validator("open", "high", "low", "close", "volume", mode="before")
    @classmethod
    def stable_numeric_string(cls, value: object) -> str:
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise ValueError("Provider numeric field is missing or malformed")
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("Provider numeric field must be finite")
        normalized = str(value).strip()
        if not normalized:
            raise ValueError("Provider numeric field must not be empty")
        return normalized

    @classmethod
    def from_payload(
        cls, trading_date: str, payload: Mapping[str, object]
    ) -> AlphaVantageDailyRecord:
        return cls.model_validate(
            {
                "trading_date": date.fromisoformat(trading_date),
                "open": payload.get("1. open"),
                "high": payload.get("2. high"),
                "low": payload.get("3. low"),
                "close": payload.get("4. close"),
                "volume": payload.get("5. volume"),
            }
        )


class ProviderInstrumentMappingRegistry:
    """Immutable explicit mapping lookup; no symbol parsing or exchange inference."""

    def __init__(self, mappings: tuple[ProviderInstrumentMapping, ...]) -> None:
        if not mappings:
            raise ValueError("At least one Provider Instrument mapping is required")
        by_identity = {
            (item.instrument.symbol, item.instrument.exchange): item
            for item in mappings
        }
        if len(by_identity) != len(mappings):
            raise ValueError("Provider Instrument identities must be unique")
        provider_symbols = {item.provider_symbol for item in mappings}
        if len(provider_symbols) != len(mappings):
            raise ValueError("Provider symbols must be unique")
        self._mappings = tuple(
            sorted(
                mappings,
                key=lambda item: (item.instrument.exchange, item.instrument.symbol),
            )
        )
        self._by_identity = by_identity

    @property
    def mappings(self) -> tuple[ProviderInstrumentMapping, ...]:
        return self._mappings

    def resolve(self, symbol: str, exchange: str) -> ProviderInstrumentMapping:
        mapping = self._by_identity.get((symbol.strip(), exchange.strip().upper()))
        if mapping is None:
            raise ExternalDataProviderError(
                "No explicit Provider Instrument mapping exists for this identity."
            )
        return mapping


class AlphaVantageDailyAdapter(DataSourceAdapter):
    """Map raw Alpha Vantage daily responses onto explicit session-close records."""

    _SOURCE_INFO = DataSourceInfo(
        provider_name="alpha_vantage",
        source_type=DataSourceType.EXTERNAL,
        version=str(PROVIDER_ADAPTER_VERSION),
        description="Read-only raw daily historical market-data adapter.",
    )

    def __init__(
        self,
        *,
        api_key: str,
        mappings: ProviderInstrumentMappingRegistry,
        calendar_store: LocalTradingCalendarStore,
        transport: JsonHttpTransport | None = None,
        timeout_seconds: float = 10.0,
    ) -> None:
        if not api_key.strip():
            raise ExternalDataProviderError(
                "Alpha Vantage credential is unavailable from the environment."
            )
        if timeout_seconds <= 0 or not math.isfinite(timeout_seconds):
            raise ValueError("Provider timeout must be finite and positive")
        self._api_key = api_key
        self._mappings = mappings
        self._calendar_store = calendar_store
        self._transport = transport or UrllibJsonTransport()
        self._timeout_seconds = timeout_seconds

    @classmethod
    def from_environment(
        cls,
        *,
        mappings: ProviderInstrumentMappingRegistry,
        calendar_store: LocalTradingCalendarStore,
        transport: JsonHttpTransport | None = None,
        timeout_seconds: float = 10.0,
    ) -> AlphaVantageDailyAdapter:
        """Construct from the one documented environment credential."""
        return cls(
            api_key=os.getenv("QUANTOS_ALPHA_VANTAGE_API_KEY", ""),
            mappings=mappings,
            calendar_store=calendar_store,
            transport=transport,
            timeout_seconds=timeout_seconds,
        )

    @property
    def adapter_name(self) -> str:
        return self._SOURCE_INFO.provider_name

    @property
    def source_info(self) -> DataSourceInfo:
        return self._SOURCE_INFO

    async def fetch_bars(self, request: IngestionRequest) -> tuple[RawBarRecord, ...]:
        if request.source != self.adapter_name:
            raise ExternalDataProviderError("Provider source identity is inconsistent.")
        if request.timeframe is not Timeframe.ONE_DAY:
            raise ExternalDataProviderError(
                "Alpha Vantage adapter supports daily Bars only."
            )
        if not request.requested_symbols:
            raise ExternalDataProviderError(
                "Provider request requires explicit symbols."
            )
        records: list[RawBarRecord] = []
        for symbol in request.requested_symbols:
            mapping = self._mappings.resolve(symbol, request.exchange)
            sessions = await self._requested_sessions(request, mapping)
            try:
                payload = await self._transport.get_json(
                    self._url(mapping.provider_symbol),
                    timeout_seconds=self._timeout_seconds,
                )
            except ExternalDataProviderError:
                raise
            except Exception:
                raise ExternalDataProviderError(
                    "Alpha Vantage request failed safely."
                ) from None
            records.extend(self._parse_payload(payload, request, mapping, sessions))
        return tuple(
            sorted(records, key=lambda item: (item.raw_symbol, str(item.raw_timestamp)))
        )

    async def _requested_sessions(
        self,
        request: IngestionRequest,
        mapping: ProviderInstrumentMapping,
    ) -> dict[date, TradingSession]:
        from zoneinfo import ZoneInfo

        zone = ZoneInfo(mapping.exchange_timezone)
        start_date = request.start.astimezone(zone).date() - timedelta(days=1)
        end_date = request.end.astimezone(zone).date() + timedelta(days=1)
        sessions = await self._calendar_store.get_calendar(
            request.exchange, start_date, end_date
        )
        selected: dict[date, TradingSession] = {}
        for session in sessions:
            if session.session_name != "regular":
                continue
            if request.start <= session.close_time < request.end:
                if session.trading_date in selected:
                    raise ExternalDataProviderError(
                        "Multiple regular sessions exist for one trading date."
                    )
                selected[session.trading_date] = session
        if not selected:
            raise ExternalDataProviderError(
                "No explicit Trading Calendar sessions cover this request."
            )
        return selected

    def _parse_payload(
        self,
        payload: object,
        request: IngestionRequest,
        mapping: ProviderInstrumentMapping,
        sessions: Mapping[date, TradingSession],
    ) -> list[RawBarRecord]:
        if not isinstance(payload, Mapping):
            raise ExternalDataProviderError("Provider response schema is invalid.")
        if any(key in payload for key in ("Error Message", "Note", "Information")):
            raise ExternalDataProviderError("Provider returned an availability error.")
        metadata = payload.get("Meta Data")
        series = payload.get("Time Series (Daily)")
        if not isinstance(metadata, Mapping) or not isinstance(series, Mapping):
            raise ExternalDataProviderError("Provider response schema is invalid.")
        if metadata.get("2. Symbol") != mapping.provider_symbol:
            raise ExternalDataProviderError("Provider response symbol is inconsistent.")
        if metadata.get("5. Time Zone") != mapping.provider_timezone:
            raise ExternalDataProviderError(
                "Provider timezone metadata is inconsistent."
            )
        records: list[RawBarRecord] = []
        from zoneinfo import ZoneInfo

        zone = ZoneInfo(mapping.exchange_timezone)
        local_start = request.start.astimezone(zone).date()
        local_end = request.end.astimezone(zone).date()
        for raw_date, raw_values in series.items():
            if not isinstance(raw_date, str) or not isinstance(raw_values, Mapping):
                raise ExternalDataProviderError("Provider daily record is malformed.")
            try:
                parsed = AlphaVantageDailyRecord.from_payload(raw_date, raw_values)
            except (ValueError, TypeError):
                raise ExternalDataProviderError(
                    "Provider daily record is malformed."
                ) from None
            if not local_start <= parsed.trading_date <= local_end:
                continue
            session = sessions.get(parsed.trading_date)
            if session is None:
                raise ExternalDataProviderError(
                    "Provider Bar has no matching explicit Trading Session."
                )
            close_utc = session.close_time.astimezone(timezone.utc)
            records.append(
                RawBarRecord(
                    raw_symbol=mapping.instrument.symbol,
                    raw_exchange=mapping.instrument.exchange,
                    raw_timestamp=close_utc.isoformat(),
                    raw_open=parsed.open,
                    raw_high=parsed.high,
                    raw_low=parsed.low,
                    raw_close=parsed.close,
                    raw_volume=parsed.volume,
                    raw_timeframe=Timeframe.ONE_DAY,
                    source=request.source,
                )
            )
        return records

    def _url(self, provider_symbol: str) -> str:
        query = urlencode(
            {
                "apikey": self._api_key,
                "function": ALPHA_VANTAGE_DAILY_FUNCTION,
                "outputsize": "compact",
                "symbol": provider_symbol,
            }
        )
        return f"{ALPHA_VANTAGE_ENDPOINT}?{query}"
