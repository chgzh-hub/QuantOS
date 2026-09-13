"""Read-only Tiingo EOD adapter with separated raw Bars and Corporate Actions."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
from collections.abc import Mapping
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Protocol, Self
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field, field_validator, model_validator

from quantos.core.enums import CorporateActionType, DataSourceType, Timeframe
from quantos.core.models.base import DomainModel
from quantos.core.types import NonEmptyStr
from quantos.data.adapters.alpha_vantage import ProviderInstrumentMappingRegistry
from quantos.data.adapters.base import DataSourceAdapter
from quantos.data.calendar import TradingSession
from quantos.data.contracts import DataSourceInfo
from quantos.data.exceptions import DataProviderError
from quantos.data.ingestion import IngestionRequest, RawBarRecord
from quantos.data.real_market.models import ProviderInstrumentMapping
from quantos.data.reference import LocalTradingCalendarStore, RawCorporateActionRecord
from quantos.data.snapshot.hashing import canonical_json_bytes

TIINGO_EOD_ENDPOINT = "https://api.tiingo.com/tiingo/daily"
TIINGO_ADAPTER_VERSION = 1
TIINGO_SOURCE_ID = "tiingo:eod:v1"


class TiingoDataProviderError(DataProviderError):
    """Safe Tiingo failure that never contains credentials, URLs, or payloads."""

    def __init__(self, message: str, *, http_status: int | None = None) -> None:
        self.http_status = http_status
        super().__init__(message)


class TiingoJsonTransport(Protocol):
    """Narrow injectable HTTP boundary owned by the Tiingo Adapter."""

    async def get_json(
        self, url: str, *, token: str, timeout_seconds: float
    ) -> object: ...


class TiingoUrllibJsonTransport:
    """One-request standard-library transport with header authentication."""

    async def get_json(self, url: str, *, token: str, timeout_seconds: float) -> object:
        return await asyncio.to_thread(self._get_json, url, token, timeout_seconds)

    @staticmethod
    def _get_json(url: str, token: str, timeout_seconds: float) -> object:
        request = Request(
            url,
            headers={
                "Authorization": f"Token {token}",
                "User-Agent": "QuantOS-research-data/1",
            },
        )
        try:
            with urlopen(request, timeout=timeout_seconds) as response:  # noqa: S310
                if response.headers.get_content_type() != "application/json":
                    raise TiingoDataProviderError(
                        "Tiingo response content type is invalid."
                    )
                raw = response.read()
            return json.loads(raw)
        except TiingoDataProviderError:
            raise
        except HTTPError as error:
            raise TiingoDataProviderError(
                "Tiingo request failed with a provider HTTP status.",
                http_status=error.code,
            ) from None
        except (OSError, URLError, UnicodeDecodeError, json.JSONDecodeError):
            raise TiingoDataProviderError("Tiingo request failed safely.") from None


ProviderNumber = str | int | float


class TiingoEodRecord(DomainModel):
    """Strict provider row preserving stable strings at the external boundary."""

    trading_date: date
    open: NonEmptyStr
    high: NonEmptyStr
    low: NonEmptyStr
    close: NonEmptyStr
    volume: NonEmptyStr
    adjusted_open: NonEmptyStr
    adjusted_high: NonEmptyStr
    adjusted_low: NonEmptyStr
    adjusted_close: NonEmptyStr
    adjusted_volume: NonEmptyStr
    dividend_cash: NonEmptyStr
    split_factor: NonEmptyStr

    @field_validator(
        "open",
        "high",
        "low",
        "close",
        "volume",
        "adjusted_open",
        "adjusted_high",
        "adjusted_low",
        "adjusted_close",
        "adjusted_volume",
        "dividend_cash",
        "split_factor",
        mode="before",
    )
    @classmethod
    def stable_numeric_string(cls, value: object) -> str:
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise ValueError("Tiingo numeric field is missing or malformed")
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("Tiingo numeric field must be finite")
        normalized = str(value).strip()
        if not normalized:
            raise ValueError("Tiingo numeric field must not be empty")
        return normalized

    @model_validator(mode="after")
    def validate_numbers(self) -> Self:
        try:
            values = {
                name: Decimal(getattr(self, name))
                for name in (
                    "open",
                    "high",
                    "low",
                    "close",
                    "volume",
                    "adjusted_open",
                    "adjusted_high",
                    "adjusted_low",
                    "adjusted_close",
                    "adjusted_volume",
                    "dividend_cash",
                    "split_factor",
                )
            }
        except InvalidOperation as error:
            raise ValueError("Tiingo numeric field is invalid") from error
        if any(not value.is_finite() for value in values.values()):
            raise ValueError("Tiingo numeric field must be finite")
        if values["volume"] < 0 or values["volume"] != values["volume"].to_integral():
            raise ValueError("Tiingo raw volume must be a non-negative share count")
        if values["dividend_cash"] < 0:
            raise ValueError("Tiingo dividend must not be negative")
        if values["split_factor"] <= 0:
            raise ValueError("Tiingo split factor must be positive")
        return self

    @classmethod
    def from_payload(cls, payload: Mapping[str, object]) -> TiingoEodRecord:
        raw_date = payload.get("date")
        if not isinstance(raw_date, str):
            raise ValueError("Tiingo date is missing or malformed")
        parsed = datetime.fromisoformat(raw_date.strip().replace("Z", "+00:00"))
        return cls.model_validate(
            {
                "trading_date": parsed.date(),
                "open": payload.get("open"),
                "high": payload.get("high"),
                "low": payload.get("low"),
                "close": payload.get("close"),
                "volume": payload.get("volume"),
                "adjusted_open": payload.get("adjOpen"),
                "adjusted_high": payload.get("adjHigh"),
                "adjusted_low": payload.get("adjLow"),
                "adjusted_close": payload.get("adjClose"),
                "adjusted_volume": payload.get("adjVolume"),
                "dividend_cash": payload.get("divCash"),
                "split_factor": payload.get("splitFactor"),
            }
        )


class TiingoMetadata(DomainModel):
    """Provider metadata used only for consistency checks."""

    ticker: NonEmptyStr
    name: NonEmptyStr
    exchange_code: NonEmptyStr
    start_date: date
    end_date: date


class TiingoEodDataset(DomainModel):
    """One already-filtered response with separated common raw contracts."""

    provider_received_count: int = Field(ge=0)
    records: tuple[TiingoEodRecord, ...]
    bars: tuple[RawBarRecord, ...]
    actions: tuple[RawCorporateActionRecord, ...]
    bar_content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    action_content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class TiingoEodAdapter(DataSourceAdapter):
    """Fetch Tiingo EOD once and separate raw Bars from action facts."""

    _SOURCE_INFO = DataSourceInfo(
        provider_name="tiingo",
        source_type=DataSourceType.EXTERNAL,
        version=str(TIINGO_ADAPTER_VERSION),
        description="Read-only Tiingo raw daily historical market-data adapter.",
    )

    def __init__(
        self,
        *,
        token: str,
        mappings: ProviderInstrumentMappingRegistry,
        calendar_store: LocalTradingCalendarStore,
        transport: TiingoJsonTransport | None = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        if not token.strip():
            raise TiingoDataProviderError(
                "Tiingo credential is unavailable from the environment."
            )
        if timeout_seconds <= 0 or not math.isfinite(timeout_seconds):
            raise ValueError("Provider timeout must be finite and positive")
        self._token = token
        self._mappings = mappings
        self._calendar_store = calendar_store
        self._transport = transport or TiingoUrllibJsonTransport()
        self._timeout_seconds = timeout_seconds

    @classmethod
    def from_environment(
        cls,
        *,
        mappings: ProviderInstrumentMappingRegistry,
        calendar_store: LocalTradingCalendarStore,
        transport: TiingoJsonTransport | None = None,
        timeout_seconds: float = 20.0,
    ) -> TiingoEodAdapter:
        return cls(
            token=os.getenv("QUANTOS_TIINGO_API_TOKEN", ""),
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

    async def fetch_metadata(self, symbol: str, exchange: str) -> TiingoMetadata:
        mapping = self._mappings.resolve(symbol, exchange)
        payload = await self._safe_get(self._metadata_url(mapping.provider_symbol))
        if not isinstance(payload, Mapping):
            raise TiingoDataProviderError("Tiingo metadata schema is invalid.")
        try:
            metadata = TiingoMetadata.model_validate(
                {
                    "ticker": payload.get("ticker"),
                    "name": payload.get("name"),
                    "exchange_code": payload.get("exchangeCode"),
                    "start_date": payload.get("startDate"),
                    "end_date": payload.get("endDate"),
                }
            )
        except (ValueError, TypeError):
            raise TiingoDataProviderError(
                "Tiingo metadata schema is invalid."
            ) from None
        if metadata.ticker != mapping.provider_symbol:
            raise TiingoDataProviderError("Tiingo metadata symbol is inconsistent.")
        return metadata

    async def fetch_bars(self, request: IngestionRequest) -> tuple[RawBarRecord, ...]:
        return (await self.fetch_dataset(request)).bars

    async def fetch_dataset(self, request: IngestionRequest) -> TiingoEodDataset:
        if request.source != self.adapter_name:
            raise TiingoDataProviderError("Provider source identity is inconsistent.")
        if request.timeframe is not Timeframe.ONE_DAY:
            raise TiingoDataProviderError("Tiingo Adapter supports daily Bars only.")
        if len(request.requested_symbols) != 1:
            raise TiingoDataProviderError("Tiingo request requires exactly one symbol.")
        mapping = self._mappings.resolve(request.requested_symbols[0], request.exchange)
        sessions = await self._requested_sessions(request, mapping)
        payload = await self._safe_get(
            self._prices_url(mapping.provider_symbol, request)
        )
        if not isinstance(payload, list):
            raise TiingoDataProviderError("Tiingo EOD response schema is invalid.")
        records = self._parse_records(payload, request)
        bars = self._bars(records, mapping, sessions, request.source)
        actions = self._actions(records, mapping)
        return TiingoEodDataset(
            provider_received_count=len(payload),
            records=records,
            bars=bars,
            actions=actions,
            bar_content_hash=self._hash_bars(bars),
            action_content_hash=self._hash_actions(actions),
        )

    async def _safe_get(self, url: str) -> object:
        try:
            return await self._transport.get_json(
                url, token=self._token, timeout_seconds=self._timeout_seconds
            )
        except TiingoDataProviderError:
            raise
        except Exception:
            raise TiingoDataProviderError("Tiingo request failed safely.") from None

    async def _requested_sessions(
        self, request: IngestionRequest, mapping: ProviderInstrumentMapping
    ) -> dict[date, TradingSession]:
        sessions = await self._calendar_store.get_calendar(
            request.exchange,
            request.start.date(),
            request.end.date(),
        )
        selected = {
            item.trading_date: item
            for item in sessions
            if item.session_name == "regular"
            and request.start <= item.close_time < request.end
        }
        if not selected:
            raise TiingoDataProviderError(
                "No explicit Trading Calendar sessions cover this request."
            )
        return selected

    @staticmethod
    def _parse_records(
        payload: list[object], request: IngestionRequest
    ) -> tuple[TiingoEodRecord, ...]:
        parsed: list[TiingoEodRecord] = []
        seen: set[date] = set()
        for item in payload:
            if not isinstance(item, Mapping):
                raise TiingoDataProviderError("Tiingo EOD record is malformed.")
            try:
                record = TiingoEodRecord.from_payload(item)
            except (ValueError, TypeError):
                raise TiingoDataProviderError(
                    "Tiingo EOD record is malformed."
                ) from None
            if not request.start.date() <= record.trading_date < request.end.date():
                continue
            if record.trading_date in seen:
                raise TiingoDataProviderError(
                    "Tiingo response contains a duplicate trading date."
                )
            seen.add(record.trading_date)
            parsed.append(record)
        if not parsed:
            raise TiingoDataProviderError(
                "Tiingo returned no records in the declared range."
            )
        return tuple(sorted(parsed, key=lambda item: item.trading_date))

    @staticmethod
    def _bars(
        records: tuple[TiingoEodRecord, ...],
        mapping: ProviderInstrumentMapping,
        sessions: Mapping[date, TradingSession],
        source: str,
    ) -> tuple[RawBarRecord, ...]:
        raw: list[RawBarRecord] = []
        for record in records:
            session = sessions.get(record.trading_date)
            if session is None:
                raise TiingoDataProviderError(
                    "Tiingo Bar has no matching explicit Trading Session."
                )
            close_time = session.close_time.astimezone(timezone.utc)
            raw.append(
                RawBarRecord(
                    raw_symbol=mapping.instrument.symbol,
                    raw_exchange=mapping.instrument.exchange,
                    raw_timestamp=close_time.isoformat(),
                    raw_open=record.open,
                    raw_high=record.high,
                    raw_low=record.low,
                    raw_close=record.close,
                    raw_volume=record.volume,
                    raw_timeframe=Timeframe.ONE_DAY,
                    source=source,
                )
            )
        return tuple(raw)

    @staticmethod
    def _actions(
        records: tuple[TiingoEodRecord, ...], mapping: ProviderInstrumentMapping
    ) -> tuple[RawCorporateActionRecord, ...]:
        actions: list[RawCorporateActionRecord] = []
        for record in records:
            dividend = Decimal(record.dividend_cash)
            split = Decimal(record.split_factor)
            created = datetime.combine(record.trading_date, time(), tzinfo=timezone.utc)
            if dividend > 0:
                actions.append(
                    RawCorporateActionRecord(
                        raw_action_id=uuid5(
                            NAMESPACE_URL,
                            "quantos:tiingo:"
                            f"{mapping.provider_symbol}:cash-dividend:"
                            f"{record.trading_date}",
                        ),
                        raw_instrument_id=mapping.instrument_id,
                        raw_symbol=mapping.instrument.symbol,
                        raw_exchange=mapping.instrument.exchange,
                        raw_action_type=CorporateActionType.CASH_DIVIDEND,
                        raw_ex_date=record.trading_date,
                        raw_cash_amount=record.dividend_cash,
                        raw_currency=mapping.currency,
                        raw_source=TIINGO_SOURCE_ID,
                        raw_created_at=created,
                    )
                )
            if split != 1:
                action_type = (
                    CorporateActionType.SPLIT
                    if split > 1
                    else CorporateActionType.REVERSE_SPLIT
                )
                actions.append(
                    RawCorporateActionRecord(
                        raw_action_id=uuid5(
                            NAMESPACE_URL,
                            "quantos:tiingo:"
                            f"{mapping.provider_symbol}:split:{record.trading_date}",
                        ),
                        raw_instrument_id=mapping.instrument_id,
                        raw_symbol=mapping.instrument.symbol,
                        raw_exchange=mapping.instrument.exchange,
                        raw_action_type=action_type,
                        raw_ex_date=record.trading_date,
                        raw_ratio_numerator=record.split_factor,
                        raw_ratio_denominator="1",
                        raw_source=TIINGO_SOURCE_ID,
                        raw_created_at=created,
                    )
                )
        return tuple(
            sorted(
                actions,
                key=lambda item: (str(item.raw_ex_date), str(item.raw_action_type)),
            )
        )

    @staticmethod
    def _hash_bars(records: tuple[RawBarRecord, ...]) -> str:
        payload = [record.model_dump(mode="json") for record in records]
        return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()

    @staticmethod
    def _hash_actions(records: tuple[RawCorporateActionRecord, ...]) -> str:
        payload = [record.model_dump(mode="json") for record in records]
        return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()

    @staticmethod
    def _metadata_url(provider_symbol: str) -> str:
        return f"{TIINGO_EOD_ENDPOINT}/{quote(provider_symbol, safe='')}"

    @staticmethod
    def _prices_url(provider_symbol: str, request: IngestionRequest) -> str:
        query = urlencode(
            {
                "startDate": request.start.date().isoformat(),
                "endDate": (request.end.date() - timedelta(days=1)).isoformat(),
                "resampleFreq": "daily",
            }
        )
        return f"{TIINGO_EOD_ENDPOINT}/{quote(provider_symbol, safe='')}/prices?{query}"
