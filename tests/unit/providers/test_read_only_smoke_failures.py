"""Focused failure injections for M6-06 read-only provider validation."""

from __future__ import annotations

import asyncio
import inspect
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import SecretStr, ValidationError

from quantos.providers.alpaca.adapter import AlpacaCredentials, AlpacaFeedClass
from quantos.providers.alpaca.read_only_validator import (
    AlpacaMarketDataHttpClient,
    AlpacaReadOnlyValidator,
    AlpacaSmokeBar,
    AlpacaSmokeQuote,
)
from quantos.providers.doctor import ProviderSelection, provider_doctor
from quantos.providers.qmt.read_only_validator import (
    QmtGatewayContractSnapshot,
    QmtGatewayReadOnlyValidator,
)
from quantos.providers.smoke import ProviderSmokeOutcome
from tools.qmt_gateway.qmt_gateway.config import (
    ALLOWED_SYMBOLS,
    GatewayConfig,
    GatewayConfigurationError,
)
from tools.qmt_gateway.qmt_gateway.runtime import XtDataRuntime

NOW = datetime(2026, 10, 9, 14, 0, tzinfo=timezone.utc)
GATEWAY_ID = UUID("7ceef4bd-c784-4b4f-a217-82508c91a606")
BOOT_ID = UUID("bce39c77-9023-474e-981f-22e974235b1d")


class AlpacaFailureClient:
    def __init__(self, mode: str) -> None:
        self.mode = mode
        self._calls = 0

    @property
    def network_calls(self) -> int:
        return self._calls

    async def latest_quotes(
        self, symbols: tuple[str, ...]
    ) -> tuple[AlpacaSmokeQuote, ...]:
        self._calls += 1
        if self.mode in {"auth", "permission"}:
            raise RuntimeError("SUPER_SECRET_TEST_VALUE")
        at = NOW + timedelta(minutes=1) if self.mode == "future" else NOW
        selected = symbols[:1] if self.mode == "missing_quote" else symbols
        if self.mode == "mapping":
            selected = ("WRONG", "QQQ")
        return tuple(
            AlpacaSmokeQuote(
                symbol=symbol,
                timestamp=at,
                bid=Decimal("100"),
                ask=Decimal("101"),
            )
            for symbol in selected
        )

    async def latest_bars(self, symbols: tuple[str, ...]) -> tuple[AlpacaSmokeBar, ...]:
        self._calls += 1
        at = NOW - timedelta(days=8) if self.mode == "stale" else NOW
        selected = symbols[:1] if self.mode == "missing_bar" else symbols
        return tuple(
            AlpacaSmokeBar(
                symbol=symbol,
                timestamp=at,
                open=Decimal("100"),
                high=Decimal("102"),
                low=Decimal("99"),
                close=Decimal("101"),
                volume=Decimal("1000"),
            )
            for symbol in selected
        )


class QmtFailureClient:
    def __init__(self, mode: str) -> None:
        self.mode = mode
        self._calls = 0

    @property
    def network_calls(self) -> int:
        return self._calls

    async def snapshot(self, symbols: tuple[str, ...]) -> QmtGatewayContractSnapshot:
        self._calls += 1
        if self.mode == "subscription_failure":
            raise RuntimeError("QMT_SUBSCRIPTION_FAILED")
        active = symbols[:1] if self.mode == "missing_subscription" else symbols
        quote_symbols = ("WRONG", symbols[1]) if self.mode == "mapping" else symbols
        at = NOW - timedelta(hours=1) if self.mode == "stale" else NOW
        boot_id = (
            UUID(int=0) if self.mode == "old_boot" and self._calls == 2 else BOOT_ID
        )
        sequence = 1 if self.mode == "sequence" else self._calls
        return QmtGatewayContractSnapshot(
            gateway_id=GATEWAY_ID,
            boot_id=boot_id,
            sequence=sequence,
            timestamp=NOW,
            provider_connected=self.mode != "provider_drop",
            active_subscriptions=active,
            health=True,
            ready=True,
            quote_symbols=quote_symbols,
            bar_symbols=symbols,
            latest_market_timestamp=at,
        )


@pytest.mark.parametrize(
    "mode",
    (
        "auth",
        "permission",
        "missing_quote",
        "missing_bar",
        "stale",
        "future",
        "mapping",
    ),
)
def test_alpaca_failure_is_sanitized(mode: str) -> None:
    result = asyncio.run(
        AlpacaReadOnlyValidator(
            client=AlpacaFailureClient(mode),
            feed=AlpacaFeedClass.IEX_LIMITED,
            clock=lambda: NOW,
        ).validate()
    )
    assert result.outcome is ProviderSmokeOutcome.FAILED
    assert result.trading_calls == 0
    assert "SUPER_SECRET_TEST_VALUE" not in result.model_dump_json()


@pytest.mark.parametrize(
    "mode",
    (
        "old_boot",
        "sequence",
        "missing_subscription",
        "stale",
        "mapping",
        "provider_drop",
        "subscription_failure",
    ),
)
def test_qmt_contract_failure_is_sanitized(mode: str) -> None:
    result = asyncio.run(
        QmtGatewayReadOnlyValidator(
            client=QmtFailureClient(mode),
            expected_gateway_id=GATEWAY_ID,
            clock=lambda: NOW,
        ).validate()
    )
    assert result.outcome is ProviderSmokeOutcome.FAILED
    assert result.trading_calls == 0


def test_doctor_never_reveals_secret_shape() -> None:
    secret = "SUPER_SECRET_TEST_VALUE"
    _, lines = provider_doctor(
        ProviderSelection.ALPACA,
        environ={
            "QUANTOS_ALPACA_API_KEY": secret,
            "QUANTOS_ALPACA_API_SECRET": secret,
        },
    )
    output = "\n".join(lines)
    assert secret not in output
    assert secret[:4] not in output and secret[-4:] not in output
    assert str(len(secret)) not in output


def test_alpaca_trading_endpoint_and_invalid_feed_are_rejected() -> None:
    credentials = AlpacaCredentials(
        api_key=SecretStr("TEST"), api_secret=SecretStr("TEST")
    )
    with pytest.raises(ValueError, match="ALPACA_TRADING_ENDPOINT_REJECTED"):
        AlpacaMarketDataHttpClient(
            endpoint="https://api.alpaca.markets",
            feed=AlpacaFeedClass.IEX_LIMITED,
            credentials=credentials,
        )
    with pytest.raises(ValueError, match="ALPACA_FEED_SELECTION_REQUIRED"):
        AlpacaMarketDataHttpClient(
            endpoint="https://data.alpaca.markets",
            feed=AlpacaFeedClass.UNVERIFIED,
            credentials=credentials,
        )


def test_alpaca_schema_rejects_float_and_negative() -> None:
    with pytest.raises(ValidationError):
        AlpacaSmokeQuote(
            symbol="SPY",
            timestamp=NOW,
            bid=100.0,  # type: ignore[arg-type]
            ask=Decimal("101"),
        )
    with pytest.raises(ValidationError):
        AlpacaSmokeBar(
            symbol="SPY",
            timestamp=NOW,
            open=Decimal("100"),
            high=Decimal("102"),
            low=Decimal("99"),
            close=Decimal("101"),
            volume=Decimal("-1"),
        )


def test_gateway_public_unauthenticated_bind_fails_closed() -> None:
    config = GatewayConfig(
        listen_host="0.0.0.0",
        listen_port=8765,
        gateway_id=GATEWAY_ID,
        target_identity="MAC_QUANTOS",
        heartbeat_interval_seconds=5,
        protocol_version="QMT_GATEWAY_PROTOCOL_V1",
        allowed_symbols=ALLOWED_SYMBOLS,
        security_mode="LOCALHOST_ONLY",
        credential_reference=None,
        tls_certificate_path=None,
        tls_private_key_path=None,
    )
    with pytest.raises(GatewayConfigurationError, match="PUBLIC_BIND_REJECTED"):
        config.validate()


def test_windows_runtime_has_no_trading_module_or_method() -> None:
    source = inspect.getsource(XtDataRuntime)
    forbidden = "xt" + "trader"
    assert forbidden not in source.lower()
    assert not any(
        hasattr(XtDataRuntime, name)
        for name in ("submit_order", "cancel_order", "query_account")
    )
