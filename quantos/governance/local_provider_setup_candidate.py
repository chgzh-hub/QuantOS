"""Deterministic M6-06 candidate for the current unconfigured local runtime."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid5

from quantos.governance.dual_market_configuration import (
    ProviderValidationOutcome,
    make_validation_audit,
)
from quantos.governance.local_provider_setup import (
    EvidenceState,
    FormalInstrumentRuntimeStatus,
    LocalProviderSetupStatus,
    LocalRuntimeSetupState,
    M606Bundle,
    PaperActivationDryRunV7,
    PaperActivationPreflightV7,
)
from quantos.governance.runtime_provider_validation import M605RuntimeBundle
from quantos.providers.configuration import DualMarketEnvironmentDiscovery
from quantos.providers.operational_models import OperationalMarket
from quantos.providers.smoke import (
    ProviderSmokeOutcome,
    ProviderSmokeValidationResult,
    SmokeCheckState,
)

NAMESPACE = UUID("407ab934-0dac-4cf5-a6c0-000000000606")
RECORDED_AT = datetime(2026, 10, 9, tzinfo=timezone.utc)


def _id(label: str) -> UUID:
    return uuid5(NAMESPACE, label)


def _not_run(provider: object) -> ProviderSmokeValidationResult:
    from quantos.providers.operational_models import OperationalProvider

    assert isinstance(provider, OperationalProvider)
    return ProviderSmokeValidationResult(
        provider=provider,
        validated_at=RECORDED_AT,
        configuration_status="CONFIGURATION_MISSING",
        connectivity=SmokeCheckState.NOT_RUN,
        authentication=SmokeCheckState.NOT_RUN,
        capability="UNVERIFIED_READ_ONLY_MARKET_DATA",
        instruments=(),
        freshness=SmokeCheckState.NOT_RUN,
        mapping=SmokeCheckState.NOT_RUN,
        network_calls=0,
        outcome=ProviderSmokeOutcome.NOT_RUN_CONFIGURATION_MISSING,
        reason_codes=("RUNTIME_CONFIGURATION_MISSING",),
    )


def build_m606_pending_bundle(
    *,
    discovery: DualMarketEnvironmentDiscovery,
    m605: M605RuntimeBundle,
) -> M606Bundle:
    if discovery.qmt_configured or discovery.alpaca_configured:
        raise ValueError("M6_06_REAL_SMOKE_REQUIRED_FOR_PRESENT_CONFIGURATION")
    qmt_smoke = _not_run(m605.qmt_status.provider)
    alpaca_smoke = _not_run(m605.alpaca_status.provider)
    qmt_setup = LocalProviderSetupStatus(
        provider=m605.qmt_status.provider,
        configuration_complete=False,
        real_smoke_validated=False,
        state=LocalRuntimeSetupState.LOCAL_SETUP_READY_RUNTIME_CONFIGURATION_PENDING,
    )
    alpaca_setup = LocalProviderSetupStatus(
        provider=m605.alpaca_status.provider,
        configuration_complete=False,
        real_smoke_validated=False,
        state=LocalRuntimeSetupState.LOCAL_SETUP_READY_RUNTIME_CONFIGURATION_PENDING,
    )
    statuses = tuple(
        FormalInstrumentRuntimeStatus(
            instrument=old.instrument,
            provider=old.provider,
            metadata=EvidenceState.PENDING,
            mapping=old.mapping_state,
            provider_smoke=EvidenceState.PENDING,
            rules=EvidenceState.PENDING,
            readiness=EvidenceState.PENDING,
            blockers=old.blockers,
        )
        for old in m605.instrument_readiness
    )
    blockers = (
        "PROVIDER_DOCTOR_CONFIGURATION_INCOMPLETE",
        "QMT_WINDOWS_GATEWAY_UNAVAILABLE",
        *m605.preflight.blocker_codes,
    )
    preflight = PaperActivationPreflightV7(
        provider_doctor_complete=True,
        runtime_configuration_complete=False,
        real_smoke_evidence_complete=False,
        gateway_boot_identity_validated=False,
        sanitized_provider_evidence_complete=True,
        all_instruments_ready=False,
        rule_source_provenance_complete=False,
        blocker_codes=blockers,
    )
    cn = tuple(
        item.instrument
        for item in statuses
        if item.provider == m605.qmt_status.provider
    )
    us = tuple(
        item.instrument
        for item in statuses
        if item.provider == m605.alpaca_status.provider
    )
    audits = (
        make_validation_audit(
            configuration_hash=m605.m604_configuration_hash,
            provider=m605.qmt_status.provider,
            instruments=cn,
            timestamp=RECORDED_AT,
            capability="M6_06_QMT_LOCAL_SETUP_READY_CONFIGURATION_MISSING",
            outcome=ProviderValidationOutcome.NOT_RUN_CONFIGURATION_MISSING,
            provider_call_count=0,
            audit_id=_id("QMT_LOCAL_SETUP_AUDIT"),
        ),
        make_validation_audit(
            configuration_hash=m605.m604_configuration_hash,
            provider=m605.alpaca_status.provider,
            instruments=us,
            timestamp=RECORDED_AT,
            capability="M6_06_ALPACA_LOCAL_SETUP_READY_CONFIGURATION_MISSING",
            outcome=ProviderValidationOutcome.NOT_RUN_CONFIGURATION_MISSING,
            provider_call_count=0,
            audit_id=_id("ALPACA_LOCAL_SETUP_AUDIT"),
        ),
    )
    assert all(
        item.market in {OperationalMarket.CN, OperationalMarket.US}
        for item in m605.formal_scope.entries
    )
    return M606Bundle(
        qmt_setup=qmt_setup,
        alpaca_setup=alpaca_setup,
        qmt_smoke=qmt_smoke,
        alpaca_smoke=alpaca_smoke,
        qmt_windows_smoke="NOT_RUN_ENVIRONMENT_UNAVAILABLE",
        instrument_statuses=statuses,
        preflight=preflight,
        dry_run=PaperActivationDryRunV7(preflight=preflight),
        sanitized_audits=audits,
    )
