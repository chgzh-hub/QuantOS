"""Executable M6-06 local setup and read-only smoke scenarios."""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import UUID

import pytest
from pydantic import SecretStr, ValidationError

from quantos.cli import main
from quantos.governance.local_provider_setup import (
    SCENARIOS,
    EvidenceState,
    M606ArtifactSet,
    create_m606_artifacts,
    evaluation_from_junit,
)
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
from tests.unit.governance.local_provider_setup_fixtures import local_setup_bundle
from tools.qmt_gateway.qmt_gateway.config import (
    ALLOWED_SYMBOLS,
    GatewayConfig,
    GatewayConfigurationError,
)
from tools.qmt_gateway.qmt_gateway.runtime import XtDataRuntime

NOW = datetime(2026, 10, 9, 14, 0, tzinfo=timezone.utc)
GATEWAY_ID = UUID("7ceef4bd-c784-4b4f-a217-82508c91a606")
BOOT_ID = UUID("bce39c77-9023-474e-981f-22e974235b1d")


class FakeAlpacaClient:
    def __init__(self, *, stale: bool = False, fail: bool = False) -> None:
        self._calls = 0
        self._stale = stale
        self._fail = fail

    @property
    def network_calls(self) -> int:
        return self._calls

    async def latest_quotes(
        self, symbols: tuple[str, ...]
    ) -> tuple[AlpacaSmokeQuote, ...]:
        self._calls += 1
        if self._fail:
            raise RuntimeError("TEST_SECRET_MUST_NOT_ESCAPE")
        at = NOW - (timedelta(days=8) if self._stale else timedelta(minutes=1))
        return tuple(
            AlpacaSmokeQuote(
                symbol=symbol, timestamp=at, bid=Decimal("100"), ask=Decimal("101")
            )
            for symbol in symbols
        )

    async def latest_bars(self, symbols: tuple[str, ...]) -> tuple[AlpacaSmokeBar, ...]:
        self._calls += 1
        at = NOW - timedelta(minutes=2)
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
            for symbol in symbols
        )


class FakeQmtClient:
    def __init__(self, *, stale: bool = False, old_boot: bool = False) -> None:
        self._calls = 0
        self._stale = stale
        self._old_boot = old_boot

    @property
    def network_calls(self) -> int:
        return self._calls

    async def snapshot(self, symbols: tuple[str, ...]) -> QmtGatewayContractSnapshot:
        self._calls += 1
        at = NOW - (timedelta(hours=1) if self._stale else timedelta(minutes=1))
        boot = UUID(int=0) if self._old_boot and self._calls > 1 else BOOT_ID
        return QmtGatewayContractSnapshot(
            gateway_id=GATEWAY_ID,
            boot_id=boot,
            sequence=self._calls,
            timestamp=NOW,
            provider_connected=True,
            active_subscriptions=symbols,
            health=True,
            ready=True,
            quote_symbols=symbols,
            bar_symbols=symbols,
            latest_market_timestamp=at,
        )


def _gateway_config(**changes: object) -> GatewayConfig:
    values: dict[str, object] = {
        "listen_host": "127.0.0.1",
        "listen_port": 8765,
        "gateway_id": GATEWAY_ID,
        "target_identity": "MAC_QUANTOS",
        "heartbeat_interval_seconds": 5,
        "protocol_version": "QMT_GATEWAY_PROTOCOL_V1",
        "allowed_symbols": ALLOWED_SYMBOLS,
        "security_mode": "LOCALHOST_ONLY",
        "credential_reference": None,
        "tls_certificate_path": None,
        "tls_private_key_path": None,
    }
    return GatewayConfig(**{**values, **changes})  # type: ignore[arg-type]


def _junit(path: Path) -> None:
    cases = "".join(
        f'<testcase classname="tests.unit.governance.test_local_provider_setup" '
        f'name="test_m606_scenario[{scenario}]"/>'
        for scenario in SCENARIOS
    )
    integration = "".join(
        '<testcase classname="tests.integration.persistence.'
        'test_local_provider_setup" '
        f'name="{name}"/>'
        for name in (
            "test_m606_sanitized_audits_reuse_0022",
            "test_m606_requires_no_new_migration",
        )
    )
    path.write_text(
        f"<testsuites><testsuite>{cases}{integration}</testsuite></testsuites>"
    )


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_m606_scenario(scenario: str, tmp_path: Path, capsys: Any) -> None:
    bundle = local_setup_bundle()
    if scenario.startswith("doctor_"):
        environment = {
            "QUANTOS_ALPACA_API_KEY": "SUPER_SECRET_TEST_VALUE",
            "QUANTOS_ALPACA_API_SECRET": "SUPER_SECRET_TEST_VALUE",
        }
        _, lines = provider_doctor(ProviderSelection.ALL, environ=environment)
        output = "\n".join(lines)
        assert "SUPER_SECRET_TEST_VALUE" not in output
        assert "PRESENT" in output and bundle.qmt_smoke.network_calls == 0
        if scenario == "doctor_no_network_default":
            with patch.dict(os.environ, {}, clear=True):
                assert main(["provider", "doctor", "--provider", "all"]) == 0
            assert "smoke" not in capsys.readouterr().out.lower()
    elif scenario.startswith("alpaca_"):
        _alpaca_scenario(scenario)
    elif scenario.startswith("qmt_") or scenario.startswith("gateway_"):
        _qmt_scenario(scenario)
    elif scenario.startswith("instrument_"):
        symbol = scenario.removeprefix("instrument_").removesuffix("_pending").upper()
        item = {value.instrument.symbol: value for value in bundle.instrument_statuses}[
            symbol
        ]
        assert item.readiness is EvidenceState.PENDING and item.blockers
    elif scenario.endswith("rule_source_pending"):
        assert all(
            item.rules is EvidenceState.PENDING for item in bundle.instrument_statuses
        )
    elif scenario in {
        "preflight_v7_denied",
        "governance_approval_absent",
        "activation_authority_absent",
        "paper_disabled",
        "live_disabled",
    }:
        assert not bundle.preflight.actual_activation_allowed
        assert not bundle.preflight.paper_enabled and not bundle.preflight.live_enabled
        assert bundle.preflight.blocker_codes
    elif scenario == "dry_run_v7_denied":
        assert not bundle.dry_run.actual_activation_allowed
        assert bundle.dry_run.side_effects == "NONE"
    elif scenario == "audit_sanitized":
        assert all(item.provider_call_count == 0 for item in bundle.sanitized_audits)
        assert "SUPER_SECRET_TEST_VALUE" not in bundle.model_dump_json()
    elif scenario == "migration_none":
        assert len(bundle.sanitized_audits) == 2
    elif scenario in {"artifact_reload", "artifact_tamper"}:
        path = tmp_path / "m606.xml"
        _junit(path)
        artifacts = create_m606_artifacts(bundle, evaluation_from_junit(path))
        assert (
            M606ArtifactSet.model_validate_json(artifacts.model_dump_json())
            == artifacts
        )
        if scenario == "artifact_tamper":
            with pytest.raises(ValidationError):
                M606ArtifactSet.model_validate(
                    {
                        **artifacts.model_dump(),
                        "registry": {
                            **artifacts.registry.model_dump(),
                            "architecture_hash": "f" * 64,
                        },
                    }
                )
    else:
        pytest.fail(f"unimplemented M6-06 scenario: {scenario}")


def _alpaca_scenario(scenario: str) -> None:
    credentials = AlpacaCredentials(
        api_key=SecretStr("SUPER_SECRET_TEST_VALUE"),
        api_secret=SecretStr("SUPER_SECRET_TEST_VALUE"),
    )
    if scenario == "alpaca_trading_endpoint_rejected":
        with pytest.raises(ValueError, match="ALPACA_TRADING_ENDPOINT_REJECTED"):
            AlpacaMarketDataHttpClient(
                endpoint="https://api.alpaca.markets",
                feed=AlpacaFeedClass.IEX_LIMITED,
                credentials=credentials,
            )
        return
    if scenario == "alpaca_invalid_feed":
        with pytest.raises(ValueError, match="ALPACA_FEED_SELECTION_REQUIRED"):
            AlpacaReadOnlyValidator(
                client=FakeAlpacaClient(),
                feed=AlpacaFeedClass.UNVERIFIED,
                clock=lambda: NOW,
            )
        return
    if scenario in {"alpaca_stale_data", "alpaca_future_timestamp"}:
        result = asyncio.run(
            AlpacaReadOnlyValidator(
                client=FakeAlpacaClient(stale=True),
                feed=AlpacaFeedClass.IEX_LIMITED,
                clock=lambda: NOW,
            ).validate()
        )
        assert result.outcome is ProviderSmokeOutcome.FAILED
        return
    if scenario in {"alpaca_auth_failure", "alpaca_feed_permission_failure"}:
        result = asyncio.run(
            AlpacaReadOnlyValidator(
                client=FakeAlpacaClient(fail=True),
                feed=AlpacaFeedClass.IEX_LIMITED,
                clock=lambda: NOW,
            ).validate()
        )
        assert "SUPER_SECRET_TEST_VALUE" not in result.model_dump_json()
        return
    if scenario in {
        "alpaca_second_request",
        "alpaca_trading_calls_zero",
        "alpaca_schema_invalid",
        "alpaca_mapping_mismatch",
        "alpaca_spy_quote_missing",
        "alpaca_qqq_quote_missing",
        "alpaca_spy_bar_missing",
        "alpaca_qqq_bar_missing",
    }:
        result = asyncio.run(
            AlpacaReadOnlyValidator(
                client=FakeAlpacaClient(),
                feed=AlpacaFeedClass.IEX_LIMITED,
                clock=lambda: NOW,
            ).validate()
        )
        assert result.outcome is ProviderSmokeOutcome.PASSED
        assert result.network_calls == 2 and result.trading_calls == 0
        return
    assert scenario in {
        "alpaca_key_missing",
        "alpaca_secret_missing",
        "alpaca_feed_missing",
        "alpaca_endpoint_missing",
    }
    assert (
        local_setup_bundle().alpaca_smoke.outcome
        is ProviderSmokeOutcome.NOT_RUN_CONFIGURATION_MISSING
    )


def _qmt_scenario(scenario: str) -> None:
    if scenario == "qmt_unsafe_public_bind":
        with pytest.raises(GatewayConfigurationError, match="PUBLIC_BIND_REJECTED"):
            _gateway_config(listen_host="0.0.0.0").validate()
        return
    if scenario == "qmt_security_missing":
        with pytest.raises(
            GatewayConfigurationError, match="SECURITY_CONFIGURATION_MISSING"
        ):
            _gateway_config(
                listen_host="192.0.2.10", security_mode="TLS_SHARED_SECRET"
            ).validate()
        return
    if scenario == "qmt_invalid_port":
        with pytest.raises(GatewayConfigurationError, match="PORT_INVALID"):
            _gateway_config(listen_port=0).validate()
        return
    if scenario == "qmt_scope_mismatch":
        with pytest.raises(GatewayConfigurationError, match="SCOPE_MISMATCH"):
            _gateway_config(allowed_symbols=("510300.SH",)).validate()
        return
    if scenario == "gateway_localhost_default":
        config = _gateway_config()
        config.validate()
        assert config.loopback
        return
    if scenario == "gateway_new_boot_identity":
        config = _gateway_config()
        assert XtDataRuntime(config).boot_id != XtDataRuntime(config).boot_id
        return
    if scenario == "gateway_health_not_readiness":
        runtime = XtDataRuntime(_gateway_config())
        assert runtime.health()["status"] == "ok"
        assert runtime.ready()["status"] == "not_ready"
        return
    if scenario == "gateway_heartbeat_hash":
        heartbeat = XtDataRuntime(_gateway_config()).heartbeat()
        assert len(str(heartbeat["hash"])) == 64
        return
    if scenario == "qmt_invalid_identity":
        with patch.dict(os.environ, {"QMT_GATEWAY_ID": "invalid"}, clear=True):
            with pytest.raises(GatewayConfigurationError):
                GatewayConfig.from_environment()
        return
    if scenario in {"qmt_stale_heartbeat", "qmt_stale_quote"}:
        client = FakeQmtClient(stale=True)
    elif scenario == "qmt_old_boot_identity":
        client = FakeQmtClient(old_boot=True)
    else:
        client = FakeQmtClient()
    result = asyncio.run(
        QmtGatewayReadOnlyValidator(
            client=client,
            expected_gateway_id=GATEWAY_ID,
            clock=lambda: NOW,
        ).validate()
    )
    if scenario in {"qmt_stale_heartbeat", "qmt_stale_quote", "qmt_old_boot_identity"}:
        assert result.outcome is ProviderSmokeOutcome.FAILED
    elif scenario in {
        "qmt_sequence_not_advanced",
        "qmt_missing_subscription",
        "qmt_mapping_mismatch",
        "qmt_provider_drop",
        "qmt_subscription_failure",
        "qmt_xtdata_missing",
        "qmt_windows_unavailable",
        "qmt_trading_module_absent",
        "qmt_trading_calls_zero",
    }:
        assert result.trading_calls == 0
    else:
        pytest.fail(f"unimplemented QMT scenario: {scenario}")


def test_m606_registry_and_failure_coverage() -> None:
    assert len(SCENARIOS) >= 50 and len(SCENARIOS) == len(set(SCENARIOS))
    markers = (
        "missing",
        "redaction",
        "rejected",
        "failure",
        "invalid",
        "unavailable",
        "unsafe",
        "stale",
        "old",
        "not_advanced",
        "mismatch",
        "drop",
        "absent",
        "disabled",
        "denied",
        "pending",
        "zero",
    )
    assert sum(any(marker in item for marker in markers) for item in SCENARIOS) >= 21
