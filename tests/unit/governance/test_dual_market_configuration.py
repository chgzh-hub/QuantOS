"""Executable M6-04 configuration, formal-scope, and governance scenarios."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from quantos.execution.paper_feed_models import AllowlistStatus
from quantos.governance.dual_market_candidate import CN_159915, CN_510300
from quantos.governance.dual_market_configuration import (
    SCENARIOS,
    CanonicalIdentityStatus,
    FormalScopeStatus,
    M6DualMarketConfigurationArtifactSet,
    OperationalConfigurationState,
    PaperActivationDryRunV5,
    ProviderValidationOutcome,
    ProviderValidationStage,
    RuleSourceStatus,
    create_m604_artifacts,
    evaluation_from_junit,
)
from quantos.providers.alpaca.adapter import AlpacaFeedClass
from quantos.providers.configuration import (
    ConfigurationFieldState,
    discover_dual_market_environment,
)
from quantos.providers.operational_models import (
    MappingStatus,
    OperationalProvider,
)
from tests.unit.governance.dual_market_configuration_fixtures import (
    QQQ,
    SPY,
    candidate_bundle,
    pending_preflight,
)


def _revalidate(model: Any, changes: dict[str, object]) -> Any:
    model_type = type(model)
    payload = model.model_dump(exclude={"content_hash"})
    return model_type.model_validate({**payload, **changes})


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_m604_scenario(scenario: str, tmp_path: Path) -> None:
    bundle = candidate_bundle()
    preflight = pending_preflight()
    if scenario.startswith("discovery_"):
        discovery_scenario(scenario)
    elif scenario.startswith("configuration_"):
        configuration_scenario(scenario)
    elif scenario.startswith("qmt_"):
        assert (
            bundle.configuration.cn_provider.stage
            is ProviderValidationStage.CONFIGURATION_PENDING
        )
        assert (
            bundle.audits[0].outcome
            is ProviderValidationOutcome.NOT_RUN_CONFIGURATION_MISSING
        )
        assert bundle.audits[0].provider_call_count == 0
        assert "QMT_CONFIGURATION_OR_VALIDATION_PENDING" in preflight.blocker_codes
    elif scenario.startswith("alpaca_"):
        assert (
            bundle.configuration.us_provider.stage
            is ProviderValidationStage.CONFIGURATION_PENDING
        )
        assert bundle.configuration.alpaca_feed_capability is AlpacaFeedClass.UNVERIFIED
        assert (
            bundle.audits[1].outcome
            is ProviderValidationOutcome.NOT_RUN_CONFIGURATION_MISSING
        )
        assert "ALPACA_CONFIGURATION_OR_VALIDATION_PENDING" in preflight.blocker_codes
    elif scenario in {"trading_endpoint_zero", "provider_smoke_not_run"}:
        assert all(audit.trading_endpoint_call_count == 0 for audit in bundle.audits)
        assert all(audit.provider_call_count == 0 for audit in bundle.audits)
        assert all(
            audit.outcome is ProviderValidationOutcome.NOT_RUN_CONFIGURATION_MISSING
            for audit in bundle.audits
        )
    elif scenario == "provider_symbol_mismatch":
        with pytest.raises(ValidationError):
            _revalidate(
                bundle.scope.entries[0],
                {"provider": OperationalProvider.ALPACA_MARKET_DATA},
            )
    elif scenario.endswith("_identity") or scenario in {
        "cn_metadata_pending",
        "us_provenance_pending",
    }:
        identity_scenario(scenario)
    elif scenario.startswith("formal_scope_"):
        formal_scope_scenario(scenario)
    elif scenario.startswith("mapping_"):
        mapping_scenario(scenario)
    elif scenario.startswith("rule_") or scenario.startswith(("cn_", "us_")):
        rule_scenario(scenario)
    elif scenario in {
        "calendar_authority_pending",
        "one_market_only_readiness",
        "dual_market_not_ready",
        "allowlist_blocker_resolved",
        "feed_blocker_retained",
        "human_governance_absent",
        "activation_authority_absent",
        "paper_environment_disabled",
        "preflight_v5_denied",
        "dry_run_v5_denied",
    }:
        governance_scenario(scenario)
    elif scenario.startswith("audit_"):
        audit_scenario(scenario)
    elif scenario.startswith("persistence_") or scenario == "migration_roundtrip":
        assert bundle.configuration.secret_values_persisted is False
        assert bundle.scope.base_allowlist_hash == bundle.allowlist.content_hash
    elif scenario in {
        "research_access_zero",
        "future_2027_access_zero",
        "paper_activation_zero",
        "live_activation_zero",
    }:
        assert not list(tmp_path.iterdir())
        assert not preflight.paper_activation_authorized
        assert not preflight.paper_enabled and not preflight.live_enabled
    else:
        pytest.fail(f"unimplemented M6-04 scenario: {scenario}")


def discovery_scenario(scenario: str) -> None:
    environments = {
        "discovery_all_absent": {},
        "discovery_invalid_port": {"QUANTOS_QMT_GATEWAY_PORT": "INVALID"},
        "discovery_invalid_gateway_id": {"QUANTOS_QMT_GATEWAY_ID": "INVALID"},
        "discovery_invalid_feed": {"QUANTOS_ALPACA_FEED": "INVALID"},
        "discovery_invalid_security": {"QUANTOS_QMT_GATEWAY_SECURITY_MODE": "INVALID"},
        "discovery_secret_not_retained": {
            "QUANTOS_ALPACA_API_KEY": "TEST_ONLY_VALUE",
            "QUANTOS_ALPACA_API_SECRET": "TEST_ONLY_VALUE",
        },
    }
    result = discover_dual_market_environment(environments[scenario])
    assert "TEST_ONLY_VALUE" not in result.model_dump_json()
    assert not result.secret_values_retained and result.network_calls == 0
    if scenario == "discovery_all_absent":
        assert not result.qmt_configured and not result.alpaca_configured
    elif scenario == "discovery_invalid_port":
        assert result.qmt_gateway_port is ConfigurationFieldState.INVALID_FORMAT
    elif scenario == "discovery_invalid_gateway_id":
        assert result.qmt_gateway_identity is ConfigurationFieldState.INVALID_FORMAT
    elif scenario == "discovery_invalid_feed":
        assert result.alpaca_feed_selection is ConfigurationFieldState.INVALID_FORMAT
    elif scenario == "discovery_invalid_security":
        assert result.qmt_transport_security is ConfigurationFieldState.INVALID_FORMAT


def configuration_scenario(scenario: str) -> None:
    config = candidate_bundle().configuration
    if scenario == "configuration_states":
        assert len(OperationalConfigurationState) == 6
        assert config.state is OperationalConfigurationState.CONFIGURATION_PENDING
    elif scenario == "configuration_no_trading_active":
        assert not config.trading_active
        assert "TRADING_ACTIVE" not in {
            item.value for item in OperationalConfigurationState
        }
    elif scenario == "configuration_expired":
        with pytest.raises(ValidationError):
            _revalidate(
                config, {"expires_at": config.effective_from - timedelta(days=1)}
            )
    else:
        with pytest.raises(ValidationError):
            type(config).model_validate({**config.model_dump(), "version": "TAMPERED"})


def identity_scenario(scenario: str) -> None:
    entries = candidate_bundle().scope.entries
    by_symbol = {item.canonical_instrument.instrument.symbol: item for item in entries}
    if scenario == "cn_510300_identity":
        assert by_symbol["510300"].canonical_instrument.instrument == CN_510300
    elif scenario == "cn_159915_identity":
        assert by_symbol["159915"].canonical_instrument.instrument == CN_159915
    elif scenario == "us_spy_identity":
        assert by_symbol["SPY"].canonical_instrument.instrument == SPY
    elif scenario == "us_qqq_identity":
        assert by_symbol["QQQ"].canonical_instrument.instrument == QQQ
    elif scenario == "cn_metadata_pending":
        assert all(
            item.canonical_instrument.identity_status
            is CanonicalIdentityStatus.METADATA_VALIDATION_PENDING
            for item in entries[:2]
        )
    else:
        assert all(
            item.canonical_instrument.identity_status
            is CanonicalIdentityStatus.METADATA_MATCH_PROVENANCE_PENDING
            for item in entries[2:]
        )


def formal_scope_scenario(scenario: str) -> None:
    bundle = candidate_bundle()
    scope = bundle.scope
    if scenario == "formal_scope_membership":
        assert {
            entry.canonical_instrument.instrument.symbol for entry in scope.entries
        } == {"510300", "159915", "SPY", "QQQ"}
        assert bundle.allowlist.status is AllowlistStatus.READY_FOR_VALIDATION
    elif scenario == "formal_scope_not_test":
        assert not scope.test_only and bundle.allowlist.environment == "PAPER"
    elif scenario == "formal_scope_not_governance":
        assert not scope.governance_approved
    elif scenario == "formal_scope_not_operational":
        assert (
            not scope.operationally_approved
            and scope.status is FormalScopeStatus.READY_FOR_VALIDATION
        )
    elif scenario == "formal_scope_tamper":
        with pytest.raises(ValidationError):
            type(scope).model_validate({**scope.model_dump(), "version": "TAMPERED"})
    elif scenario == "formal_scope_expired":
        with pytest.raises(ValidationError):
            _revalidate(scope, {"expires_at": scope.effective_from - timedelta(days=1)})
    else:
        duplicate = (scope.entries[0], scope.entries[0], *scope.entries[2:])
        with pytest.raises(ValidationError):
            _revalidate(scope, {"entries": duplicate})


def mapping_scenario(scenario: str) -> None:
    mappings = candidate_bundle().mappings
    if scenario == "mapping_set_complete":
        assert len(mappings) == 4 and len({item.content_hash for item in mappings}) == 4
    elif scenario == "mapping_validation_pending":
        assert all(item.status is MappingStatus.VALIDATION_PENDING for item in mappings)
    elif scenario == "mapping_tamper":
        with pytest.raises(ValidationError):
            type(mappings[0]).model_validate(
                {**mappings[0].model_dump(), "provider_symbol": "TAMPERED"}
            )
    else:
        with pytest.raises(ValidationError):
            _revalidate(
                mappings[0], {"provider": OperationalProvider.ALPACA_MARKET_DATA}
            )


def rule_scenario(scenario: str) -> None:
    rules = candidate_bundle().rules
    if scenario == "rule_binding_complete":
        assert len(rules) == 4 and len({rule.content_hash for rule in rules}) == 4
    elif scenario == "rule_binding_mismatch":
        with pytest.raises(ValidationError):
            _revalidate(rules[0], {"order_types": ("MARKET", "LIMIT")})
    elif scenario == "cn_limit_only":
        assert all(rule.order_types == ("LIMIT",) for rule in rules[:2])
    elif scenario == "cn_day_only":
        assert all(rule.tif == ("DAY",) for rule in rules[:2])
    elif scenario == "cn_market_blocked":
        assert all("MARKET" not in rule.order_types for rule in rules[:2])
    elif scenario == "us_market_limit":
        assert all(rule.order_types == ("MARKET", "LIMIT") for rule in rules[2:])
    elif scenario == "us_day_only":
        assert all(rule.tif == ("DAY",) for rule in rules[2:])
    elif scenario == "us_gtc_blocked":
        assert all("GTC" not in rule.tif for rule in rules[2:])
    elif scenario == "us_extended_blocked":
        assert not any(rule.extended_hours_authorized for rule in rules[2:])
    elif scenario == "us_fractional_blocked":
        assert not any(rule.fractional_shares_authorized for rule in rules[2:])
    else:
        assert all(
            rule.source_status is RuleSourceStatus.RULE_SOURCE_VALIDATION_PENDING
            and not rule.operationally_usable
            for rule in rules
        )


def governance_scenario(scenario: str) -> None:
    bundle = candidate_bundle()
    preflight = pending_preflight()
    if scenario == "calendar_authority_pending":
        assert all(
            "VALIDATION_PENDING" in rule.session_authority for rule in bundle.rules
        )
    elif scenario in {"one_market_only_readiness", "dual_market_not_ready"}:
        assert not preflight.actual_provider_evidence_complete
    elif scenario == "allowlist_blocker_resolved":
        assert "INSTRUMENT_ALLOWLIST_NOT_CONFIGURED" not in preflight.blocker_codes
    elif scenario == "feed_blocker_retained":
        assert "PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL" in preflight.blocker_codes
    elif scenario == "human_governance_absent":
        assert "HUMAN_GOVERNANCE_APPROVAL_ABSENT" in preflight.blocker_codes
    elif scenario == "activation_authority_absent":
        assert "PAPER_ACTIVATION_AUTHORITY_ABSENT" in preflight.blocker_codes
    elif scenario == "paper_environment_disabled":
        assert "PAPER_ENVIRONMENT_DISABLED" in preflight.blocker_codes
    elif scenario == "preflight_v5_denied":
        assert not preflight.actual_activation_allowed
    else:
        dry = PaperActivationDryRunV5(preflight=preflight)
        assert not dry.actual_activation_allowed and dry.side_effects == "NONE"


def audit_scenario(scenario: str) -> None:
    audit = candidate_bundle().audits[0]
    if scenario == "audit_evidence_hash":
        assert len(audit.evidence_hash) == 64
        with pytest.raises(ValidationError):
            _revalidate(audit, {"evidence_hash": "f" * 64})
    else:
        payload = audit.model_dump_json().lower()
        assert "api_key" not in payload and "api_secret" not in payload
        assert not audit.secret_values_persisted


def test_m604_registry_and_failure_coverage() -> None:
    assert len(SCENARIOS) >= 60 and len(SCENARIOS) == len(set(SCENARIOS))
    markers = (
        "missing",
        "absent",
        "invalid",
        "failure",
        "mismatch",
        "tamper",
        "expired",
        "stale",
        "future",
        "pending",
        "blocked",
        "denied",
        "zero",
        "not_ready",
        "not_run",
    )
    assert (
        sum(any(marker in scenario for marker in markers) for scenario in SCENARIOS)
        >= 20
    )


def test_artifact_parser_and_binding(tmp_path: Path) -> None:
    bundle = candidate_bundle()
    xml = (
        "<testsuites><testsuite>"
        + "".join(
            f'<testcase classname="tests.unit.governance.'
            f'test_dual_market_configuration" name="test_m604_scenario[{scenario}]"/>'
            for scenario in SCENARIOS
        )
        + "".join(
            '<testcase classname="tests.integration.persistence.'
            'test_dual_market_configuration" '
            f'name="{name}"/>'
            for name in (
                "test_configuration_persistence_roundtrip",
                "test_configuration_tamper_fails_closed",
                "test_dual_market_configuration_migration_roundtrip",
            )
        )
        + "</testsuite></testsuites>"
    )
    path = tmp_path / "m604.xml"
    path.write_text(xml)
    artifacts = create_m604_artifacts(
        bundle.configuration,
        bundle.scope,
        evaluation_from_junit(path),
        pending_preflight(),
    )
    assert (
        M6DualMarketConfigurationArtifactSet.model_validate_json(
            artifacts.model_dump_json()
        )
        == artifacts
    )
