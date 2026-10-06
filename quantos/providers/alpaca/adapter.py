"""Alpaca market-data-only adapter with injected transport and SecretStr boundary."""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Protocol, Self

from pydantic import BeforeValidator, Field, SecretStr, model_validator

from quantos.core.time import require_timezone_aware
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.execution.paper_feed_models import (
    FeedInstrument,
    FeedSealedModel,
    OperationalPaperBar,
    OperationalPaperQuote,
    PaperMarketDataProviderIdentity,
)
from quantos.providers.operational_models import (
    OperationalProvider,
    ProviderInstrumentMapping,
    ProviderInstrumentMappingCatalog,
    Sequence,
)


def _exact(value: object) -> object:
    if isinstance(value, (float, bool)):
        raise ValueError("ALPACA_MARKET_DATA_SCHEMA_INVALID")
    return value


AlpacaPrice = Annotated[
    Decimal,
    BeforeValidator(_exact),
    Field(gt=0, allow_inf_nan=False),
]
AlpacaSize = Annotated[
    Decimal | None,
    BeforeValidator(_exact),
    Field(default=None, ge=0, allow_inf_nan=False),
]


class AlpacaFeedClass(StrEnum):
    TEST_ONLY = "TEST_ONLY"
    IEX_LIMITED = "IEX_LIMITED"
    SIP_CONSOLIDATED = "SIP_CONSOLIDATED"
    UNVERIFIED = "US_FEED_CAPABILITY_UNVERIFIED"


class AlpacaSourceMode(StrEnum):
    STREAMING = "STREAMING"
    LATEST_HTTP = "LATEST_HTTP"


class AlpacaCredentials(FeedSealedModel):
    """Runtime-only wrapper. Its content hash must never enter an artifact."""

    api_key: SecretStr
    api_secret: SecretStr
    storage_policy: Literal["RUNTIME_ONLY_NEVER_PERSIST"] = "RUNTIME_ONLY_NEVER_PERSIST"

    @classmethod
    def from_environment(cls) -> Self | None:
        key = os.environ.get("QUANTOS_ALPACA_API_KEY")
        secret = os.environ.get("QUANTOS_ALPACA_API_SECRET")
        if not key or not secret:
            return None
        return cls(api_key=SecretStr(key), api_secret=SecretStr(secret))

    @model_validator(mode="after")
    def not_empty(self) -> Self:
        if (
            not self.api_key.get_secret_value()
            or not self.api_secret.get_secret_value()
        ):
            raise ValueError("ALPACA_CREDENTIALS_MISSING")
        return self


class AlpacaFeedIdentity(FeedSealedModel):
    feed_class: AlpacaFeedClass
    source_mode: AlpacaSourceMode
    asset_class: Literal["US_EQUITY_ETF"] = "US_EQUITY_ETF"
    quote_schema: Literal["ALPACA_QUOTE_V1"] = "ALPACA_QUOTE_V1"
    bar_schema: Literal["ALPACA_BAR_V1"] = "ALPACA_BAR_V1"
    trading_api_enabled: Literal[False] = False
    silent_fallback_allowed: Literal[False] = False


class AlpacaQuotePayload(FeedSealedModel):
    provider_symbol: NonEmptyStr
    timestamp: UtcDateTime
    received_at: UtcDateTime
    message_id: NonEmptyStr
    sequence: Sequence
    bid: AlpacaPrice
    ask: AlpacaPrice
    bid_size: AlpacaSize = None
    ask_size: AlpacaSize = None


class AlpacaBarPayload(FeedSealedModel):
    provider_symbol: NonEmptyStr
    timestamp: UtcDateTime
    received_at: UtcDateTime
    message_id: NonEmptyStr
    sequence: Sequence
    timeframe: NonEmptyStr
    open: AlpacaPrice
    high: AlpacaPrice
    low: AlpacaPrice
    close: AlpacaPrice
    volume: Annotated[
        Decimal,
        BeforeValidator(_exact),
        Field(ge=0, allow_inf_nan=False),
    ]


class AlpacaMarketDataTransport(Protocol):
    @property
    def feed_identity(self) -> AlpacaFeedIdentity: ...

    async def connect(self, credentials: AlpacaCredentials) -> None: ...

    async def disconnect(self) -> None: ...

    async def health(self) -> bool: ...

    async def subscribe(self, symbols: tuple[str, ...]) -> None: ...

    async def unsubscribe(self, symbols: tuple[str, ...]) -> None: ...

    async def latest_quote(self, symbol: str) -> AlpacaQuotePayload | None: ...

    async def latest_bar(self, symbol: str) -> AlpacaBarPayload | None: ...


class AlpacaMarketDataAdapter:
    """Market data only. There is deliberately no order/trading method."""

    def __init__(
        self,
        *,
        transport: AlpacaMarketDataTransport,
        credentials: AlpacaCredentials | None,
        feed_identity: AlpacaFeedIdentity,
        identity: PaperMarketDataProviderIdentity,
        mappings: ProviderInstrumentMappingCatalog,
        authority_hash: str,
        operational_clock: Callable[[], datetime],
    ) -> None:
        if transport.feed_identity != feed_identity:
            raise ValueError("ALPACA_FEED_AUTHORITY_MISMATCH")
        if identity.provider_id != OperationalProvider.ALPACA_MARKET_DATA.value:
            raise ValueError("ALPACA_PROVIDER_IDENTITY_MISMATCH")
        self._transport = transport
        self._credentials = credentials
        self._feed_identity = feed_identity
        self._identity = identity
        self._mappings = mappings
        self._authority_hash = authority_hash
        self._operational_clock = operational_clock
        self._connected = False
        self._subscriptions: tuple[FeedInstrument, ...] = ()

    @property
    def identity(self) -> PaperMarketDataProviderIdentity:
        return self._identity

    @property
    def capabilities(self) -> PaperMarketDataProviderIdentity:
        return self._identity

    @property
    def feed_identity(self) -> AlpacaFeedIdentity:
        return self._feed_identity

    async def connect(self) -> None:
        if self._credentials is None:
            raise RuntimeError("ALPACA_CREDENTIALS_MISSING")
        if self._feed_identity.feed_class is AlpacaFeedClass.UNVERIFIED:
            raise RuntimeError("ALPACA_FEED_CAPABILITY_UNVERIFIED")
        try:
            await self._transport.connect(self._credentials)
        except Exception:
            raise RuntimeError("ALPACA_MARKET_DATA_CONNECTION_FAILED") from None
        self._connected = True

    async def disconnect(self) -> None:
        self._connected = False
        self._subscriptions = ()
        try:
            await self._transport.disconnect()
        except Exception:
            raise RuntimeError("ALPACA_MARKET_DATA_DISCONNECT_FAILED") from None

    async def health(self) -> bool:
        if not self._connected:
            return False
        try:
            return await self._transport.health()
        except Exception:
            return False

    async def subscribe(self, instruments: tuple[FeedInstrument, ...]) -> None:
        symbols = tuple(
            self._mappings.instrument(
                instrument,
                OperationalProvider.ALPACA_MARKET_DATA,
                self._mapping_time(),
            ).provider_symbol
            for instrument in instruments
        )
        try:
            await self._transport.subscribe(symbols)
        except Exception:
            raise RuntimeError("ALPACA_MARKET_DATA_SUBSCRIPTION_FAILED") from None
        self._subscriptions = instruments

    async def unsubscribe(self, instruments: tuple[FeedInstrument, ...]) -> None:
        symbols = tuple(
            self._mappings.instrument(
                instrument,
                OperationalProvider.ALPACA_MARKET_DATA,
                self._mapping_time(),
            ).provider_symbol
            for instrument in instruments
        )
        await self._transport.unsubscribe(symbols)
        self._subscriptions = tuple(
            instrument
            for instrument in self._subscriptions
            if instrument not in instruments
        )

    async def get_latest_quote(
        self, instrument: FeedInstrument
    ) -> OperationalPaperQuote | None:
        mapping = self._mapping(instrument)
        payload = await self._transport.latest_quote(mapping.provider_symbol)
        if payload is None:
            return None
        if payload.provider_symbol != mapping.provider_symbol:
            raise RuntimeError("ALPACA_PROVIDER_SYMBOL_MISMATCH")
        return OperationalPaperQuote(
            instrument=mapping.instrument,
            timestamp=payload.timestamp,
            received_at=payload.received_at,
            provider_hash=self._identity.content_hash,
            authority_hash=self._authority_hash,
            message_id=payload.message_id,
            sequence=payload.sequence,
            source_hash=payload.content_hash,
            bid=payload.bid,
            ask=payload.ask,
            bid_size=payload.bid_size,
            ask_size=payload.ask_size,
        )

    async def get_latest_bar(
        self, instrument: FeedInstrument
    ) -> OperationalPaperBar | None:
        mapping = self._mapping(instrument)
        payload = await self._transport.latest_bar(mapping.provider_symbol)
        if payload is None:
            return None
        if payload.provider_symbol != mapping.provider_symbol:
            raise RuntimeError("ALPACA_PROVIDER_SYMBOL_MISMATCH")
        return OperationalPaperBar(
            instrument=mapping.instrument,
            timestamp=payload.timestamp,
            received_at=payload.received_at,
            provider_hash=self._identity.content_hash,
            authority_hash=self._authority_hash,
            message_id=payload.message_id,
            sequence=payload.sequence,
            source_hash=payload.content_hash,
            timeframe=payload.timeframe,
            open=payload.open,
            high=payload.high,
            low=payload.low,
            close=payload.close,
            volume=payload.volume,
        )

    def _mapping(self, instrument: FeedInstrument) -> ProviderInstrumentMapping:
        if instrument not in self._subscriptions:
            raise RuntimeError("ALPACA_SYMBOL_NOT_SUBSCRIBED")
        return self._mappings.instrument(
            instrument,
            OperationalProvider.ALPACA_MARKET_DATA,
            self._mapping_time(),
        )

    def _mapping_time(self) -> datetime:
        """Mapping authority uses an explicit injected operational clock."""
        return require_timezone_aware(self._operational_clock())
