"""Sanitized runtime configuration discovery; never retains credential values."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Literal
from uuid import UUID

from quantos.execution.paper_feed_models import FeedSealedModel


class ConfigurationFieldState(StrEnum):
    PRESENT = "PRESENT"
    ABSENT = "ABSENT"
    INVALID_FORMAT = "INVALID_FORMAT"


class DualMarketEnvironmentDiscovery(FeedSealedModel):
    alpaca_api_key: ConfigurationFieldState
    alpaca_api_secret: ConfigurationFieldState
    alpaca_feed_selection: ConfigurationFieldState
    alpaca_market_data_endpoint: ConfigurationFieldState
    qmt_gateway_host: ConfigurationFieldState
    qmt_gateway_port: ConfigurationFieldState
    qmt_gateway_identity: ConfigurationFieldState
    qmt_transport_security: ConfigurationFieldState
    qmt_credential_reference: ConfigurationFieldState
    qmt_expected_provider_family: ConfigurationFieldState
    secret_values_retained: Literal[False] = False
    network_calls: Literal[0] = 0

    @property
    def alpaca_configured(self) -> bool:
        return all(
            value is ConfigurationFieldState.PRESENT
            for value in (
                self.alpaca_api_key,
                self.alpaca_api_secret,
                self.alpaca_feed_selection,
                self.alpaca_market_data_endpoint,
            )
        )

    @property
    def qmt_configured(self) -> bool:
        return all(
            value is ConfigurationFieldState.PRESENT
            for value in (
                self.qmt_gateway_host,
                self.qmt_gateway_port,
                self.qmt_gateway_identity,
                self.qmt_transport_security,
                self.qmt_credential_reference,
                self.qmt_expected_provider_family,
            )
        )


def discover_dual_market_environment(
    environ: Mapping[str, str],
) -> DualMarketEnvironmentDiscovery:
    """Return presence/format states only; values never leave this function."""

    def state(name: str, validator: object | None = None) -> ConfigurationFieldState:
        value = environ.get(name)
        if not value:
            return ConfigurationFieldState.ABSENT
        if validator is None:
            return ConfigurationFieldState.PRESENT
        try:
            if validator == "port":
                port = int(value)
                if not 1 <= port <= 65535:
                    raise ValueError
            elif validator == "uuid":
                UUID(value)
            elif validator == "feed" and value not in {
                "IEX_LIMITED",
                "SIP_CONSOLIDATED",
            }:
                raise ValueError
            elif validator == "security" and value not in {
                "MUTUAL_TLS",
                "TLS_SHARED_SECRET",
            }:
                raise ValueError
            elif validator == "reference" and not value.startswith(
                ("ENV:", "KEYCHAIN:", "FILE_REF:")
            ):
                raise ValueError
            elif validator == "provider_family" and value not in {
                "QMT",
                "MINIQMT",
                "XTDATA",
            }:
                raise ValueError
            elif validator == "https_endpoint" and not value.startswith("https://"):
                raise ValueError
        except (TypeError, ValueError):
            return ConfigurationFieldState.INVALID_FORMAT
        return ConfigurationFieldState.PRESENT

    return DualMarketEnvironmentDiscovery(
        alpaca_api_key=state("QUANTOS_ALPACA_API_KEY"),
        alpaca_api_secret=state("QUANTOS_ALPACA_API_SECRET"),
        alpaca_feed_selection=state("QUANTOS_ALPACA_FEED", "feed"),
        alpaca_market_data_endpoint=state(
            "QUANTOS_ALPACA_MARKET_DATA_ENDPOINT", "https_endpoint"
        ),
        qmt_gateway_host=state("QUANTOS_QMT_GATEWAY_HOST"),
        qmt_gateway_port=state("QUANTOS_QMT_GATEWAY_PORT", "port"),
        qmt_gateway_identity=state("QUANTOS_QMT_GATEWAY_ID", "uuid"),
        qmt_transport_security=state("QUANTOS_QMT_GATEWAY_SECURITY_MODE", "security"),
        qmt_credential_reference=state(
            "QUANTOS_QMT_GATEWAY_CREDENTIAL_REFERENCE", "reference"
        ),
        qmt_expected_provider_family=state(
            "QUANTOS_QMT_EXPECTED_PROVIDER_FAMILY", "provider_family"
        ),
    )
