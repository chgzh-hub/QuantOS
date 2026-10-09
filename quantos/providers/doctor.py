"""Secret-safe provider configuration doctor; configuration inspection is offline."""

from __future__ import annotations

import os
from collections.abc import Mapping
from enum import StrEnum

from quantos.providers.configuration import (
    ConfigurationFieldState,
    DualMarketEnvironmentDiscovery,
    discover_dual_market_environment,
)


class ProviderSelection(StrEnum):
    ALPACA = "alpaca"
    QMT = "qmt"
    ALL = "all"


_QMT_FIELDS = (
    ("QMT_GATEWAY_HOST", "qmt_gateway_host"),
    ("QMT_GATEWAY_PORT", "qmt_gateway_port"),
    ("QMT_GATEWAY_IDENTITY", "qmt_gateway_identity"),
    ("QMT_TRANSPORT_SECURITY", "qmt_transport_security"),
    ("QMT_SECURITY_REFERENCE", "qmt_credential_reference"),
    ("QMT_EXPECTED_PROVIDER_FAMILY", "qmt_expected_provider_family"),
)
_ALPACA_FIELDS = (
    ("ALPACA_API_KEY", "alpaca_api_key"),
    ("ALPACA_API_SECRET", "alpaca_api_secret"),
    ("ALPACA_FEED", "alpaca_feed_selection"),
    ("ALPACA_MARKET_DATA_ENDPOINT", "alpaca_market_data_endpoint"),
)


def provider_doctor(
    selection: ProviderSelection = ProviderSelection.ALL,
    *,
    environ: Mapping[str, str] | None = None,
) -> tuple[DualMarketEnvironmentDiscovery, tuple[str, ...]]:
    """Return sanitized states and printable lines; never return input values."""

    discovery = discover_dual_market_environment(
        os.environ if environ is None else environ
    )
    selected: tuple[tuple[str, str], ...] = ()
    if selection in {ProviderSelection.QMT, ProviderSelection.ALL}:
        selected += _QMT_FIELDS
    if selection in {ProviderSelection.ALPACA, ProviderSelection.ALL}:
        selected += _ALPACA_FIELDS
    lines = tuple(
        f"{label}: {getattr(discovery, attribute).value}"
        for label, attribute in selected
    )
    return discovery, lines


def doctor_exit_code(discovery: DualMarketEnvironmentDiscovery) -> int:
    states = discovery.model_dump(exclude={"secret_values_retained", "network_calls"})
    return 2 if ConfigurationFieldState.INVALID_FORMAT in states.values() else 0
