"""QMT/XtData gateway contract and adapter without Windows SDK imports."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Protocol, Self
from uuid import UUID

from pydantic import BeforeValidator, Field, model_validator

from quantos.core.models.strategy import Sha256Hex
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
    ProviderInstrumentMappingCatalog,
    Sequence,
)


def _decimal_not_float(value: object) -> object:
    if isinstance(value, (float, bool)):
        raise ValueError("QMT_GATEWAY_SCHEMA_INVALID")
    return value


OptionalNonNegativeDecimal = Annotated[
    Decimal | None,
    BeforeValidator(_decimal_not_float),
    Field(default=None, ge=0, allow_inf_nan=False),
]


class QmtProviderFamily(StrEnum):
    QMT = "QMT"
    MINIQMT = "MINIQMT"
    XTDATA = "XTDATA"


class GatewayConnectionState(StrEnum):
    DISCONNECTED = "DISCONNECTED"
    CONNECTING = "CONNECTING"
    CONNECTED = "CONNECTED"
    DEGRADED = "DEGRADED"
    RECONNECTING = "RECONNECTING"
    FAILED = "FAILED"
    CLOSED = "CLOSED"


class GatewaySecurityMode(StrEnum):
    TEST_ONLY = "TEST_ONLY"
    MUTUAL_TLS = "MUTUAL_TLS"
    TLS_SHARED_SECRET = "TLS_SHARED_SECRET"


class QmtGatewayIdentity(FeedSealedModel):
    gateway_id: UUID
    boot_id: UUID
    gateway_version: NonEmptyStr
    provider_family: QmtProviderFamily
    source_class: Literal["A_SHARE_OPERATIONAL_MARKET_DATA_GATEWAY"] = (
        "A_SHARE_OPERATIONAL_MARKET_DATA_GATEWAY"
    )
    deployment_scope: Literal["LOCAL_OR_TRUSTED_LAN_ONLY"] = "LOCAL_OR_TRUSTED_LAN_ONLY"
    public_unauthenticated_endpoint: Literal[False] = False
    security_mode: GatewaySecurityMode
    transport_status: Literal["TRANSPORT_FOUNDATION_ONLY"] = "TRANSPORT_FOUNDATION_ONLY"
    sdk_runtime: Literal["WINDOWS_GATEWAY_ONLY"] = "WINDOWS_GATEWAY_ONLY"
    trading_functions_present: Literal[False] = False


class PaperGatewayHeartbeat(FeedSealedModel):
    gateway: QmtGatewayIdentity
    timestamp: UtcDateTime
    state: GatewayConnectionState
    sequence: Sequence
    subscribed_provider_symbols: tuple[NonEmptyStr, ...]
    qmt_connected: bool
    subscriptions_active: bool
    last_source_message_at: UtcDateTime | None = None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.subscriptions_active and not self.subscribed_provider_symbols:
            raise ValueError("QMT_GATEWAY_SUBSCRIPTION_STATE_INVALID")
        if self.qmt_connected and self.state not in {
            GatewayConnectionState.CONNECTED,
            GatewayConnectionState.DEGRADED,
        }:
            raise ValueError("QMT_GATEWAY_CONNECTION_STATE_INVALID")
        return self


class QmtGatewayQuoteMessage(FeedSealedModel):
    gateway: QmtGatewayIdentity
    provider_symbol: NonEmptyStr
    source_timestamp: UtcDateTime
    gateway_received_at: UtcDateTime
    gateway_sequence: Sequence
    provider_sequence: Sequence | None = None
    message_id: NonEmptyStr
    last_price: OptionalNonNegativeDecimal = None
    bid: OptionalNonNegativeDecimal = None
    ask: OptionalNonNegativeDecimal = None
    bid_size: OptionalNonNegativeDecimal = None
    ask_size: OptionalNonNegativeDecimal = None
    volume: OptionalNonNegativeDecimal = None
    turnover: OptionalNonNegativeDecimal = None

    @model_validator(mode="after")
    def source_precedes_gateway(self) -> Self:
        if self.source_timestamp > self.gateway_received_at:
            raise ValueError("QMT_GATEWAY_FUTURE_SOURCE_TIME")
        return self


class QmtGatewayBarMessage(FeedSealedModel):
    gateway: QmtGatewayIdentity
    provider_symbol: NonEmptyStr
    source_timestamp: UtcDateTime
    gateway_received_at: UtcDateTime
    gateway_sequence: Sequence
    provider_sequence: Sequence | None = None
    message_id: NonEmptyStr
    timeframe: NonEmptyStr
    open: OptionalNonNegativeDecimal
    high: OptionalNonNegativeDecimal
    low: OptionalNonNegativeDecimal
    close: OptionalNonNegativeDecimal
    volume: OptionalNonNegativeDecimal
    amount: OptionalNonNegativeDecimal = None

    @model_validator(mode="after")
    def source_precedes_gateway(self) -> Self:
        if self.source_timestamp > self.gateway_received_at:
            raise ValueError("QMT_GATEWAY_FUTURE_SOURCE_TIME")
        return self


class QmtGatewayErrorMessage(FeedSealedModel):
    gateway: QmtGatewayIdentity
    timestamp: UtcDateTime
    sequence: Sequence
    safe_error_code: NonEmptyStr
    retryable: bool
    credential_material_present: Literal[False] = False


class QmtGatewayClient(Protocol):
    @property
    def identity(self) -> QmtGatewayIdentity: ...

    async def connect(self) -> None: ...

    async def disconnect(self) -> None: ...

    async def health(self) -> bool: ...

    async def heartbeat(self) -> PaperGatewayHeartbeat: ...

    async def subscribe(self, provider_symbols: tuple[str, ...]) -> None: ...

    async def unsubscribe(self, provider_symbols: tuple[str, ...]) -> None: ...

    async def latest_quote(
        self, provider_symbol: str
    ) -> QmtGatewayQuoteMessage | None: ...

    async def latest_bar(self, provider_symbol: str) -> QmtGatewayBarMessage | None: ...

    async def latest_error(self) -> QmtGatewayErrorMessage | None: ...


class QmtMarketDataAdapter:
    """Provider contract adapter; contains no Risk, execution or accounting API."""

    def __init__(
        self,
        *,
        client: QmtGatewayClient,
        identity: PaperMarketDataProviderIdentity,
        mappings: ProviderInstrumentMappingCatalog,
        authority_hash: Sha256Hex,
        heartbeat_max_age_seconds: int,
        operational_clock: Callable[[], datetime],
    ) -> None:
        if identity.provider_id != str(client.identity.gateway_id):
            raise ValueError("QMT_GATEWAY_IDENTITY_MISMATCH")
        if heartbeat_max_age_seconds <= 0:
            raise ValueError("QMT_HEARTBEAT_POLICY_INVALID")
        self._client = client
        self._identity = identity
        self._mappings = mappings
        self._authority_hash = authority_hash
        self._heartbeat_max_age_seconds = heartbeat_max_age_seconds
        self._operational_clock = operational_clock
        self._connected = False
        self._last_heartbeat: PaperGatewayHeartbeat | None = None

    @property
    def identity(self) -> PaperMarketDataProviderIdentity:
        return self._identity

    @property
    def capabilities(self) -> PaperMarketDataProviderIdentity:
        return self._identity

    async def connect(self) -> None:
        if self._client.identity.gateway_id.hex != self._identity.provider_id.replace(
            "-", ""
        ):
            raise RuntimeError("QMT_GATEWAY_IDENTITY_MISMATCH")
        await self._client.connect()
        heartbeat = await self._client.heartbeat()
        if heartbeat.gateway != self._client.identity or not heartbeat.qmt_connected:
            await self._client.disconnect()
            raise RuntimeError("QMT_GATEWAY_NOT_READY")
        self._last_heartbeat = heartbeat
        self._connected = True

    async def disconnect(self) -> None:
        self._connected = False
        self._last_heartbeat = None
        await self._client.disconnect()

    async def health(self) -> bool:
        if not self._connected or not await self._client.health():
            return False
        heartbeat = await self._client.heartbeat()
        if heartbeat.gateway.boot_id != self._client.identity.boot_id:
            self._connected = False
            return False
        if (
            self._last_heartbeat is not None
            and heartbeat.sequence <= self._last_heartbeat.sequence
        ):
            return False
        now = self._operational_clock()
        if heartbeat.timestamp > now or now - heartbeat.timestamp > timedelta(
            seconds=self._heartbeat_max_age_seconds
        ):
            return False
        self._last_heartbeat = heartbeat
        return heartbeat.qmt_connected and heartbeat.subscriptions_active

    async def subscribe(self, instruments: tuple[FeedInstrument, ...]) -> None:
        symbols = tuple(
            self._mappings.instrument(
                instrument,
                OperationalProvider.QMT_GATEWAY,
                self._require_heartbeat().timestamp,
            ).provider_symbol
            for instrument in instruments
        )
        await self._client.subscribe(symbols)

    async def unsubscribe(self, instruments: tuple[FeedInstrument, ...]) -> None:
        symbols = tuple(
            self._mappings.instrument(
                instrument,
                OperationalProvider.QMT_GATEWAY,
                self._require_heartbeat().timestamp,
            ).provider_symbol
            for instrument in instruments
        )
        await self._client.unsubscribe(symbols)

    async def get_latest_error(self) -> QmtGatewayErrorMessage | None:
        error = await self._client.latest_error()
        if error is not None and error.gateway != self._client.identity:
            raise RuntimeError("QMT_GATEWAY_IDENTITY_MISMATCH")
        return error

    async def get_latest_quote(
        self, instrument: FeedInstrument
    ) -> OperationalPaperQuote | None:
        heartbeat = self._require_heartbeat()
        mapping = self._mappings.instrument(
            instrument, OperationalProvider.QMT_GATEWAY, heartbeat.timestamp
        )
        message = await self._client.latest_quote(mapping.provider_symbol)
        if message is None:
            return None
        if message.gateway != self._client.identity:
            raise RuntimeError("QMT_GATEWAY_IDENTITY_MISMATCH")
        if message.bid is None or message.ask is None:
            raise RuntimeError("QMT_GATEWAY_QUOTE_REQUIRED_FIELDS_MISSING")
        quantos_received_at = self._operational_clock()
        if quantos_received_at < message.gateway_received_at:
            raise RuntimeError("QMT_GATEWAY_RECEIVE_TIME_INVALID")
        return OperationalPaperQuote(
            instrument=mapping.instrument,
            timestamp=message.source_timestamp,
            received_at=quantos_received_at,
            provider_hash=self._identity.content_hash,
            authority_hash=self._authority_hash,
            message_id=message.message_id,
            sequence=message.gateway_sequence,
            source_hash=message.content_hash,
            bid=message.bid,
            ask=message.ask,
            bid_size=message.bid_size,
            ask_size=message.ask_size,
        )

    async def get_latest_bar(
        self, instrument: FeedInstrument
    ) -> OperationalPaperBar | None:
        heartbeat = self._require_heartbeat()
        mapping = self._mappings.instrument(
            instrument, OperationalProvider.QMT_GATEWAY, heartbeat.timestamp
        )
        message = await self._client.latest_bar(mapping.provider_symbol)
        if message is None:
            return None
        if message.gateway != self._client.identity:
            raise RuntimeError("QMT_GATEWAY_IDENTITY_MISMATCH")
        required = (
            message.open,
            message.high,
            message.low,
            message.close,
            message.volume,
        )
        if any(value is None for value in required):
            raise RuntimeError("QMT_GATEWAY_BAR_REQUIRED_FIELDS_MISSING")
        assert message.open is not None
        assert message.high is not None
        assert message.low is not None
        assert message.close is not None
        assert message.volume is not None
        quantos_received_at = self._operational_clock()
        if quantos_received_at < message.gateway_received_at:
            raise RuntimeError("QMT_GATEWAY_RECEIVE_TIME_INVALID")
        return OperationalPaperBar(
            instrument=mapping.instrument,
            timestamp=message.source_timestamp,
            received_at=quantos_received_at,
            provider_hash=self._identity.content_hash,
            authority_hash=self._authority_hash,
            message_id=message.message_id,
            sequence=message.gateway_sequence,
            source_hash=message.content_hash,
            timeframe=message.timeframe,
            open=message.open,
            high=message.high,
            low=message.low,
            close=message.close,
            volume=message.volume,
        )

    def _require_heartbeat(self) -> PaperGatewayHeartbeat:
        if not self._connected or self._last_heartbeat is None:
            raise RuntimeError("QMT_GATEWAY_DISCONNECTED")
        return self._last_heartbeat


def qmt_exchange(provider_symbol: str) -> Literal["SSE", "SZSE"]:
    """Provider suffix mapping only; never determines instrument identity."""
    suffix = provider_symbol.rsplit(".", maxsplit=1)[-1].upper()
    mapping: dict[str, Literal["SSE", "SZSE"]] = {
        "SH": "SSE",
        "SSE": "SSE",
        "SZ": "SZSE",
        "SZSE": "SZSE",
    }
    if suffix not in mapping:
        raise ValueError("QMT_EXCHANGE_UNSUPPORTED")
    return mapping[suffix]
