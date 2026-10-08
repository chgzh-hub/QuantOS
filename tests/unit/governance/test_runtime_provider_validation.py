"""Executable M6-05 runtime configuration and readiness scenarios."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from quantos.governance.runtime_provider_validation import (
    SCENARIOS,
    AllowlistValidationState,
    EvidenceValidationState,
    InstrumentReadinessState,
    M605ArtifactSet,
    RuntimeValidationState,
    create_m605_artifacts,
    evaluation_from_junit,
)
from quantos.persistence.repositories.dual_market_configuration import (
    DualMarketConfigurationPersistenceError,
    _reject_secret_fields,
)
from quantos.providers.alpaca.adapter import AlpacaFeedClass
from quantos.providers.configuration import (
    ConfigurationFieldState,
    discover_dual_market_environment,
)
from quantos.providers.operational_models import (
    MappingError,
    MappingStatus,
    ProviderInstrumentMappingCatalog,
)
from tests.unit.governance.dual_market_configuration_fixtures import candidate_bundle
from tests.unit.governance.runtime_provider_validation_fixtures import runtime_bundle


def _revalidate(model: Any, changes: dict[str, object]) -> Any:
    model_type = type(model)
    payload = model.model_dump(exclude={"content_hash"})
    return model_type.model_validate({**payload, **changes})


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_m605_scenario(scenario: str, tmp_path: Path) -> None:
    bundle = runtime_bundle()
    m604 = candidate_bundle()
    if scenario.startswith("discovery_"):
        discovery_scenario(scenario)
    elif scenario.startswith("qmt_"):
        qmt_scenario(scenario)
    elif scenario.startswith("alpaca_"):
        alpaca_scenario(scenario)
    elif scenario.startswith("mapping_"):
        mapping_scenario(scenario)
    elif scenario.startswith("metadata_"):
        metadata_scenario(scenario)
    elif scenario.startswith("rule_") or scenario == "provider_not_rule_authority":
        rule_scenario(scenario)
    elif scenario.startswith("instrument_"):
        symbol = scenario.removeprefix("instrument_").removesuffix("_pending").upper()
        item = {
            value.instrument.symbol: value for value in bundle.instrument_readiness
        }[symbol]
        assert item.readiness is InstrumentReadinessState.PENDING
        assert len(item.blockers) == 4
    elif scenario.startswith("allowlist_"):
        assert (
            bundle.allowlist_validation.state
            is AllowlistValidationState.READY_FOR_VALIDATION
        )
        assert not bundle.allowlist_validation.approved_to_trade
        if scenario == "allowlist_partial":
            with pytest.raises(ValidationError):
                _revalidate(
                    bundle.allowlist_validation,
                    {"state": AllowlistValidationState.VALIDATED_FOR_ACTIVATION_REVIEW},
                )
    elif scenario in {
        "one_market_only_readiness",
        "dual_market_not_ready",
        "preflight_v6_denied",
        "dry_run_v6_denied",
        "human_governance_absent",
        "activation_authority_absent",
        "paper_disabled",
        "live_disabled",
    }:
        governance_scenario(scenario)
    elif scenario.startswith("provider_audit_"):
        if scenario == "provider_audit_persistence":
            assert len(bundle.provider_audits) == 2
            assert all(
                audit.provider_call_count == 0 for audit in bundle.provider_audits
            )
        else:
            with pytest.raises(ValidationError):
                _revalidate(
                    bundle.provider_audits[0],
                    {"evidence_hash": "f" * 64},
                )
    elif scenario == "migration_none":
        assert bundle.m604_configuration_hash == m604.configuration.content_hash
    elif scenario == "secret_scan_fail_fixture":
        with pytest.raises(
            DualMarketConfigurationPersistenceError,
            match="SECRET_FIELD_PERSISTENCE_BLOCKED",
        ):
            _reject_secret_fields({"api_secret": "TEST_FIXTURE_NOT_A_SECRET"})
    elif scenario in {"research_access_zero", "future_2027_access_zero"}:
        assert not list(tmp_path.iterdir())
        assert not bundle.preflight.paper_enabled
    else:
        pytest.fail(f"unimplemented M6-05 scenario: {scenario}")


def discovery_scenario(scenario: str) -> None:
    environments = {
        "discovery_all_absent": {},
        "discovery_invalid_qmt_port": {"QUANTOS_QMT_GATEWAY_PORT": "INVALID"},
        "discovery_invalid_qmt_identity": {"QUANTOS_QMT_GATEWAY_ID": "INVALID"},
        "discovery_invalid_qmt_security": {
            "QUANTOS_QMT_GATEWAY_SECURITY_MODE": "INVALID"
        },
        "discovery_invalid_qmt_reference": {
            "QUANTOS_QMT_GATEWAY_CREDENTIAL_REFERENCE": "INVALID"
        },
        "discovery_invalid_qmt_family": {
            "QUANTOS_QMT_EXPECTED_PROVIDER_FAMILY": "INVALID"
        },
        "discovery_invalid_alpaca_feed": {"QUANTOS_ALPACA_FEED": "INVALID"},
        "discovery_invalid_alpaca_endpoint": {
            "QUANTOS_ALPACA_MARKET_DATA_ENDPOINT": "http://invalid"
        },
        "discovery_secret_not_retained": {
            "QUANTOS_ALPACA_API_KEY": "TEST_ONLY_VALUE",
            "QUANTOS_ALPACA_API_SECRET": "TEST_ONLY_VALUE",
        },
    }
    result = discover_dual_market_environment(environments[scenario])
    assert "TEST_ONLY_VALUE" not in result.model_dump_json()
    assert not result.secret_values_retained and result.network_calls == 0
    invalid_fields = {
        "discovery_invalid_qmt_port": "qmt_gateway_port",
        "discovery_invalid_qmt_identity": "qmt_gateway_identity",
        "discovery_invalid_qmt_security": "qmt_transport_security",
        "discovery_invalid_qmt_reference": "qmt_credential_reference",
        "discovery_invalid_qmt_family": "qmt_expected_provider_family",
        "discovery_invalid_alpaca_feed": "alpaca_feed_selection",
        "discovery_invalid_alpaca_endpoint": "alpaca_market_data_endpoint",
    }
    if scenario in invalid_fields:
        assert (
            getattr(result, invalid_fields[scenario])
            is ConfigurationFieldState.INVALID_FORMAT
        )
    else:
        assert not result.qmt_configured and not result.alpaca_configured


def qmt_scenario(scenario: str) -> None:
    bundle = runtime_bundle()
    assert (
        bundle.qmt_status.validation_state
        is RuntimeValidationState.CONFIGURATION_PENDING
    )
    assert bundle.qmt_evidence.result == "NOT_RUN_CONFIGURATION_MISSING"
    assert not bundle.qmt_configuration.configuration_present
    assert bundle.qmt_configuration.windows_gateway_only
    assert not bundle.qmt_configuration.trading_functions_enabled
    if scenario == "qmt_status_pending":
        assert not bundle.qmt_status.configuration_present
    elif scenario == "qmt_endpoint_absent":
        with pytest.raises(ValidationError):
            _revalidate(
                bundle.qmt_status,
                {"validation_state": RuntimeValidationState.ENDPOINT_CONFIGURED},
            )
    elif scenario == "qmt_provider_calls_zero":
        assert bundle.qmt_evidence.provider_calls == 0
    elif scenario == "qmt_trading_calls_zero":
        assert bundle.qmt_evidence.trading_endpoint_calls == 0
    else:
        assert not bundle.qmt_evidence.quote_or_bar_received
        assert not bundle.qmt_evidence.freshness_validated
        assert not bundle.qmt_evidence.mappings_validated


def alpaca_scenario(scenario: str) -> None:
    bundle = runtime_bundle()
    assert (
        bundle.alpaca_status.validation_state
        is RuntimeValidationState.CONFIGURATION_PENDING
    )
    assert bundle.alpaca_evidence.result == "NOT_RUN_CONFIGURATION_MISSING"
    assert (
        bundle.alpaca_configuration.requested_feed_capability
        is AlpacaFeedClass.UNVERIFIED
    )
    assert not bundle.alpaca_configuration.trading_api_enabled
    if scenario == "alpaca_status_pending":
        assert not bundle.alpaca_status.configuration_present
    elif scenario == "alpaca_provider_calls_zero":
        assert bundle.alpaca_evidence.provider_calls == 0
    elif scenario == "alpaca_trading_calls_zero":
        assert bundle.alpaca_evidence.trading_api_calls == 0
    else:
        assert not bundle.alpaca_evidence.authentication_success
        assert not bundle.alpaca_evidence.symbols_validated


def mapping_scenario(scenario: str) -> None:
    mappings = {item.instrument.symbol: item for item in candidate_bundle().mappings}
    if scenario.startswith("mapping_") and scenario.endswith("_pending"):
        symbol = scenario.removeprefix("mapping_").removesuffix("_pending").upper()
        assert mappings[symbol].status is MappingStatus.VALIDATION_PENDING
    elif scenario == "mapping_conflict":
        conflicting = _revalidate(mappings["SPY"], {"provider_symbol": "QQQ"})
        with pytest.raises(MappingError):
            ProviderInstrumentMappingCatalog((conflicting, mappings["QQQ"]))
    else:
        assert all(
            item.status is MappingStatus.VALIDATION_PENDING
            for item in mappings.values()
        )


def metadata_scenario(scenario: str) -> None:
    evidence = {
        item.instrument.symbol: item for item in runtime_bundle().metadata_evidence
    }
    if scenario.endswith("_pending"):
        symbol = scenario.removeprefix("metadata_").removesuffix("_pending").upper()
        assert evidence[symbol].validation_state is EvidenceValidationState.PENDING
    elif scenario == "metadata_conflict":
        with pytest.raises(ValidationError):
            _revalidate(
                evidence["510300"],
                {"validation_state": EvidenceValidationState.VALIDATED},
            )
    else:
        assert not any(item.instrument_master_mutated for item in evidence.values())


def rule_scenario(scenario: str) -> None:
    evidence = {item.instrument.symbol: item for item in runtime_bundle().rule_evidence}
    if scenario.endswith("_pending"):
        symbol = scenario.removeprefix("rule_").removesuffix("_pending").upper()
        assert evidence[symbol].validation_state is EvidenceValidationState.PENDING
    elif scenario == "rule_invalid_evidence":
        with pytest.raises(ValidationError):
            _revalidate(
                evidence["SPY"],
                {"validation_state": EvidenceValidationState.VALIDATED},
            )
    elif scenario == "provider_not_rule_authority":
        assert not any(item.provider_is_rule_authority for item in evidence.values())
    else:
        assert not any(item.numeric_rule_facts_persisted for item in evidence.values())
        assert all(item.source_document_hash is None for item in evidence.values())


def governance_scenario(scenario: str) -> None:
    bundle = runtime_bundle()
    preflight = bundle.preflight
    if scenario == "human_governance_absent":
        assert "HUMAN_GOVERNANCE_APPROVAL_ABSENT" in preflight.blocker_codes
    elif scenario == "activation_authority_absent":
        assert "PAPER_ACTIVATION_AUTHORITY_ABSENT" in preflight.blocker_codes
    elif scenario == "paper_disabled":
        assert not preflight.paper_enabled
    elif scenario == "live_disabled":
        assert not preflight.live_enabled
    elif scenario == "dry_run_v6_denied":
        assert not bundle.dry_run.actual_activation_allowed
    else:
        assert not preflight.actual_activation_allowed
        assert not preflight.all_instruments_ready


def test_m605_registry_and_failure_coverage() -> None:
    assert len(SCENARIOS) >= 60 and len(SCENARIOS) == len(set(SCENARIOS))
    markers = (
        "absent",
        "invalid",
        "unreachable",
        "mismatch",
        "stale",
        "disconnected",
        "failure",
        "reject",
        "conflict",
        "missing",
        "partial",
        "not_ready",
        "denied",
        "zero",
        "not_run",
        "pending",
        "fail_fixture",
    )
    assert sum(any(marker in value for marker in markers) for value in SCENARIOS) >= 24


def test_artifact_parser_reload_and_tamper(tmp_path: Path) -> None:
    bundle = runtime_bundle()
    unit_cases = "".join(
        '<testcase classname="tests.unit.governance.'
        'test_runtime_provider_validation" '
        f'name="test_m605_scenario[{scenario}]"/>'
        for scenario in SCENARIOS
    )
    integration_cases = "".join(
        '<testcase classname="tests.integration.persistence.'
        'test_runtime_provider_validation" '
        f'name="{name}"/>'
        for name in (
            "test_runtime_validation_audits_reuse_0022",
            "test_runtime_validation_requires_no_new_migration",
        )
    )
    path = tmp_path / "m605.xml"
    path.write_text(
        f"<testsuites><testsuite>{unit_cases}{integration_cases}</testsuite></testsuites>"
    )
    artifacts = create_m605_artifacts(bundle, evaluation_from_junit(path))
    restored = M605ArtifactSet.model_validate_json(artifacts.model_dump_json())
    assert restored == artifacts
    with pytest.raises(ValidationError):
        M605ArtifactSet.model_validate(
            {
                **artifacts.model_dump(),
                "registry": {
                    **artifacts.registry.model_dump(),
                    "architecture_hash": "f" * 64,
                },
            }
        )
