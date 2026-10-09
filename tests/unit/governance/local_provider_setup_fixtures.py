"""Deterministic M6-06 pending setup fixtures."""

from quantos.governance.local_provider_setup import M606Bundle
from quantos.governance.local_provider_setup_candidate import (
    build_m606_pending_bundle,
)
from quantos.providers.configuration import discover_dual_market_environment
from tests.unit.governance.runtime_provider_validation_fixtures import runtime_bundle


def local_setup_bundle() -> M606Bundle:
    return build_m606_pending_bundle(
        discovery=discover_dual_market_environment({}),
        m605=runtime_bundle(),
    )
