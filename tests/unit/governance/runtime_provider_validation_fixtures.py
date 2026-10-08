"""Deterministic M6-05 pending runtime fixtures."""

from quantos.governance.runtime_provider_candidate import build_m605_pending_bundle
from quantos.governance.runtime_provider_validation import M605RuntimeBundle
from quantos.providers.configuration import discover_dual_market_environment
from tests.unit.governance.dual_market_configuration_fixtures import candidate_bundle


def runtime_bundle() -> M605RuntimeBundle:
    return build_m605_pending_bundle(
        discovery=discover_dual_market_environment({}),
        m604=candidate_bundle(),
    )
