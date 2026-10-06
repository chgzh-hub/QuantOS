"""TEST_ONLY dual-market provider and rule fixtures for M6-03."""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import SecretStr

from quantos.execution.market_rule_authority import (
    CnAshareMarketRuleAuthority,
    CnPriceLimitMode,
    CnPriceLimitRule,
    MarketCalendarProvider,
    MarketRuleAuthorityRouter,
    MarketSessionPolicy,
    SessionSegment,
    UsEquityMarketRuleAuthority,
)
from quantos.execution.paper_feed_models import (
    FeedInstrument,
    PaperMarketDataProviderIdentity,
)
from quantos.providers.alpaca.adapter import (
    AlpacaBarPayload,
    AlpacaCredentials,
    AlpacaFeedClass,
    AlpacaFeedIdentity,
    AlpacaMarketDataAdapter,
    AlpacaQuotePayload,
    AlpacaSourceMode,
)
from quantos.providers.operational_models import (
    MappingStatus,
    OperationalMarket,
    OperationalProvider,
    ProviderInstrumentMapping,
    ProviderInstrumentMappingCatalog,
)
from quantos.providers.qmt.gateway import (
    GatewayConnectionState,
    GatewaySecurityMode,
    PaperGatewayHeartbeat,
    QmtGatewayBarMessage,
    QmtGatewayErrorMessage,
    QmtGatewayIdentity,
    QmtGatewayQuoteMessage,
    QmtMarketDataAdapter,
    QmtProviderFamily,
)

CN_NOW = datetime(2026, 10, 6, 2, 0, tzinfo=timezone.utc)
US_NOW = datetime(2026, 10, 6, 14, 0, tzinfo=timezone.utc)
CN_ETF = FeedInstrument(
    instrument_id=UUID("00000000-0000-0000-0000-000000510300"),
    symbol="510300",
    exchange="SSE",
)
US_ETF = FeedInstrument(
    instrument_id=UUID("00000000-0000-0000-0000-000000000001"),
    symbol="SPY",
    exchange="ARCX",
)
QMT_AUTHORITY_HASH = "a" * 64
ALPACA_AUTHORITY_HASH = "b" * 64


class WeekdayCalendar(MarketCalendarProvider):
    identity = "TEST_ONLY_WEEKDAY_CALENDAR"

    def is_session_date(self, value: date) -> bool:
        return value.weekday() < 5


def mappings() -> tuple[ProviderInstrumentMapping, ProviderInstrumentMapping]:
    return (
        ProviderInstrumentMapping(
            mapping_id=UUID("10000000-0000-0000-0000-000000000001"),
            version="TEST_ONLY_1",
            provider=OperationalProvider.QMT_GATEWAY,
            provider_symbol="510300.SH",
            instrument=CN_ETF,
            market=OperationalMarket.CN,
            status=MappingStatus.TEST_ONLY,
            operator_reference="TEST_ONLY_CANDIDATE_SCOPE",
            effective_from=datetime(2000, 1, 1, tzinfo=timezone.utc),
        ),
        ProviderInstrumentMapping(
            mapping_id=UUID("20000000-0000-0000-0000-000000000001"),
            version="TEST_ONLY_1",
            provider=OperationalProvider.ALPACA_MARKET_DATA,
            provider_symbol="SPY",
            instrument=US_ETF,
            market=OperationalMarket.US,
            status=MappingStatus.TEST_ONLY,
            operator_reference="TEST_ONLY_CANDIDATE_SCOPE",
            effective_from=datetime(2000, 1, 1, tzinfo=timezone.utc),
        ),
    )


def mapping_catalog() -> ProviderInstrumentMappingCatalog:
    return ProviderInstrumentMappingCatalog(mappings())


def gateway_identity(*, boot: int = 1) -> QmtGatewayIdentity:
    return QmtGatewayIdentity(
        gateway_id=UUID("30000000-0000-0000-0000-000000000001"),
        boot_id=UUID(int=boot),
        gateway_version="TEST_ONLY_1",
        provider_family=QmtProviderFamily.XTDATA,
        security_mode=GatewaySecurityMode.TEST_ONLY,
    )


class FakeQmtGatewayClient:
    def __init__(self, identity: QmtGatewayIdentity | None = None) -> None:
        self.identity = identity or gateway_identity()
        self.connected = False
        self.qmt_available = True
        self.fail_connect = False
        self.sequence = 0
        self.subscriptions: tuple[str, ...] = ()
        self.quote: QmtGatewayQuoteMessage | None = None
        self.bar: QmtGatewayBarMessage | None = None
        self.error: QmtGatewayErrorMessage | None = None

    async def connect(self) -> None:
        if self.fail_connect:
            raise RuntimeError("TEST_ONLY_GATEWAY_OFFLINE")
        self.connected = True

    async def disconnect(self) -> None:
        self.connected = False
        self.subscriptions = ()

    async def health(self) -> bool:
        return self.connected

    async def heartbeat(self) -> PaperGatewayHeartbeat:
        self.sequence += 1
        return PaperGatewayHeartbeat(
            gateway=self.identity,
            timestamp=CN_NOW,
            state=(
                GatewayConnectionState.CONNECTED
                if self.connected
                else GatewayConnectionState.DISCONNECTED
            ),
            sequence=self.sequence,
            subscribed_provider_symbols=self.subscriptions,
            qmt_connected=self.connected and self.qmt_available,
            subscriptions_active=bool(self.subscriptions),
            last_source_message_at=CN_NOW if self.subscriptions else None,
        )

    async def subscribe(self, provider_symbols: tuple[str, ...]) -> None:
        if not self.connected:
            raise RuntimeError("TEST_ONLY_GATEWAY_OFFLINE")
        self.subscriptions = provider_symbols

    async def unsubscribe(self, provider_symbols: tuple[str, ...]) -> None:
        self.subscriptions = tuple(
            item for item in self.subscriptions if item not in provider_symbols
        )

    async def latest_quote(self, provider_symbol: str) -> QmtGatewayQuoteMessage | None:
        return self.quote

    async def latest_bar(self, provider_symbol: str) -> QmtGatewayBarMessage | None:
        return self.bar

    async def latest_error(self) -> QmtGatewayErrorMessage | None:
        return self.error


def qmt_adapter(
    client: FakeQmtGatewayClient | None = None,
) -> tuple[QmtMarketDataAdapter, FakeQmtGatewayClient]:
    actual = client or FakeQmtGatewayClient()
    identity = PaperMarketDataProviderIdentity(
        provider_id=str(actual.identity.gateway_id),
        provider_version="TEST_ONLY_1",
        environment="TEST_ONLY",
        supported_instruments=(CN_ETF,),
        supported_schemas=("QUOTE_V1", "BAR_V1"),
        supported_timeframes=("1m",),
    )
    return (
        QmtMarketDataAdapter(
            client=actual,
            identity=identity,
            mappings=mapping_catalog(),
            authority_hash=QMT_AUTHORITY_HASH,
            heartbeat_max_age_seconds=60,
            operational_clock=lambda: CN_NOW,
        ),
        actual,
    )


def qmt_quote(**changes: Any) -> QmtGatewayQuoteMessage:
    values: dict[str, Any] = {
        "gateway": gateway_identity(),
        "provider_symbol": "510300.SH",
        "source_timestamp": CN_NOW,
        "gateway_received_at": CN_NOW,
        "gateway_sequence": 1,
        "message_id": "TEST_QMT_QUOTE_1",
        "last_price": "4.000",
        "bid": "3.999",
        "ask": "4.001",
        "bid_size": "100",
        "ask_size": "200",
        "volume": "1000",
        "turnover": "4000",
    }
    values.update(changes)
    return QmtGatewayQuoteMessage.model_validate(values)


def qmt_error(**changes: Any) -> QmtGatewayErrorMessage:
    values: dict[str, Any] = {
        "gateway": gateway_identity(),
        "timestamp": CN_NOW,
        "sequence": 1,
        "safe_error_code": "TEST_ONLY_SOURCE_UNAVAILABLE",
        "retryable": True,
    }
    values.update(changes)
    return QmtGatewayErrorMessage.model_validate(values)


def qmt_bar(**changes: Any) -> QmtGatewayBarMessage:
    values: dict[str, Any] = {
        "gateway": gateway_identity(),
        "provider_symbol": "510300.SH",
        "source_timestamp": CN_NOW,
        "gateway_received_at": CN_NOW,
        "gateway_sequence": 1,
        "message_id": "TEST_QMT_BAR_1",
        "timeframe": "1m",
        "open": "4.000",
        "high": "4.010",
        "low": "3.990",
        "close": "4.005",
        "volume": "1000",
        "amount": "4000",
    }
    values.update(changes)
    return QmtGatewayBarMessage.model_validate(values)


class FakeAlpacaTransport:
    def __init__(self, feed_identity: AlpacaFeedIdentity | None = None) -> None:
        self.feed_identity = feed_identity or AlpacaFeedIdentity(
            feed_class=AlpacaFeedClass.TEST_ONLY,
            source_mode=AlpacaSourceMode.STREAMING,
        )
        self.connected = False
        self.fail_connect = False
        self.fail_subscribe = False
        self.subscriptions: tuple[str, ...] = ()
        self.quote: AlpacaQuotePayload | None = None
        self.bar: AlpacaBarPayload | None = None

    async def connect(self, credentials: AlpacaCredentials) -> None:
        if self.fail_connect:
            raise RuntimeError("TEST_ONLY_AUTH_OR_CONNECTION_FAILURE")
        assert credentials.api_key.get_secret_value()
        self.connected = True

    async def disconnect(self) -> None:
        self.connected = False
        self.subscriptions = ()

    async def health(self) -> bool:
        return self.connected

    async def subscribe(self, symbols: tuple[str, ...]) -> None:
        if self.fail_subscribe:
            raise RuntimeError("TEST_ONLY_SUBSCRIPTION_FAILURE")
        self.subscriptions = symbols

    async def unsubscribe(self, symbols: tuple[str, ...]) -> None:
        self.subscriptions = tuple(
            item for item in self.subscriptions if item not in symbols
        )

    async def latest_quote(self, symbol: str) -> AlpacaQuotePayload | None:
        return self.quote

    async def latest_bar(self, symbol: str) -> AlpacaBarPayload | None:
        return self.bar


def alpaca_adapter(
    *,
    credentials: bool = True,
    transport: FakeAlpacaTransport | None = None,
) -> tuple[AlpacaMarketDataAdapter, FakeAlpacaTransport]:
    actual = transport or FakeAlpacaTransport()
    identity = PaperMarketDataProviderIdentity(
        provider_id=OperationalProvider.ALPACA_MARKET_DATA.value,
        provider_version="TEST_ONLY_1",
        environment="TEST_ONLY",
        supported_instruments=(US_ETF,),
        supported_schemas=("QUOTE_V1", "BAR_V1"),
        supported_timeframes=("1m",),
    )
    creds = (
        AlpacaCredentials(
            api_key=SecretStr("TEST_ONLY_NOT_A_REAL_KEY"),
            api_secret=SecretStr("TEST_ONLY_NOT_A_REAL_SECRET"),
        )
        if credentials
        else None
    )
    return (
        AlpacaMarketDataAdapter(
            transport=actual,
            credentials=creds,
            feed_identity=actual.feed_identity,
            identity=identity,
            mappings=mapping_catalog(),
            authority_hash=ALPACA_AUTHORITY_HASH,
            operational_clock=lambda: US_NOW,
        ),
        actual,
    )


def alpaca_quote(**changes: Any) -> AlpacaQuotePayload:
    values: dict[str, Any] = {
        "provider_symbol": "SPY",
        "timestamp": US_NOW,
        "received_at": US_NOW,
        "message_id": "TEST_ALPACA_QUOTE_1",
        "sequence": 1,
        "bid": "600.00",
        "ask": "600.01",
        "bid_size": "10",
        "ask_size": "12",
    }
    values.update(changes)
    return AlpacaQuotePayload.model_validate(values)


def alpaca_bar(**changes: Any) -> AlpacaBarPayload:
    values: dict[str, Any] = {
        "provider_symbol": "SPY",
        "timestamp": US_NOW,
        "received_at": US_NOW,
        "message_id": "TEST_ALPACA_BAR_1",
        "sequence": 1,
        "timeframe": "1m",
        "open": "600.00",
        "high": "601.00",
        "low": "599.00",
        "close": "600.50",
        "volume": "1000",
    }
    values.update(changes)
    return AlpacaBarPayload.model_validate(values)


def rule_router() -> tuple[
    MarketRuleAuthorityRouter,
    CnAshareMarketRuleAuthority,
    UsEquityMarketRuleAuthority,
]:
    cn_session = MarketSessionPolicy(
        policy_id="CN_TEST_SESSION",
        version="1",
        timezone="Asia/Shanghai",
        segments=(
            SessionSegment(name="AM", opens_at=time(9, 30), closes_at=time(11, 30)),
            SessionSegment(name="PM", opens_at=time(13), closes_at=time(15)),
        ),
        calendar_provider_identity=WeekdayCalendar.identity,
    )
    us_session = MarketSessionPolicy(
        policy_id="US_TEST_SESSION",
        version="1",
        timezone="America/New_York",
        segments=(
            SessionSegment(name="REGULAR", opens_at=time(9, 30), closes_at=time(16)),
        ),
        calendar_provider_identity=WeekdayCalendar.identity,
    )
    cn = CnAshareMarketRuleAuthority(
        version="TEST_ONLY_ETF_1",
        instrument=CN_ETF,
        exchange="SSE",
        instrument_type="ETF",
        board_segment="SSE_FUND",
        buy_lot_size=100,
        sell_lot_size=100,
        tick_size=Decimal("0.001"),
        price_limit_rule=CnPriceLimitRule(
            rule_id="TEST_ONLY_CN_ETF_LIMIT",
            version="1",
            mode=CnPriceLimitMode.PERCENTAGE_BOUNDS,
            upper_percent=Decimal("0.10"),
            lower_percent=Decimal("0.10"),
            reference_price_authority="TEST_ONLY_PREVIOUS_CLOSE_AUTHORITY",
        ),
        session_policy=cn_session,
        source_reference="TEST_ONLY_RULE_FIXTURE_NOT_PRODUCTION",
    )
    us = UsEquityMarketRuleAuthority(
        version="TEST_ONLY_US_ETF_1",
        instrument=US_ETF,
        market_scope="US_REGULAR_SESSION_TEST_ONLY",
        tick_size=Decimal("0.01"),
        session_policy=us_session,
        source_reference="TEST_ONLY_RULE_FIXTURE_NOT_PRODUCTION",
    )
    return MarketRuleAuthorityRouter((cn, us), (WeekdayCalendar(),)), cn, us
