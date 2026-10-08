"""Deterministic non-operational M6-04 formal-candidate fixtures."""

from uuid import UUID

from quantos.execution.paper_feed_models import FeedInstrument
from quantos.governance.dual_market_candidate import (
    M604CandidateBundle,
    build_m604_candidate,
)
from quantos.governance.dual_market_configuration import PaperActivationPreflightV5
from quantos.providers.configuration import discover_dual_market_environment

SPY = FeedInstrument(
    instrument_id=UUID("00000000-0000-0000-0000-000000001601"),
    symbol="SPY",
    exchange="ARCX",
)
QQQ = FeedInstrument(
    instrument_id=UUID("00000000-0000-0000-0000-000000001701"),
    symbol="QQQ",
    exchange="XNAS",
)


def candidate_bundle() -> M604CandidateBundle:
    return build_m604_candidate(
        discovery=discover_dual_market_environment({}),
        spy=SPY,
        qqq=QQQ,
    )


def pending_preflight() -> PaperActivationPreflightV5:
    bundle = candidate_bundle()
    return PaperActivationPreflightV5.evaluate(
        configuration=bundle.configuration,
        scope=bundle.scope,
        mapping_integrity_valid=True,
        rule_bindings_complete=True,
        rule_sources_validated=False,
        qmt_operational_validated=False,
        alpaca_operational_validated=False,
    )
