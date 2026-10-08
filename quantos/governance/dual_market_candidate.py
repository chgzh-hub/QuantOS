"""Deterministic M6-04 formal-candidate construction with pending authorities."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID, uuid5

from quantos.execution.paper_feed_models import (
    AllowlistStatus,
    FeedInstrument,
    PaperInstrumentAllowlist,
)
from quantos.governance.dual_market_configuration import (
    CandidateMarketRuleAuthority,
    CanonicalIdentityStatus,
    CanonicalInstrumentCandidate,
    DualMarketOperationalConfiguration,
    FormalScopeEntry,
    FormalScopeStatus,
    M6FormalPaperInstrumentScope,
    OperationalConfigurationState,
    OperationalProviderValidationAudit,
    ProviderValidationOutcome,
    ProviderValidationStage,
    RuleSourceStatus,
    SanitizedProviderConfiguration,
    make_validation_audit,
)
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.providers.alpaca.adapter import AlpacaFeedClass
from quantos.providers.configuration import DualMarketEnvironmentDiscovery
from quantos.providers.operational_models import (
    MappingStatus,
    OperationalMarket,
    OperationalProvider,
    ProviderInstrumentMapping,
)

M604_NAMESPACE = UUID("407ab934-0dac-4cf5-a6c0-000000000604")
EFFECTIVE_FROM = datetime(2026, 10, 7, tzinfo=timezone.utc)


def _id(label: str) -> UUID:
    return uuid5(M604_NAMESPACE, label)


CN_510300 = FeedInstrument(
    instrument_id=_id("CN:510300:SSE:CANDIDATE"), symbol="510300", exchange="SSE"
)
CN_159915 = FeedInstrument(
    instrument_id=_id("CN:159915:SZSE:CANDIDATE"), symbol="159915", exchange="SZSE"
)


@dataclass(frozen=True, slots=True)
class M604CandidateBundle:
    allowlist: PaperInstrumentAllowlist
    mappings: tuple[ProviderInstrumentMapping, ...]
    rules: tuple[CandidateMarketRuleAuthority, ...]
    scope: M6FormalPaperInstrumentScope
    configuration: DualMarketOperationalConfiguration
    audits: tuple[OperationalProviderValidationAudit, ...]


def build_m604_candidate(
    *,
    discovery: DualMarketEnvironmentDiscovery,
    spy: FeedInstrument,
    qqq: FeedInstrument,
    alpaca_feed_class: AlpacaFeedClass = AlpacaFeedClass.UNVERIFIED,
) -> M604CandidateBundle:
    """Create a formal candidate, never an activation or operational approval."""
    candidates = (
        CanonicalInstrumentCandidate(
            instrument=CN_510300,
            name="CSI 300 ETF candidate",
            currency="CNY",
            identity_status=CanonicalIdentityStatus.METADATA_VALIDATION_PENDING,
            metadata_source_reference="OPERATOR_SCOPE_DECISION_METADATA_AUTHORITY_PENDING",
            core_instrument_reused=False,
        ),
        CanonicalInstrumentCandidate(
            instrument=CN_159915,
            name="ChiNext ETF candidate",
            currency="CNY",
            identity_status=CanonicalIdentityStatus.METADATA_VALIDATION_PENDING,
            metadata_source_reference="OPERATOR_SCOPE_DECISION_METADATA_AUTHORITY_PENDING",
            core_instrument_reused=False,
        ),
        CanonicalInstrumentCandidate(
            instrument=spy,
            name="SPDR S&P 500 ETF Trust",
            currency="USD",
            identity_status=CanonicalIdentityStatus.METADATA_MATCH_PROVENANCE_PENDING,
            metadata_source_reference="EXISTING_CORE_INSTRUMENT_PROVENANCE_VALIDATION_PENDING",
            core_instrument_reused=True,
        ),
        CanonicalInstrumentCandidate(
            instrument=qqq,
            name="Invesco QQQ Trust, Series 1",
            currency="USD",
            identity_status=CanonicalIdentityStatus.METADATA_MATCH_PROVENANCE_PENDING,
            metadata_source_reference="EXISTING_CORE_INSTRUMENT_PROVENANCE_VALIDATION_PENDING",
            core_instrument_reused=True,
        ),
    )
    mappings = tuple(
        ProviderInstrumentMapping(
            mapping_id=_id(f"MAPPING:{candidate.instrument.symbol}"),
            version="M6-04-1",
            provider=(
                OperationalProvider.QMT_GATEWAY
                if candidate.currency == "CNY"
                else OperationalProvider.ALPACA_MARKET_DATA
            ),
            provider_symbol={
                "510300": "510300.SH",
                "159915": "159915.SZ",
                "SPY": "SPY",
                "QQQ": "QQQ",
            }[candidate.instrument.symbol],
            instrument=candidate.instrument,
            market=(
                OperationalMarket.CN
                if candidate.currency == "CNY"
                else OperationalMarket.US
            ),
            status=MappingStatus.VALIDATION_PENDING,
            operator_reference="M6-04_FORMAL_CANDIDATE_PROVIDER_VALIDATION_PENDING",
            effective_from=EFFECTIVE_FROM,
        )
        for candidate in candidates
    )
    rules = tuple(
        CandidateMarketRuleAuthority(
            instrument=candidate.instrument,
            market=(
                OperationalMarket.CN
                if candidate.currency == "CNY"
                else OperationalMarket.US
            ),
            source_status=RuleSourceStatus.RULE_SOURCE_VALIDATION_PENDING,
            source_reference="OFFICIAL_RULE_SOURCE_VALIDATION_PENDING",
            order_types=(
                ("LIMIT",) if candidate.currency == "CNY" else ("MARKET", "LIMIT")
            ),
            session_authority="MARKET_CALENDAR_AUTHORITY_VALIDATION_PENDING",
            price_limit_authority=(
                "CN_PRICE_LIMIT_AUTHORITY_VALIDATION_PENDING"
                if candidate.currency == "CNY"
                else None
            ),
            operationally_usable=False,
        )
        for candidate in candidates
    )
    policy_hash = portfolio_semantic_hash(
        {
            "authority": "M6-03_CN_US_RULE_DECISION",
            "status": "SOURCE_VALIDATION_PENDING",
        }
    )
    model_hash = portfolio_semantic_hash(
        {"venue": "INTERNAL_DURABLE_PAPER_VENUE", "status": "MODEL_BINDING_PENDING"}
    )
    allowlist = PaperInstrumentAllowlist(
        allowlist_id=_id("FORMAL_CANDIDATE_ALLOWLIST"),
        version="M6-04-1",
        status=AllowlistStatus.READY_FOR_VALIDATION,
        environment="PAPER",
        instruments=tuple(candidate.instrument for candidate in candidates),
        effective_from=EFFECTIVE_FROM,
        operator_reference="M6-04_FORMAL_ACTIVATION_CANDIDATE_SCOPE_NOT_GOVERNANCE",
        policy_hash=policy_hash,
        model_hash=model_hash,
        # M6-02's base schema cannot express per-market order types. Keep its
        # common denominator conservative; exact entries below authorize US MARKET.
        order_types=("LIMIT",),
    )
    entries = tuple(
        FormalScopeEntry(
            canonical_instrument=candidate,
            market=mapping.market,
            provider=mapping.provider,
            provider_symbol=mapping.provider_symbol,
            mapping_hash=mapping.content_hash,
            rule_authority_hash=rule.content_hash,
            order_types=rule.order_types,
        )
        for candidate, mapping, rule in zip(candidates, mappings, rules, strict=True)
    )
    scope = M6FormalPaperInstrumentScope(
        scope_id=_id("FORMAL_CANDIDATE_SCOPE"),
        version="M6-04-1",
        base_allowlist_hash=allowlist.content_hash,
        status=FormalScopeStatus.READY_FOR_VALIDATION,
        entries=entries,
        effective_from=EFFECTIVE_FROM,
        operator_reference="M6-04_FORMAL_CANDIDATE_SCOPE_CONFIGURATION",
    )
    cn = SanitizedProviderConfiguration(
        provider=OperationalProvider.QMT_GATEWAY,
        stage=ProviderValidationStage.CONFIGURATION_PENDING,
        configured=discovery.qmt_configured,
        sanitized_configuration_identity="RUNTIME_CONFIGURATION_PRESENT"
        if discovery.qmt_configured
        else "NOT_CONFIGURED",
        feed_capability="QMT_PROVIDER_CAPABILITY_UNVERIFIED",
    )
    us = SanitizedProviderConfiguration(
        provider=OperationalProvider.ALPACA_MARKET_DATA,
        stage=ProviderValidationStage.CONFIGURATION_PENDING,
        configured=discovery.alpaca_configured,
        sanitized_configuration_identity="RUNTIME_CONFIGURATION_PRESENT"
        if discovery.alpaca_configured
        else "NOT_CONFIGURED",
        feed_capability=alpaca_feed_class.value,
    )
    configuration = DualMarketOperationalConfiguration(
        configuration_id=_id("OPERATIONAL_CONFIGURATION"),
        version="M6-04-1",
        cn_provider=cn,
        us_provider=us,
        qmt_gateway_endpoint_identity=None,
        alpaca_feed_capability=alpaca_feed_class,
        instrument_scope_hash=scope.content_hash,
        durable_allowlist_hash=allowlist.content_hash,
        provider_mapping_hashes=tuple(item.content_hash for item in mappings),
        cn_rule_authority_hashes=tuple(item.content_hash for item in rules[:2]),
        us_rule_authority_hashes=tuple(item.content_hash for item in rules[2:]),
        effective_from=EFFECTIVE_FROM,
        state=OperationalConfigurationState.CONFIGURATION_PENDING,
    )
    audits = (
        make_validation_audit(
            configuration_hash=configuration.content_hash,
            provider=OperationalProvider.QMT_GATEWAY,
            instruments=(CN_510300, CN_159915),
            timestamp=EFFECTIVE_FROM,
            capability="QMT_PROVIDER_CAPABILITY_UNVERIFIED",
            outcome=ProviderValidationOutcome.NOT_RUN_CONFIGURATION_MISSING,
            provider_call_count=0,
            audit_id=_id("QMT_DISCOVERY_AUDIT"),
        ),
        make_validation_audit(
            configuration_hash=configuration.content_hash,
            provider=OperationalProvider.ALPACA_MARKET_DATA,
            instruments=(spy, qqq),
            timestamp=EFFECTIVE_FROM,
            capability=alpaca_feed_class.value,
            outcome=ProviderValidationOutcome.NOT_RUN_CONFIGURATION_MISSING,
            provider_call_count=0,
            audit_id=_id("ALPACA_DISCOVERY_AUDIT"),
        ),
    )
    return M604CandidateBundle(
        allowlist=allowlist,
        mappings=mappings,
        rules=rules,
        scope=scope,
        configuration=configuration,
        audits=audits,
    )
