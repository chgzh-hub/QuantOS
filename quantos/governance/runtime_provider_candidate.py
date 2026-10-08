"""Deterministic M6-05 pending-runtime evidence construction."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid5

from quantos.governance.dual_market_candidate import M604CandidateBundle
from quantos.governance.dual_market_configuration import (
    ProviderValidationOutcome,
    make_validation_audit,
)
from quantos.governance.runtime_provider_validation import (
    AllowlistValidationState,
    AlpacaMarketDataRuntimeConfiguration,
    AlpacaOperationalValidationEvidence,
    EvidenceValidationState,
    FormalAllowlistValidation,
    InstrumentMetadataValidationEvidence,
    InstrumentReadinessState,
    M605RuntimeBundle,
    MarketRuleSourceEvidence,
    OperationalInstrumentReadiness,
    PaperActivationDryRunV6,
    PaperActivationPreflightV6,
    ProviderRuntimeConfigurationStatus,
    QmtGatewayRuntimeConfiguration,
    QmtOperationalValidationEvidence,
    RuleCategory,
    RuntimeSmokeOutcome,
    RuntimeValidationState,
)
from quantos.providers.alpaca.adapter import AlpacaFeedClass
from quantos.providers.configuration import DualMarketEnvironmentDiscovery
from quantos.providers.operational_models import OperationalMarket, OperationalProvider

M605_NAMESPACE = UUID("407ab934-0dac-4cf5-a6c0-000000000605")
RECORDED_AT = datetime(2026, 10, 8, tzinfo=timezone.utc)


def _id(label: str) -> UUID:
    return uuid5(M605_NAMESPACE, label)


def build_m605_pending_bundle(
    *,
    discovery: DualMarketEnvironmentDiscovery,
    m604: M604CandidateBundle,
) -> M605RuntimeBundle:
    """Build truthful pending evidence when neither runtime config is complete."""
    if discovery.qmt_configured or discovery.alpaca_configured:
        raise ValueError("M6_05_REAL_SMOKE_REQUIRED_FOR_PRESENT_CONFIGURATION")

    qmt_status = ProviderRuntimeConfigurationStatus(
        provider=OperationalProvider.QMT_GATEWAY,
        configuration_present=False,
        configuration_valid_shape=False,
        credential_reference_present=False,
        endpoint_present=False,
        transport_security_present=False,
        validation_state=RuntimeValidationState.CONFIGURATION_PENDING,
    )
    alpaca_status = ProviderRuntimeConfigurationStatus(
        provider=OperationalProvider.ALPACA_MARKET_DATA,
        configuration_present=False,
        configuration_valid_shape=False,
        credential_reference_present=False,
        endpoint_present=False,
        transport_security_present=False,
        validation_state=RuntimeValidationState.CONFIGURATION_PENDING,
    )
    qmt_configuration = QmtGatewayRuntimeConfiguration(
        version="M6-05-1",
        gateway_endpoint_identity=None,
        configuration_present=False,
    )
    alpaca_configuration = AlpacaMarketDataRuntimeConfiguration(
        version="M6-05-1",
        requested_feed_capability=AlpacaFeedClass.UNVERIFIED,
        configuration_present=False,
    )
    cn_instruments = tuple(
        entry.canonical_instrument.instrument for entry in m604.scope.entries[:2]
    )
    us_instruments = tuple(
        entry.canonical_instrument.instrument for entry in m604.scope.entries[2:]
    )
    qmt_evidence = QmtOperationalValidationEvidence(
        runtime_configuration_hash=qmt_configuration.content_hash,
        provider_family="QMT_XTDATA_UNVERIFIED",
        validation_time=RECORDED_AT,
        instruments=cn_instruments,
        quote_or_bar_received=False,
        freshness_validated=False,
        sequence_validated=False,
        mappings_validated=False,
        rule_bindings_validated=False,
        result=RuntimeSmokeOutcome.NOT_RUN_CONFIGURATION_MISSING,
        provider_calls=0,
    )
    alpaca_evidence = AlpacaOperationalValidationEvidence(
        runtime_configuration_hash=alpaca_configuration.content_hash,
        validation_time=RECORDED_AT,
        authentication_success=False,
        feed_capability=AlpacaFeedClass.UNVERIFIED,
        symbols_validated=(),
        quote_success=False,
        bar_success=False,
        freshness_validated=False,
        schema_validated=False,
        mappings_validated=False,
        result=RuntimeSmokeOutcome.NOT_RUN_CONFIGURATION_MISSING,
        provider_calls=0,
    )
    metadata = tuple(
        InstrumentMetadataValidationEvidence(
            instrument=entry.canonical_instrument.instrument,
            provider=entry.provider,
            source_identity=(
                "QMT_PROVIDER_CATALOG_CONFIGURATION_MISSING"
                if entry.market is OperationalMarket.CN
                else "EXISTING_INSTRUMENT_MASTER_PROVIDER_PROVENANCE_PENDING"
            ),
            validation_time=RECORDED_AT,
            validation_state=EvidenceValidationState.PENDING,
            canonical_symbol_validated=entry.market is OperationalMarket.US,
            exchange_validated=entry.market is OperationalMarket.US,
            asset_type_validated=entry.market is OperationalMarket.US,
            currency_validated=entry.market is OperationalMarket.US,
            provider_code_validated=False,
            instrument_master_present=entry.market is OperationalMarket.US,
        )
        for entry in m604.scope.entries
    )
    rule_evidence = tuple(
        MarketRuleSourceEvidence(
            market=entry.market,
            exchange=entry.canonical_instrument.instrument.exchange,
            instrument=entry.canonical_instrument.instrument,
            rule_categories=(
                (
                    RuleCategory.LOT_SIZE,
                    RuleCategory.TICK_SIZE,
                    RuleCategory.TRADING_SESSIONS,
                    RuleCategory.PRICE_LIMIT,
                    RuleCategory.SUSPENSION,
                    RuleCategory.ORDER_TYPE,
                    RuleCategory.TIME_IN_FORCE,
                )
                if entry.market is OperationalMarket.CN
                else (
                    RuleCategory.TICK_SIZE,
                    RuleCategory.TRADING_SESSIONS,
                    RuleCategory.ORDER_TYPE,
                    RuleCategory.TIME_IN_FORCE,
                    RuleCategory.EXTENDED_HOURS,
                    RuleCategory.FRACTIONAL_SHARES,
                )
            ),
            source_identity="OFFICIAL_RULE_SOURCE_NOT_CONFIGURED",
            recorded_date=RECORDED_AT.date(),
            validation_state=EvidenceValidationState.PENDING,
        )
        for entry in m604.scope.entries
    )
    readiness = tuple(
        OperationalInstrumentReadiness(
            instrument=entry.canonical_instrument.instrument,
            provider=entry.provider,
            metadata_state=EvidenceValidationState.PENDING,
            mapping_state=mapping.status,
            market_data_state=EvidenceValidationState.PENDING,
            market_rule_state=EvidenceValidationState.PENDING,
            readiness=InstrumentReadinessState.PENDING,
            blockers=(
                "METADATA_VALIDATION_PENDING",
                "MAPPING_VALIDATION_PENDING",
                (
                    "QMT_CONFIGURATION_OR_VALIDATION_PENDING"
                    if entry.market is OperationalMarket.CN
                    else "ALPACA_CONFIGURATION_OR_VALIDATION_PENDING"
                ),
                "MARKET_RULE_SOURCE_VALIDATION_PENDING",
            ),
        )
        for entry, mapping in zip(m604.scope.entries, m604.mappings, strict=True)
    )
    allowlist_validation = FormalAllowlistValidation(
        allowlist_hash=m604.allowlist.content_hash,
        formal_scope_hash=m604.scope.content_hash,
        state=AllowlistValidationState.READY_FOR_VALIDATION,
        metadata_validated=False,
        mappings_validated=False,
        providers_validated=False,
        rules_validated=False,
    )
    blockers = (
        "QMT_CONFIGURATION_OR_VALIDATION_PENDING",
        "ALPACA_CONFIGURATION_OR_VALIDATION_PENDING",
        "MARKET_RULE_SOURCE_VALIDATION_PENDING",
        "CANONICAL_INSTRUMENT_VALIDATION_PENDING",
        "PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL",
        "HUMAN_GOVERNANCE_APPROVAL_ABSENT",
        "PAPER_ACTIVATION_AUTHORITY_ABSENT",
        "PAPER_ENVIRONMENT_DISABLED",
    )
    preflight = PaperActivationPreflightV6(
        runtime_configuration_complete=False,
        real_provider_validation_complete=False,
        all_instruments_ready=False,
        rule_source_provenance_complete=False,
        formal_allowlist_validated=False,
        blocker_codes=blockers,
    )
    audits = (
        make_validation_audit(
            configuration_hash=m604.configuration.content_hash,
            provider=OperationalProvider.QMT_GATEWAY,
            instruments=cn_instruments,
            timestamp=RECORDED_AT,
            capability="M6_05_QMT_RUNTIME_CONFIGURATION_MISSING",
            outcome=ProviderValidationOutcome.NOT_RUN_CONFIGURATION_MISSING,
            provider_call_count=0,
            audit_id=_id("QMT_RUNTIME_DISCOVERY_AUDIT"),
        ),
        make_validation_audit(
            configuration_hash=m604.configuration.content_hash,
            provider=OperationalProvider.ALPACA_MARKET_DATA,
            instruments=us_instruments,
            timestamp=RECORDED_AT,
            capability="M6_05_ALPACA_RUNTIME_CONFIGURATION_MISSING",
            outcome=ProviderValidationOutcome.NOT_RUN_CONFIGURATION_MISSING,
            provider_call_count=0,
            audit_id=_id("ALPACA_RUNTIME_DISCOVERY_AUDIT"),
        ),
    )
    return M605RuntimeBundle(
        m604_configuration_hash=m604.configuration.content_hash,
        formal_scope=m604.scope,
        qmt_status=qmt_status,
        alpaca_status=alpaca_status,
        qmt_configuration=qmt_configuration,
        alpaca_configuration=alpaca_configuration,
        qmt_evidence=qmt_evidence,
        alpaca_evidence=alpaca_evidence,
        metadata_evidence=metadata,
        rule_evidence=rule_evidence,
        instrument_readiness=readiness,
        allowlist_validation=allowlist_validation,
        preflight=preflight,
        dry_run=PaperActivationDryRunV6(preflight=preflight),
        provider_audits=audits,
    )
