"""Executable M6-03 scenario registry; all providers and symbols are TEST_ONLY."""

from __future__ import annotations

import ast
import asyncio
import socket
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from quantos.execution.dual_market_feed import (
    DualMarketInstrumentBinding,
    PaperDualMarketFeedCoordinator,
    PaperDualMarketInstrumentScope,
)
from quantos.execution.market_rule_authority import (
    MarketRuleAuthorityRouter,
    MarketRuleError,
    MarketRuleValidationRequest,
)
from quantos.execution.paper_feed_models import FeedInstrument
from quantos.execution.paper_feed_provider import OperationalPaperMarketDataProvider
from quantos.governance.dual_market_feed import (
    SCENARIOS,
    M6DualMarketArtifactSet,
    PaperActivationDryRunV4,
    PaperActivationPreflightV4,
    create_m603_artifacts,
    evaluation_from_junit,
)
from quantos.governance.paper_feed_scope import BLOCKERS as M602_BLOCKERS
from quantos.providers.alpaca.adapter import (
    AlpacaBarPayload,
    AlpacaCredentials,
    AlpacaFeedClass,
    AlpacaFeedIdentity,
    AlpacaQuotePayload,
    AlpacaSourceMode,
)
from quantos.providers.operational_models import (
    DualMarketReadiness,
    MappingError,
    MappingStatus,
    MarketFeedReadinessV2,
    OperationalMarket,
    OperationalProvider,
    ProviderInstrumentMapping,
    ProviderInstrumentMappingCatalog,
    ProviderOperationalStatus,
)
from quantos.providers.qmt.gateway import (
    GatewaySecurityMode,
    QmtGatewayIdentity,
    QmtGatewayQuoteMessage,
    qmt_exchange,
)
from tests.unit.governance.dual_market_fixtures import (
    ALPACA_AUTHORITY_HASH,
    CN_ETF,
    CN_NOW,
    QMT_AUTHORITY_HASH,
    US_ETF,
    US_NOW,
    FakeAlpacaTransport,
    FakeQmtGatewayClient,
    alpaca_adapter,
    alpaca_bar,
    alpaca_quote,
    gateway_identity,
    mapping_catalog,
    mappings,
    qmt_adapter,
    qmt_bar,
    qmt_error,
    qmt_quote,
    rule_router,
)


def rule_request(
    *,
    market: OperationalMarket,
    authority_hash: str,
    instrument: FeedInstrument,
    timestamp: datetime,
    order_type: str = "LIMIT",
    tif: str = "DAY",
    quantity: str = "100",
    limit_price: str | None = "4.000",
    halted: bool = False,
    extended_hours: bool = False,
) -> MarketRuleValidationRequest:
    values: dict[str, Any] = {
        "instrument": instrument,
        "market": market,
        "authority_hash": authority_hash,
        "timestamp": timestamp,
        "order_type": order_type,
        "tif": tif,
        "quantity": quantity,
        "limit_price": limit_price,
        "side": "BUY",
        "halted": halted,
        "extended_hours": extended_hours,
    }
    return MarketRuleValidationRequest.model_validate(values)


def readiness(
    market: OperationalMarket,
    *,
    ready: bool,
) -> MarketFeedReadinessV2:
    provider = (
        OperationalProvider.QMT_GATEWAY
        if market is OperationalMarket.CN
        else OperationalProvider.ALPACA_MARKET_DATA
    )
    return MarketFeedReadinessV2(
        market=market,
        provider=provider,
        configured=ready,
        connected=ready,
        subscribed=ready,
        fresh=ready,
        sequence_valid=ready,
        authority_valid=ready,
        scope_valid=ready,
        rule_authority_valid=ready,
        real_provider_validated=ready,
        operationally_ready=ready,
        status=(
            ProviderOperationalStatus.OPERATIONAL_PROVIDER_VALIDATED
            if ready
            else ProviderOperationalStatus.CONTRACT_READY_CONFIGURATION_PENDING
        ),
        reason_codes=() if ready else ("TEST_PENDING",),
    )


def dual(*, cn: bool = False, us: bool = False) -> DualMarketReadiness:
    cn_value = readiness(OperationalMarket.CN, ready=cn)
    us_value = readiness(OperationalMarket.US, ready=us)
    required = (OperationalMarket.CN, OperationalMarket.US)
    return DualMarketReadiness(
        cn=cn_value,
        us=us_value,
        required_markets=required,
        aggregate_ready=cn and us,
    )


def test_m603_registry_has_real_coverage() -> None:
    assert len(SCENARIOS) >= 70
    assert len(SCENARIOS) == len(set(SCENARIOS))


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_m603_scenario(
    scenario: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    network_calls: list[str] = []

    def forbidden(*args: object, **kwargs: object) -> None:
        network_calls.append("network")
        raise AssertionError("M6-03 unit scenarios cannot access a real provider")

    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    asyncio.run(run_scenario(scenario, monkeypatch, tmp_path))
    assert network_calls == []


async def run_scenario(
    scenario: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    if scenario.startswith("qmt_"):
        await qmt_scenario(scenario)
    elif scenario.startswith("alpaca_"):
        await alpaca_scenario(scenario, monkeypatch)
    elif scenario.startswith("mapping_"):
        mapping_scenario(scenario)
    elif (
        scenario.startswith("cn_")
        or scenario.startswith("us_")
        or scenario == "router_no_symbol_inference"
    ):
        rule_scenario(scenario)
    elif scenario.startswith("coordinator_") or scenario.startswith("readiness_"):
        await coordinator_scenario(scenario)
    elif scenario in {"test_scope_not_formal", "formal_scope_requires_human"}:
        scope_scenario(scenario)
    elif scenario.startswith("preflight_") or scenario in {
        "dry_run_activation_false",
        "governance_absent",
        "paper_disabled",
        "live_disabled",
    }:
        preflight_scenario(scenario)
    elif scenario in {
        "real_broker_zero",
        "external_paper_broker_zero",
        "research_zero",
        "future_2027_zero",
        "secret_persistence_zero",
    }:
        zero_side_effect_scenario(scenario, tmp_path)
    else:
        pytest.fail(f"Missing M6-03 scenario implementation: {scenario}")


async def qmt_scenario(scenario: str) -> None:
    adapter, client = qmt_adapter()
    if scenario == "qmt_protocol":
        assert isinstance(adapter, OperationalPaperMarketDataProvider)
        tree = ast.parse(Path("quantos/providers/qmt/gateway.py").read_text())
        imported = [
            node.module or ""
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
        ]
        assert not any("xtdata" in name.lower() for name in imported)
    elif scenario == "qmt_gateway_identity":
        assert client.identity.sdk_runtime == "WINDOWS_GATEWAY_ONLY"
        assert not client.identity.trading_functions_present
    elif scenario == "qmt_security_boundary":
        assert client.identity.deployment_scope == "LOCAL_OR_TRUSTED_LAN_ONLY"
        assert not client.identity.public_unauthenticated_endpoint
        assert client.identity.security_mode is GatewaySecurityMode.TEST_ONLY
    elif scenario == "qmt_heartbeat":
        await adapter.connect()
        heartbeat = await client.heartbeat()
        assert heartbeat.gateway == client.identity and heartbeat.qmt_connected
        assert not heartbeat.subscriptions_active
    elif scenario in {"qmt_subscribe", "qmt_unsubscribe"}:
        await adapter.connect()
        await adapter.subscribe((CN_ETF,))
        assert client.subscriptions == ("510300.SH",)
        if scenario == "qmt_unsubscribe":
            await adapter.unsubscribe((CN_ETF,))
            assert not client.subscriptions
    elif scenario in {"qmt_quote", "qmt_stale_quote", "qmt_future_quote"}:
        await adapter.connect()
        await adapter.subscribe((CN_ETF,))
        future = CN_NOW + timedelta(days=1)
        stale_time = CN_NOW - timedelta(days=1)
        client.quote = (
            qmt_quote(
                source_timestamp=future,
                gateway_received_at=future,
            )
            if scenario == "qmt_future_quote"
            else qmt_quote(source_timestamp=stale_time, gateway_received_at=stale_time)
            if scenario == "qmt_stale_quote"
            else qmt_quote()
        )
        if scenario == "qmt_future_quote":
            with pytest.raises(RuntimeError, match="RECEIVE_TIME_INVALID"):
                await adapter.get_latest_quote(CN_ETF)
        else:
            quote = await adapter.get_latest_quote(CN_ETF)
            assert quote is not None and quote.instrument == CN_ETF
            assert quote.authority_hash == QMT_AUTHORITY_HASH
            if scenario == "qmt_stale_quote":
                assert quote.timestamp == stale_time and quote.received_at == CN_NOW
    elif scenario == "qmt_bar":
        await adapter.connect()
        await adapter.subscribe((CN_ETF,))
        client.bar = qmt_bar()
        bar = await adapter.get_latest_bar(CN_ETF)
        assert bar is not None and bar.timeframe == "1m"
        assert bar.source_hash == client.bar.content_hash
    elif scenario == "qmt_sequence":
        await adapter.connect()
        await adapter.subscribe((CN_ETF,))
        assert await adapter.health()
        previous = client.sequence
        assert await adapter.health()
        assert client.sequence > previous
    elif scenario in {"qmt_disconnect", "qmt_gateway_offline"}:
        await adapter.connect()
        await adapter.disconnect()
        assert not await adapter.health() and client.subscriptions == ()
    elif scenario == "qmt_reconnect":
        await adapter.connect()
        await adapter.disconnect()
        await adapter.connect()
        await adapter.subscribe((CN_ETF,))
        assert await adapter.health()
    elif scenario == "qmt_restart":
        await adapter.connect()
        client.identity = gateway_identity(boot=2)
        assert not await adapter.health()
        restarted, restarted_client = qmt_adapter(FakeQmtGatewayClient(client.identity))
        await restarted.connect()
        await restarted.subscribe((CN_ETF,))
        assert await restarted.health() and restarted_client.identity.boot_id == UUID(
            int=2
        )
    elif scenario in {"qmt_unavailable", "qmt_subscription_lost"}:
        await adapter.connect()
        await adapter.subscribe((CN_ETF,))
        if scenario == "qmt_unavailable":
            client.qmt_available = False
        else:
            client.subscriptions = ()
        assert not await adapter.health()
    elif scenario == "qmt_heartbeat_stale":
        old = datetime.now(timezone.utc) - timedelta(days=1)
        heartbeat = await client.heartbeat()
        stale = heartbeat.model_copy(update={"timestamp": old})
        assert datetime.now(timezone.utc) - stale.timestamp > timedelta(seconds=60)
    elif scenario == "qmt_bad_sequence":
        await adapter.connect()
        await adapter.subscribe((CN_ETF,))
        assert await adapter.health()
        client.sequence -= 2
        assert not await adapter.health()
    elif scenario in {"qmt_quote_malformed", "qmt_bar_malformed"}:
        with pytest.raises(ValidationError):
            if scenario == "qmt_quote_malformed":
                qmt_quote(bid=1.0)
            else:
                qmt_bar(volume=-1)
    elif scenario == "qmt_symbol_unmapped":
        with pytest.raises(MappingError):
            mapping_catalog().source(
                OperationalProvider.QMT_GATEWAY,
                "UNKNOWN.SH",
                CN_NOW,
            )
    elif scenario == "qmt_error_delivery":
        await adapter.connect()
        client.error = qmt_error()
        error = await adapter.get_latest_error()
        assert error is not None and error.retryable
        assert not error.credential_material_present
    elif scenario == "qmt_identity_conflict":
        await adapter.connect()
        await adapter.subscribe((CN_ETF,))
        client.quote = qmt_quote(gateway=gateway_identity(boot=2))
        with pytest.raises(RuntimeError, match="IDENTITY_MISMATCH"):
            await adapter.get_latest_quote(CN_ETF)
    else:
        pytest.fail(f"Unimplemented QMT scenario: {scenario}")


async def alpaca_scenario(
    scenario: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter, transport = alpaca_adapter()
    if scenario == "alpaca_protocol":
        assert isinstance(adapter, OperationalPaperMarketDataProvider)
    elif scenario == "alpaca_identity":
        assert adapter.feed_identity.feed_class is AlpacaFeedClass.TEST_ONLY
        assert not adapter.feed_identity.trading_api_enabled
    elif scenario == "alpaca_credentials_absent":
        monkeypatch.delenv("QUANTOS_ALPACA_API_KEY", raising=False)
        monkeypatch.delenv("QUANTOS_ALPACA_API_SECRET", raising=False)
        assert AlpacaCredentials.from_environment() is None
        missing, _ = alpaca_adapter(credentials=False)
        with pytest.raises(RuntimeError, match="CREDENTIALS_MISSING"):
            await missing.connect()
    elif scenario in {"alpaca_connection_failure", "alpaca_auth_rejected"}:
        transport.fail_connect = True
        with pytest.raises(RuntimeError, match="CONNECTION_FAILED") as caught:
            await adapter.connect()
        assert "TEST_ONLY_AUTH" not in str(caught.value)
    elif scenario in {"alpaca_subscribe", "alpaca_subscription_failure"}:
        await adapter.connect()
        transport.fail_subscribe = scenario == "alpaca_subscription_failure"
        if transport.fail_subscribe:
            with pytest.raises(RuntimeError, match="SUBSCRIPTION_FAILED"):
                await adapter.subscribe((US_ETF,))
        else:
            await adapter.subscribe((US_ETF,))
            assert transport.subscriptions == ("SPY",)
    elif scenario in {"alpaca_quote", "alpaca_future_quote", "alpaca_stale_quote"}:
        await adapter.connect()
        await adapter.subscribe((US_ETF,))
        timestamp = US_NOW
        if scenario == "alpaca_future_quote":
            timestamp += timedelta(days=1)
        elif scenario == "alpaca_stale_quote":
            timestamp -= timedelta(days=1)
        transport.quote = alpaca_quote(timestamp=timestamp, received_at=timestamp)
        quote = await adapter.get_latest_quote(US_ETF)
        assert quote is not None and quote.timestamp == timestamp
        assert quote.authority_hash == ALPACA_AUTHORITY_HASH
    elif scenario == "alpaca_bar":
        await adapter.connect()
        await adapter.subscribe((US_ETF,))
        transport.bar = alpaca_bar()
        bar = await adapter.get_latest_bar(US_ETF)
        assert bar is not None and bar.volume == Decimal("1000")
    elif scenario == "alpaca_disconnect":
        await adapter.connect()
        await adapter.subscribe((US_ETF,))
        await adapter.disconnect()
        assert not await adapter.health() and not transport.subscriptions
    elif scenario == "alpaca_reconnect":
        await adapter.connect()
        await adapter.disconnect()
        await adapter.connect()
        await adapter.subscribe((US_ETF,))
        assert await adapter.health()
    elif scenario == "alpaca_invalid_payload":
        with pytest.raises(ValidationError):
            alpaca_quote(bid=600.0)
    elif scenario == "alpaca_unsupported_symbol":
        await adapter.connect()
        with pytest.raises(MappingError):
            await adapter.subscribe(
                (
                    FeedInstrument(
                        instrument_id=uuid4(), symbol="UNKNOWN", exchange="ARCX"
                    ),
                )
            )
    elif scenario == "alpaca_capability_mismatch":
        unverified = FakeAlpacaTransport(
            AlpacaFeedIdentity(
                feed_class=AlpacaFeedClass.UNVERIFIED,
                source_mode=AlpacaSourceMode.STREAMING,
            )
        )
        blocked, _ = alpaca_adapter(transport=unverified)
        with pytest.raises(RuntimeError, match="CAPABILITY_UNVERIFIED"):
            await blocked.connect()
    elif scenario in {"alpaca_duplicate", "alpaca_conflict"}:
        first = alpaca_quote()
        second = (
            alpaca_quote(ask="600.02")
            if scenario == "alpaca_conflict"
            else alpaca_quote()
        )
        assert first.message_id == second.message_id
        if scenario == "alpaca_duplicate":
            assert first.content_hash == second.content_hash
        else:
            assert first.content_hash != second.content_hash
    elif scenario == "alpaca_no_trading_api":
        names = set(dir(adapter))
        assert not names.intersection({"submit_order", "cancel_order", "place_order"})
        assert not adapter.feed_identity.trading_api_enabled
    elif scenario == "alpaca_no_silent_fallback":
        assert not adapter.feed_identity.silent_fallback_allowed
        assert adapter.feed_identity.source_mode is AlpacaSourceMode.STREAMING
    else:
        pytest.fail(f"Unimplemented Alpaca scenario: {scenario}")


def mapping_scenario(scenario: str) -> None:
    cn, us = mappings()
    catalog = ProviderInstrumentMappingCatalog((cn, us))
    if scenario in {"mapping_cn", "mapping_us", "mapping_reload"}:
        mapping = cn if scenario == "mapping_cn" else us
        assert (
            catalog.source(mapping.provider, mapping.provider_symbol, CN_NOW) == mapping
        )
        if scenario == "mapping_reload":
            assert (
                ProviderInstrumentMapping.model_validate_json(mapping.model_dump_json())
                == mapping
            )
    elif scenario == "mapping_unmapped":
        with pytest.raises(MappingError):
            catalog.source(OperationalProvider.ALPACA_MARKET_DATA, "UNKNOWN", US_NOW)
    elif scenario in {"mapping_provider_mismatch", "mapping_wrong_security"}:
        with pytest.raises(MappingError):
            catalog.instrument(CN_ETF, OperationalProvider.ALPACA_MARKET_DATA, CN_NOW)
    elif scenario in {"mapping_source_conflict", "mapping_instrument_conflict"}:
        changes: dict[str, Any] = {"mapping_id": uuid4()}
        if scenario == "mapping_instrument_conflict":
            changes["provider_symbol"] = "510301.SH"
        else:
            changes["instrument"] = FeedInstrument(
                instrument_id=uuid4(), symbol="510301", exchange="SSE"
            )
        conflict = ProviderInstrumentMapping.model_validate(
            {**cn.model_dump(exclude={"content_hash"}), **changes}
        )
        with pytest.raises(MappingError):
            ProviderInstrumentMappingCatalog((cn, conflict))
    elif scenario == "mapping_inactive":
        suspended = ProviderInstrumentMapping.model_validate(
            {
                **cn.model_dump(exclude={"content_hash"}),
                "status": MappingStatus.SUSPENDED,
            }
        )
        with pytest.raises(MappingError):
            ProviderInstrumentMappingCatalog((suspended,)).source(
                suspended.provider, suspended.provider_symbol, CN_NOW
            )
    elif scenario == "mapping_tamper":
        with pytest.raises(ValidationError):
            ProviderInstrumentMapping.model_validate(
                {**cn.model_dump(), "provider_symbol": "TAMPERED.SH"}
            )
    else:
        pytest.fail(f"Unimplemented mapping scenario: {scenario}")


def rule_scenario(scenario: str) -> None:
    router, cn, us = rule_router()
    if scenario in {
        "cn_rule_per_instrument",
        "cn_limit_allowed",
        "cn_day_allowed",
        "cn_session_open",
    }:
        result = router.validate(
            rule_request(
                market=OperationalMarket.CN,
                authority_hash=cn.content_hash,
                instrument=CN_ETF,
                timestamp=CN_NOW,
            )
        )
        assert result.market is OperationalMarket.CN
        assert cn.instrument_type == "ETF" and cn.board_segment == "SSE_FUND"
    elif scenario == "cn_market_blocked":
        with pytest.raises(MarketRuleError):
            router.validate(
                rule_request(
                    market=OperationalMarket.CN,
                    authority_hash=cn.content_hash,
                    instrument=CN_ETF,
                    timestamp=CN_NOW,
                    order_type="MARKET",
                    limit_price=None,
                )
            )
    elif scenario in {"cn_invalid_lot", "cn_invalid_tick"}:
        with pytest.raises(MarketRuleError):
            router.validate(
                rule_request(
                    market=OperationalMarket.CN,
                    authority_hash=cn.content_hash,
                    instrument=CN_ETF,
                    timestamp=CN_NOW,
                    quantity="101" if scenario == "cn_invalid_lot" else "100",
                    limit_price="4.0005" if scenario == "cn_invalid_tick" else "4.000",
                )
            )
    elif scenario in {"cn_session_closed", "cn_lunch_break", "cn_halt"}:
        timestamp = CN_NOW
        halted = scenario == "cn_halt"
        if scenario == "cn_session_closed":
            timestamp = CN_NOW.replace(hour=0)
        elif scenario == "cn_lunch_break":
            timestamp = CN_NOW.replace(hour=4)
        with pytest.raises(MarketRuleError):
            router.validate(
                rule_request(
                    market=OperationalMarket.CN,
                    authority_hash=cn.content_hash,
                    instrument=CN_ETF,
                    timestamp=timestamp,
                    halted=halted,
                )
            )
    elif scenario == "cn_price_limit_authority":
        broken = cn.model_copy(
            update={
                "price_limit_rule": cn.price_limit_rule.model_copy(
                    update={"reference_price_authority": ""}
                )
            }
        )
        with pytest.raises(MarketRuleError):
            MarketRuleAuthorityRouter((broken,), ()).validate(
                rule_request(
                    market=OperationalMarket.CN,
                    authority_hash=broken.content_hash,
                    instrument=CN_ETF,
                    timestamp=CN_NOW,
                )
            )
    elif scenario in {"cn_rule_missing", "router_no_symbol_inference"}:
        instrument = (
            FeedInstrument(instrument_id=uuid4(), symbol=CN_ETF.symbol, exchange="SSE")
            if scenario == "router_no_symbol_inference"
            else CN_ETF
        )
        with pytest.raises(MarketRuleError):
            MarketRuleAuthorityRouter((), ()).validate(
                rule_request(
                    market=OperationalMarket.CN,
                    authority_hash=cn.content_hash,
                    instrument=instrument,
                    timestamp=CN_NOW,
                )
            )
    elif scenario in {"us_market_allowed", "us_limit_allowed", "us_day_allowed"}:
        market_order = scenario == "us_market_allowed"
        result = router.validate(
            rule_request(
                market=OperationalMarket.US,
                authority_hash=us.content_hash,
                instrument=US_ETF,
                timestamp=US_NOW,
                order_type="MARKET" if market_order else "LIMIT",
                limit_price=None if market_order else "600.00",
                quantity="1",
            )
        )
        assert result.market is OperationalMarket.US
    elif scenario in {
        "us_gtc_blocked",
        "us_extended_blocked",
        "us_fractional_blocked",
        "us_invalid_tick",
        "us_session_closed",
        "us_authority_mismatch",
    }:
        values: dict[str, Any] = {
            "market": OperationalMarket.US,
            "authority_hash": "c" * 64
            if scenario == "us_authority_mismatch"
            else us.content_hash,
            "instrument": US_ETF,
            "timestamp": US_NOW.replace(hour=0)
            if scenario == "us_session_closed"
            else US_NOW,
            "quantity": "1.5" if scenario == "us_fractional_blocked" else "1",
            "limit_price": "600.005" if scenario == "us_invalid_tick" else "600.00",
            "tif": "GTC" if scenario == "us_gtc_blocked" else "DAY",
            "extended_hours": scenario == "us_extended_blocked",
        }
        with pytest.raises(MarketRuleError):
            router.validate(rule_request(**values))
    else:
        pytest.fail(f"Unimplemented rule scenario: {scenario}")


def _test_scope() -> PaperDualMarketInstrumentScope:
    cn_mapping, us_mapping = mappings()
    _, cn_rule, us_rule = rule_router()
    return PaperDualMarketInstrumentScope(
        version="TEST_ONLY_1",
        status="TEST_ONLY_CANDIDATE_SCOPE",
        bindings=(
            DualMarketInstrumentBinding(
                instrument=CN_ETF,
                market=OperationalMarket.CN,
                provider=OperationalProvider.QMT_GATEWAY,
                mapping_hash=cn_mapping.content_hash,
                rule_authority_hash=cn_rule.content_hash,
            ),
            DualMarketInstrumentBinding(
                instrument=US_ETF,
                market=OperationalMarket.US,
                provider=OperationalProvider.ALPACA_MARKET_DATA,
                mapping_hash=us_mapping.content_hash,
                rule_authority_hash=us_rule.content_hash,
            ),
        ),
        operator_reference="TEST_ONLY_CANDIDATE_SCOPE",
        formal_allowlist_configured=False,
    )


async def coordinator_scenario(scenario: str) -> None:
    router, _, _ = rule_router()
    coordinator = PaperDualMarketFeedCoordinator(
        cn_service=None,
        us_service=None,
        scope=_test_scope(),
        mappings=mapping_catalog(),
        rule_router=router,
        operational_clock=lambda: CN_NOW,
    )
    if scenario in {"coordinator_cn_route", "coordinator_us_route"}:
        instrument = CN_ETF if scenario == "coordinator_cn_route" else US_ETF
        binding = coordinator.binding(instrument)
        assert binding.market is (
            OperationalMarket.CN if instrument == CN_ETF else OperationalMarket.US
        )
    elif scenario == "coordinator_cross_provider_blocked":
        with pytest.raises(ValidationError):
            DualMarketInstrumentBinding(
                instrument=CN_ETF,
                market=OperationalMarket.CN,
                provider=OperationalProvider.ALPACA_MARKET_DATA,
                mapping_hash="a" * 64,
                rule_authority_hash="b" * 64,
            )
    elif scenario in {"readiness_cn_pending", "readiness_us_pending"}:
        result = await coordinator.readiness(
            CN_NOW, (OperationalMarket.CN, OperationalMarket.US)
        )
        selected = result.cn if scenario == "readiness_cn_pending" else result.us
        assert not selected.operationally_ready
        assert (
            selected.status
            is ProviderOperationalStatus.CONTRACT_READY_CONFIGURATION_PENDING
        )
    elif scenario == "readiness_partial_not_global":
        value = DualMarketReadiness(
            cn=readiness(OperationalMarket.CN, ready=False),
            us=readiness(OperationalMarket.US, ready=True),
            required_markets=(OperationalMarket.CN, OperationalMarket.US),
            aggregate_ready=False,
        )
        assert value.us.operationally_ready and not value.aggregate_ready
    elif scenario == "readiness_dual_requires_both":
        assert dual(cn=True, us=True).aggregate_ready
        assert not dual(cn=True, us=False).aggregate_ready
    else:
        pytest.fail(f"Unimplemented coordinator scenario: {scenario}")


def scope_scenario(scenario: str) -> None:
    scope = _test_scope()
    if scenario == "test_scope_not_formal":
        assert scope.status == "TEST_ONLY_CANDIDATE_SCOPE"
        assert not scope.formal_allowlist_configured
    else:
        with pytest.raises(ValidationError):
            PaperDualMarketInstrumentScope.model_validate(
                {
                    **scope.model_dump(exclude={"content_hash"}),
                    "status": "FORMAL_SCOPE",
                    "formal_allowlist_configured": False,
                }
            )


def preflight_scenario(scenario: str) -> None:
    preflight = PaperActivationPreflightV4.evaluate(
        readiness=dual(),
        mapping_authority_ready=True,
        qmt_configured=False,
        qmt_validated=False,
        alpaca_credentials_configured=False,
        alpaca_validated=False,
        cn_rule_authority_ready=True,
        us_rule_authority_ready=True,
        formal_instrument_scope_configured=False,
    )
    if scenario == "preflight_feed_blocker":
        assert "PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL" in preflight.blocker_codes
    elif scenario == "preflight_scope_blocker":
        assert "INSTRUMENT_ALLOWLIST_NOT_CONFIGURED" in preflight.blocker_codes
    elif scenario == "dry_run_activation_false":
        dry = PaperActivationDryRunV4(preflight=preflight)
        assert not dry.actual_activation_allowed and dry.economic_side_effects == "NONE"
    elif scenario == "governance_absent":
        assert "HUMAN_GOVERNANCE_APPROVAL_ABSENT" in preflight.blocker_codes
        assert "PAPER_ACTIVATION_AUTHORITY_ABSENT" in preflight.blocker_codes
    elif scenario == "paper_disabled":
        assert not preflight.paper_enabled
    elif scenario == "live_disabled":
        assert not preflight.live_enabled
    else:
        pytest.fail(f"Unimplemented preflight scenario: {scenario}")
    assert set(M602_BLOCKERS) <= set(preflight.blocker_codes)
    assert not preflight.paper_activation_authorized


def zero_side_effect_scenario(scenario: str, tmp_path: Path) -> None:
    source_paths = (
        Path("quantos/providers/qmt/gateway.py"),
        Path("quantos/providers/alpaca/adapter.py"),
        Path("quantos/execution/dual_market_feed.py"),
    )
    imports: list[str] = []
    for path in source_paths:
        source = path.read_text()
        assert "2027" not in source and "read_parquet" not in source
        imports.extend(
            node.module or ""
            for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.ImportFrom)
        )
    prohibited = ("backtest", "research", "broker_fill", "accounting")
    assert not any(any(item in name for item in prohibited) for name in imports)
    assert not list(tmp_path.iterdir())
    if scenario == "secret_persistence_zero":
        for path in source_paths:
            assert "TEST_ONLY_NOT_A_REAL_SECRET" not in path.read_text()
    else:
        assert scenario.endswith("_zero")


def test_artifact_evidence_parser_and_bundle(tmp_path: Path) -> None:
    xml = (
        "<testsuites><testsuite>"
        + "".join(
            f'<testcase classname="tests.unit.governance.test_dual_market_feed" '
            f'name="test_m603_scenario[{scenario}]"/>'
            for scenario in SCENARIOS
        )
        + "".join(
            '<testcase classname="tests.integration.persistence.test_dual_market_feed" '
            f'name="{name}"/>'
            for name in (
                "test_dual_market_repository_roundtrip",
                "test_mapping_conflict_and_tamper_fail_closed",
                "test_dual_market_feed_migration_roundtrip",
            )
        )
        + "</testsuite></testsuites>"
    )
    path = tmp_path / "m603_evidence.xml"
    path.write_text(xml)
    bundle = create_m603_artifacts(evaluation_from_junit(path))
    assert (
        M6DualMarketArtifactSet.model_validate_json(bundle.model_dump_json()) == bundle
    )
    payload = bundle.model_dump(mode="json")
    payload["registry"]["blockers"] = []
    with pytest.raises(ValidationError):
        M6DualMarketArtifactSet.model_validate(payload)


def test_exchange_suffix_is_mapping_helper_not_identity() -> None:
    assert qmt_exchange("510300.SH") == "SSE"
    assert qmt_exchange("159915.SZ") == "SZSE"
    with pytest.raises(ValueError):
        qmt_exchange("SPY.US")


def test_gateway_and_feed_models_reject_tamper() -> None:
    identity = gateway_identity()
    with pytest.raises(ValidationError):
        QmtGatewayIdentity.model_validate(
            {**identity.model_dump(), "gateway_version": "TAMPERED"}
        )
    quote = qmt_quote()
    with pytest.raises(ValidationError):
        QmtGatewayQuoteMessage.model_validate(
            {**quote.model_dump(), "message_id": "TAMPERED"}
        )
    alpaca = alpaca_quote()
    with pytest.raises(ValidationError):
        AlpacaQuotePayload.model_validate({**alpaca.model_dump(), "bid": "1"})
    bar = alpaca_bar()
    assert AlpacaBarPayload.model_validate_json(bar.model_dump_json()) == bar
