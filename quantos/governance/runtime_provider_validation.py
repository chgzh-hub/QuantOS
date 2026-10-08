"""M6-05 runtime configuration, evidence, and readiness authority models."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Literal, Self
from xml.etree import ElementTree

from pydantic import model_validator

from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.execution.paper_feed_models import FeedInstrument, FeedSealedModel
from quantos.governance.dual_market_configuration import (
    M6FormalPaperInstrumentScope,
    OperationalProviderValidationAudit,
    ProviderValidationOutcome,
)
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.providers.alpaca.adapter import AlpacaFeedClass
from quantos.providers.operational_models import (
    MappingStatus,
    OperationalMarket,
    OperationalProvider,
)

M604_HASHES = (
    "5982e1489c2dcc393bbc01b3448d29d5b663ab53316b5fbc66d320c529c5c713",
    "65127f10ffdb2618e8686342a6c4de4882f7979c66a591e9c54538d8290b8281",
    "848876526d2dd6e773b54f7f571f8fab574e1c934b6ea2e76c958301495e1b70",
    "b64216e826bde2c92891b9c14360964e171a80fc556124c7df11c50a997975e0",
)
STATE = "M6_RUNTIME_PROVIDER_CONFIGURATION_PENDING"
HANDOFF = "AWAITING_LOCAL_QMT_GATEWAY_AND_ALPACA_CREDENTIAL_CONFIGURATION"


class RuntimeValidationState(StrEnum):
    CONFIGURATION_PENDING = "CONFIGURATION_PENDING"
    ENDPOINT_CONFIGURED = "ENDPOINT_CONFIGURED"
    GATEWAY_REACHABLE = "GATEWAY_REACHABLE"
    PROVIDER_CONNECTED = "PROVIDER_CONNECTED"
    MARKET_DATA_VALIDATED = "MARKET_DATA_VALIDATED"
    OPERATIONAL_VALIDATED = "OPERATIONAL_VALIDATED"
    BLOCKED = "BLOCKED"


class EvidenceValidationState(StrEnum):
    PENDING = "PENDING"
    VALIDATED = "VALIDATED"
    CONFLICT = "CONFLICT"
    BLOCKED = "BLOCKED"


class RuntimeSmokeOutcome(StrEnum):
    NOT_RUN_CONFIGURATION_MISSING = "NOT_RUN_CONFIGURATION_MISSING"
    PASSED = "PASSED"
    FAILED = "FAILED"


class InstrumentReadinessState(StrEnum):
    PENDING = "PENDING"
    READY_FOR_ACTIVATION_REVIEW = "READY_FOR_ACTIVATION_REVIEW"
    BLOCKED = "BLOCKED"


class AllowlistValidationState(StrEnum):
    READY_FOR_VALIDATION = "READY_FOR_VALIDATION"
    VALIDATED_FOR_ACTIVATION_REVIEW = "VALIDATED_FOR_ACTIVATION_REVIEW"
    BLOCKED = "BLOCKED"


class RuleCategory(StrEnum):
    LOT_SIZE = "LOT_SIZE"
    TICK_SIZE = "TICK_SIZE"
    TRADING_SESSIONS = "TRADING_SESSIONS"
    PRICE_LIMIT = "PRICE_LIMIT"
    SUSPENSION = "SUSPENSION"
    ORDER_TYPE = "ORDER_TYPE"
    TIME_IN_FORCE = "TIME_IN_FORCE"
    EXTENDED_HOURS = "EXTENDED_HOURS"
    FRACTIONAL_SHARES = "FRACTIONAL_SHARES"


class M605ScenarioClass(StrEnum):
    CONTRACT = "CONTRACT"
    CONFIG_DISCOVERY = "CONFIG_DISCOVERY"
    REAL_PROVIDER_SMOKE = "REAL_PROVIDER_SMOKE"
    METADATA = "METADATA"
    RULE_EVIDENCE = "RULE_EVIDENCE"
    PERSISTENCE = "PERSISTENCE"
    GOVERNANCE = "GOVERNANCE"


class ProviderRuntimeConfigurationStatus(FeedSealedModel):
    provider: OperationalProvider
    configuration_present: bool
    configuration_valid_shape: bool
    credential_reference_present: bool
    endpoint_present: bool
    transport_security_present: bool
    validation_state: RuntimeValidationState
    credential_values_retained: Literal[False] = False
    network_calls: int = 0

    @model_validator(mode="after")
    def truthful_state(self) -> Self:
        complete = (
            self.configuration_present
            and self.configuration_valid_shape
            and self.credential_reference_present
            and self.endpoint_present
            and self.transport_security_present
        )
        if (
            not complete
            and self.validation_state
            is not RuntimeValidationState.CONFIGURATION_PENDING
        ):
            raise ValueError("M6_05_RUNTIME_STATUS_OVERCLAIM")
        if self.network_calls < 0:
            raise ValueError("M6_05_NETWORK_CALL_COUNT_INVALID")
        return self


class QmtGatewayRuntimeConfiguration(FeedSealedModel):
    version: NonEmptyStr
    gateway_endpoint_identity: Sha256Hex | None
    host_reference: Literal["ENV:QUANTOS_QMT_GATEWAY_HOST"] = (
        "ENV:QUANTOS_QMT_GATEWAY_HOST"
    )
    port_reference: Literal["ENV:QUANTOS_QMT_GATEWAY_PORT"] = (
        "ENV:QUANTOS_QMT_GATEWAY_PORT"
    )
    protocol_version: Literal["QMT_GATEWAY_PROTOCOL_V1"] = "QMT_GATEWAY_PROTOCOL_V1"
    gateway_identity_reference: Literal["ENV:QUANTOS_QMT_GATEWAY_ID"] = (
        "ENV:QUANTOS_QMT_GATEWAY_ID"
    )
    expected_provider_family_reference: Literal[
        "ENV:QUANTOS_QMT_EXPECTED_PROVIDER_FAMILY"
    ] = "ENV:QUANTOS_QMT_EXPECTED_PROVIDER_FAMILY"
    expected_boot_identity_policy: Literal["CHANGE_ON_GATEWAY_RESTART"] = (
        "CHANGE_ON_GATEWAY_RESTART"
    )
    transport_security_reference: Literal["ENV:QUANTOS_QMT_GATEWAY_SECURITY_MODE"] = (
        "ENV:QUANTOS_QMT_GATEWAY_SECURITY_MODE"
    )
    credential_reference: Literal["ENV:QUANTOS_QMT_GATEWAY_CREDENTIAL_REFERENCE"] = (
        "ENV:QUANTOS_QMT_GATEWAY_CREDENTIAL_REFERENCE"
    )
    heartbeat_policy: Literal["FRESH_MONOTONIC_IDENTITY_BOUND"] = (
        "FRESH_MONOTONIC_IDENTITY_BOUND"
    )
    reconnect_policy: Literal["REVALIDATE_IDENTITY_AND_SUBSCRIPTIONS"] = (
        "REVALIDATE_IDENTITY_AND_SUBSCRIPTIONS"
    )
    configuration_present: bool
    windows_gateway_only: Literal[True] = True
    trading_functions_enabled: Literal[False] = False
    secret_values_persisted: Literal[False] = False


class AlpacaMarketDataRuntimeConfiguration(FeedSealedModel):
    version: NonEmptyStr
    credential_references: tuple[
        Literal["ENV:QUANTOS_ALPACA_API_KEY", "ENV:QUANTOS_ALPACA_API_SECRET"], ...
    ] = ("ENV:QUANTOS_ALPACA_API_KEY", "ENV:QUANTOS_ALPACA_API_SECRET")
    market_data_endpoint_reference: Literal[
        "ENV:QUANTOS_ALPACA_MARKET_DATA_ENDPOINT"
    ] = "ENV:QUANTOS_ALPACA_MARKET_DATA_ENDPOINT"
    feed_reference: Literal["ENV:QUANTOS_ALPACA_FEED"] = "ENV:QUANTOS_ALPACA_FEED"
    requested_feed_capability: AlpacaFeedClass
    environment: Literal["PAPER_MARKET_DATA_READ_ONLY"] = "PAPER_MARKET_DATA_READ_ONLY"
    symbol_scope: tuple[Literal["SPY", "QQQ"], ...] = ("SPY", "QQQ")
    reconnect_policy: Literal["SECOND_REQUEST_REVALIDATES_IDENTITY"] = (
        "SECOND_REQUEST_REVALIDATES_IDENTITY"
    )
    configuration_present: bool
    trading_api_enabled: Literal[False] = False
    secret_values_persisted: Literal[False] = False


class QmtOperationalValidationEvidence(FeedSealedModel):
    runtime_configuration_hash: Sha256Hex
    gateway_identity_hash: Sha256Hex | None = None
    provider_family: NonEmptyStr
    validation_time: UtcDateTime
    instruments: tuple[FeedInstrument, ...]
    quote_or_bar_received: bool
    freshness_validated: bool
    sequence_validated: bool
    mappings_validated: bool
    rule_bindings_validated: bool
    result: RuntimeSmokeOutcome
    provider_calls: int
    trading_endpoint_calls: Literal[0] = 0
    secret_values_persisted: Literal[False] = False

    @model_validator(mode="after")
    def outcome_is_supported_by_evidence(self) -> Self:
        passed = (
            self.gateway_identity_hash is not None
            and self.provider_family in {"QMT", "MINIQMT", "XTDATA"}
            and bool(self.instruments)
            and self.quote_or_bar_received
            and self.freshness_validated
            and self.sequence_validated
            and self.mappings_validated
            and self.rule_bindings_validated
            and self.provider_calls > 0
        )
        if self.result is RuntimeSmokeOutcome.PASSED and not passed:
            raise ValueError("M6_05_QMT_SMOKE_EVIDENCE_INCOMPLETE")
        if self.result is RuntimeSmokeOutcome.NOT_RUN_CONFIGURATION_MISSING and (
            self.provider_calls != 0
            or self.gateway_identity_hash is not None
            or any(
                (
                    self.quote_or_bar_received,
                    self.freshness_validated,
                    self.sequence_validated,
                    self.mappings_validated,
                    self.rule_bindings_validated,
                )
            )
        ):
            raise ValueError("M6_05_QMT_NOT_RUN_EVIDENCE_INVALID")
        if self.provider_calls < 0:
            raise ValueError("M6_05_QMT_CALL_COUNT_INVALID")
        return self


class AlpacaOperationalValidationEvidence(FeedSealedModel):
    runtime_configuration_hash: Sha256Hex
    validation_time: UtcDateTime
    authentication_success: bool
    feed_capability: AlpacaFeedClass
    symbols_validated: tuple[Literal["SPY", "QQQ"], ...]
    quote_success: bool
    bar_success: bool
    freshness_validated: bool
    schema_validated: bool
    mappings_validated: bool
    result: RuntimeSmokeOutcome
    provider_calls: int
    trading_api_calls: Literal[0] = 0
    secret_values_persisted: Literal[False] = False

    @model_validator(mode="after")
    def outcome_is_supported_by_evidence(self) -> Self:
        passed = (
            self.authentication_success
            and self.feed_capability
            in {AlpacaFeedClass.IEX_LIMITED, AlpacaFeedClass.SIP_CONSOLIDATED}
            and set(self.symbols_validated) == {"SPY", "QQQ"}
            and self.quote_success
            and self.bar_success
            and self.freshness_validated
            and self.schema_validated
            and self.mappings_validated
            and self.provider_calls > 0
        )
        if self.result is RuntimeSmokeOutcome.PASSED and not passed:
            raise ValueError("M6_05_ALPACA_SMOKE_EVIDENCE_INCOMPLETE")
        if self.result is RuntimeSmokeOutcome.NOT_RUN_CONFIGURATION_MISSING and (
            self.provider_calls != 0
            or self.authentication_success
            or bool(self.symbols_validated)
            or any(
                (
                    self.quote_success,
                    self.bar_success,
                    self.freshness_validated,
                    self.schema_validated,
                    self.mappings_validated,
                )
            )
        ):
            raise ValueError("M6_05_ALPACA_NOT_RUN_EVIDENCE_INVALID")
        if self.provider_calls < 0:
            raise ValueError("M6_05_ALPACA_CALL_COUNT_INVALID")
        return self


class InstrumentMetadataValidationEvidence(FeedSealedModel):
    instrument: FeedInstrument
    provider: OperationalProvider
    source_identity: NonEmptyStr
    observed_metadata_hash: Sha256Hex | None = None
    validation_time: UtcDateTime
    validation_state: EvidenceValidationState
    canonical_symbol_validated: bool
    exchange_validated: bool
    asset_type_validated: bool
    currency_validated: bool
    provider_code_validated: bool
    instrument_master_present: bool
    instrument_master_mutated: Literal[False] = False

    @model_validator(mode="after")
    def validated_requires_complete_evidence(self) -> Self:
        checks = (
            self.observed_metadata_hash is not None,
            self.canonical_symbol_validated,
            self.exchange_validated,
            self.asset_type_validated,
            self.currency_validated,
            self.provider_code_validated,
            self.instrument_master_present,
        )
        if self.validation_state is EvidenceValidationState.VALIDATED and not all(
            checks
        ):
            raise ValueError("M6_05_METADATA_EVIDENCE_INCOMPLETE")
        return self


class MarketRuleSourceEvidence(FeedSealedModel):
    market: OperationalMarket
    exchange: NonEmptyStr
    instrument: FeedInstrument
    rule_categories: tuple[RuleCategory, ...]
    source_identity: NonEmptyStr
    effective_date: date | None = None
    recorded_date: date
    source_document_hash: Sha256Hex | None = None
    validation_state: EvidenceValidationState
    numeric_rule_facts_persisted: Literal[False] = False
    provider_is_rule_authority: Literal[False] = False

    @model_validator(mode="after")
    def validated_requires_source(self) -> Self:
        if self.validation_state is EvidenceValidationState.VALIDATED and (
            self.effective_date is None or self.source_document_hash is None
        ):
            raise ValueError("M6_05_RULE_SOURCE_EVIDENCE_INCOMPLETE")
        return self


class OperationalInstrumentReadiness(FeedSealedModel):
    instrument: FeedInstrument
    provider: OperationalProvider
    metadata_state: EvidenceValidationState
    mapping_state: MappingStatus
    market_data_state: EvidenceValidationState
    market_rule_state: EvidenceValidationState
    in_formal_scope: Literal[True] = True
    readiness: InstrumentReadinessState
    blockers: tuple[NonEmptyStr, ...]

    @model_validator(mode="after")
    def readiness_is_complete_only(self) -> Self:
        complete = (
            self.metadata_state is EvidenceValidationState.VALIDATED
            and self.mapping_state is MappingStatus.APPROVED_FOR_SCOPE_CONFIGURATION
            and self.market_data_state is EvidenceValidationState.VALIDATED
            and self.market_rule_state is EvidenceValidationState.VALIDATED
            and not self.blockers
        )
        if (
            self.readiness is InstrumentReadinessState.READY_FOR_ACTIVATION_REVIEW
        ) != complete:
            raise ValueError("M6_05_INSTRUMENT_READINESS_OVERCLAIM")
        return self


class FormalAllowlistValidation(FeedSealedModel):
    allowlist_hash: Sha256Hex
    formal_scope_hash: Sha256Hex
    state: AllowlistValidationState
    metadata_validated: bool
    mappings_validated: bool
    providers_validated: bool
    rules_validated: bool
    governance_approved: Literal[False] = False
    approved_to_trade: Literal[False] = False

    @model_validator(mode="after")
    def validation_requires_all_inputs(self) -> Self:
        complete = (
            self.metadata_validated
            and self.mappings_validated
            and self.providers_validated
            and self.rules_validated
        )
        if (
            self.state is AllowlistValidationState.VALIDATED_FOR_ACTIVATION_REVIEW
        ) != complete:
            raise ValueError("M6_05_ALLOWLIST_VALIDATION_OVERCLAIM")
        return self


class PaperActivationPreflightV6(FeedSealedModel):
    runtime_configuration_complete: bool
    real_provider_validation_complete: bool
    all_instruments_ready: bool
    rule_source_provenance_complete: bool
    formal_allowlist_validated: bool
    blocker_codes: tuple[NonEmptyStr, ...]
    paper_governance_approved: Literal[False] = False
    paper_activation_authorized: Literal[False] = False
    actual_activation_allowed: Literal[False] = False
    paper_enabled: Literal[False] = False
    live_enabled: Literal[False] = False


class PaperActivationDryRunV6(FeedSealedModel):
    preflight: PaperActivationPreflightV6
    actual_activation_allowed: Literal[False] = False
    side_effects: Literal["NONE"] = "NONE"


class M605RuntimeBundle(FeedSealedModel):
    m604_configuration_hash: Sha256Hex
    formal_scope: M6FormalPaperInstrumentScope
    qmt_status: ProviderRuntimeConfigurationStatus
    alpaca_status: ProviderRuntimeConfigurationStatus
    qmt_configuration: QmtGatewayRuntimeConfiguration
    alpaca_configuration: AlpacaMarketDataRuntimeConfiguration
    qmt_evidence: QmtOperationalValidationEvidence
    alpaca_evidence: AlpacaOperationalValidationEvidence
    metadata_evidence: tuple[InstrumentMetadataValidationEvidence, ...]
    rule_evidence: tuple[MarketRuleSourceEvidence, ...]
    instrument_readiness: tuple[OperationalInstrumentReadiness, ...]
    allowlist_validation: FormalAllowlistValidation
    preflight: PaperActivationPreflightV6
    dry_run: PaperActivationDryRunV6
    provider_audits: tuple[OperationalProviderValidationAudit, ...]

    @model_validator(mode="after")
    def complete_scope(self) -> Self:
        if len(self.metadata_evidence) != 4 or len(self.rule_evidence) != 4:
            raise ValueError("M6_05_INSTRUMENT_EVIDENCE_SET_INCOMPLETE")
        if len(self.instrument_readiness) != 4 or len(self.provider_audits) != 2:
            raise ValueError("M6_05_RUNTIME_EVIDENCE_SET_INCOMPLETE")
        if any(
            audit.outcome is not ProviderValidationOutcome.NOT_RUN_CONFIGURATION_MISSING
            for audit in self.provider_audits
        ):
            raise ValueError("M6_05_UNEXPECTED_PROVIDER_AUDIT_OUTCOME")
        return self


SCENARIOS = (
    "discovery_all_absent",
    "discovery_invalid_qmt_port",
    "discovery_invalid_qmt_identity",
    "discovery_invalid_qmt_security",
    "discovery_invalid_qmt_reference",
    "discovery_invalid_qmt_family",
    "discovery_invalid_alpaca_feed",
    "discovery_invalid_alpaca_endpoint",
    "discovery_secret_not_retained",
    "qmt_status_pending",
    "qmt_endpoint_absent",
    "qmt_endpoint_unreachable",
    "qmt_identity_mismatch",
    "qmt_stale_heartbeat",
    "qmt_provider_disconnected",
    "qmt_quote_stale",
    "qmt_mapping_mismatch",
    "qmt_smoke_not_run",
    "qmt_provider_calls_zero",
    "qmt_trading_calls_zero",
    "alpaca_status_pending",
    "alpaca_key_absent",
    "alpaca_secret_absent",
    "alpaca_feed_absent",
    "alpaca_endpoint_absent",
    "alpaca_auth_reject",
    "alpaca_feed_mismatch",
    "alpaca_stale_quote",
    "alpaca_spy_failure",
    "alpaca_qqq_failure",
    "alpaca_smoke_not_run",
    "alpaca_provider_calls_zero",
    "alpaca_trading_calls_zero",
    "mapping_510300_pending",
    "mapping_159915_pending",
    "mapping_spy_pending",
    "mapping_qqq_pending",
    "mapping_conflict",
    "mapping_requires_provider_evidence",
    "metadata_510300_pending",
    "metadata_159915_pending",
    "metadata_spy_pending",
    "metadata_qqq_pending",
    "metadata_conflict",
    "metadata_no_master_mutation",
    "rule_510300_pending",
    "rule_159915_pending",
    "rule_spy_pending",
    "rule_qqq_pending",
    "rule_missing_evidence",
    "rule_invalid_evidence",
    "rule_no_unsourced_numeric",
    "provider_not_rule_authority",
    "instrument_510300_pending",
    "instrument_159915_pending",
    "instrument_spy_pending",
    "instrument_qqq_pending",
    "allowlist_partial",
    "allowlist_not_validated",
    "one_market_only_readiness",
    "dual_market_not_ready",
    "preflight_v6_denied",
    "dry_run_v6_denied",
    "human_governance_absent",
    "activation_authority_absent",
    "paper_disabled",
    "live_disabled",
    "provider_audit_persistence",
    "provider_audit_failure",
    "migration_none",
    "secret_scan_fail_fixture",
    "research_access_zero",
    "future_2027_access_zero",
)


class M605ScenarioEvidence(FeedSealedModel):
    scenario_id: NonEmptyStr
    classification: M605ScenarioClass
    test_node: NonEmptyStr
    outcome: Literal["passed"] = "passed"


class M605Artifact(FeedSealedModel):
    m604_hashes: tuple[str, ...] = M604_HASHES
    paper_governance_approved: Literal[False] = False
    paper_activation_authorized: Literal[False] = False
    paper_enabled: Literal[False] = False
    live_enabled: Literal[False] = False

    @model_validator(mode="after")
    def authority(self) -> Self:
        if self.m604_hashes != M604_HASHES:
            raise ValueError("M6-04 authority mismatch")
        return self


class M6RuntimeProviderValidationArchitecture(M605Artifact):
    runtime_bundle_hash: Sha256Hex
    qmt_configuration_hash: Sha256Hex
    alpaca_configuration_hash: Sha256Hex
    qmt_status_hash: Sha256Hex
    alpaca_status_hash: Sha256Hex
    qmt_evidence_hash: Sha256Hex
    alpaca_evidence_hash: Sha256Hex
    secret_boundary: Literal["RUNTIME_ONLY_NEVER_PERSIST"] = (
        "RUNTIME_ONLY_NEVER_PERSIST"
    )
    qmt_state: Literal["CONFIGURATION_PENDING"] = "CONFIGURATION_PENDING"
    alpaca_state: Literal["CONFIGURATION_PENDING"] = "CONFIGURATION_PENDING"


class M6FormalInstrumentValidationDecision(M605Artifact):
    formal_scope_hash: Sha256Hex
    allowlist_validation_hash: Sha256Hex
    metadata_evidence_hashes: tuple[Sha256Hex, ...]
    rule_evidence_hashes: tuple[Sha256Hex, ...]
    instrument_readiness_hashes: tuple[Sha256Hex, ...]
    formal_instruments: tuple[Literal["510300", "159915", "SPY", "QQQ"], ...] = (
        "510300",
        "159915",
        "SPY",
        "QQQ",
    )
    validated_for_activation_review: Literal[False] = False


class M6RuntimeProviderValidationEvaluation(M605Artifact):
    scenarios: tuple[M605ScenarioEvidence, ...]
    integration_nodes: tuple[NonEmptyStr, ...]
    qmt_real_smoke: Literal["NOT_RUN_CONFIGURATION_MISSING"] = (
        "NOT_RUN_CONFIGURATION_MISSING"
    )
    alpaca_real_smoke: Literal["NOT_RUN_CONFIGURATION_MISSING"] = (
        "NOT_RUN_CONFIGURATION_MISSING"
    )
    provider_calls: Literal[0] = 0
    trading_endpoint_calls: Literal[0] = 0
    evidence_hash: Sha256Hex

    @model_validator(mode="after")
    def evidence(self) -> Self:
        if tuple(item.scenario_id for item in self.scenarios) != SCENARIOS:
            raise ValueError("M6-05 scenario evidence incomplete")
        if len(self.integration_nodes) < 2:
            raise ValueError("M6-05 integration evidence incomplete")
        expected = portfolio_semantic_hash(
            {
                "scenarios": [item.model_dump(mode="json") for item in self.scenarios],
                "integration_nodes": self.integration_nodes,
                "qmt_real_smoke": self.qmt_real_smoke,
                "alpaca_real_smoke": self.alpaca_real_smoke,
            }
        )
        if self.evidence_hash != expected:
            raise ValueError("M6-05 evaluation evidence mismatch")
        return self


class M6ProviderValidationRemediationRegistry(M605Artifact):
    architecture_hash: Sha256Hex
    instrument_decision_hash: Sha256Hex
    evaluation_hash: Sha256Hex
    remaining_blockers: tuple[NonEmptyStr, ...]
    state: Literal["M6_RUNTIME_PROVIDER_CONFIGURATION_PENDING"] = (
        "M6_RUNTIME_PROVIDER_CONFIGURATION_PENDING"
    )
    handoff: Literal[
        "AWAITING_LOCAL_QMT_GATEWAY_AND_ALPACA_CREDENTIAL_CONFIGURATION"
    ] = "AWAITING_LOCAL_QMT_GATEWAY_AND_ALPACA_CREDENTIAL_CONFIGURATION"


class M605ArtifactSet(FeedSealedModel):
    architecture: M6RuntimeProviderValidationArchitecture
    instrument_decision: M6FormalInstrumentValidationDecision
    evaluation: M6RuntimeProviderValidationEvaluation
    registry: M6ProviderValidationRemediationRegistry

    @model_validator(mode="after")
    def bindings(self) -> Self:
        if (
            self.registry.architecture_hash != self.architecture.content_hash
            or self.registry.instrument_decision_hash
            != self.instrument_decision.content_hash
            or self.registry.evaluation_hash != self.evaluation.content_hash
        ):
            raise ValueError("M6-05 artifact binding mismatch")
        return self


def _classification(scenario: str) -> M605ScenarioClass:
    if scenario.startswith("discovery_"):
        return M605ScenarioClass.CONFIG_DISCOVERY
    if scenario.startswith(("qmt_", "alpaca_")):
        return M605ScenarioClass.REAL_PROVIDER_SMOKE
    if scenario.startswith("metadata_"):
        return M605ScenarioClass.METADATA
    if scenario.startswith("rule_") or scenario == "provider_not_rule_authority":
        return M605ScenarioClass.RULE_EVIDENCE
    if scenario.startswith("provider_audit_") or scenario == "migration_none":
        return M605ScenarioClass.PERSISTENCE
    if scenario.startswith(
        (
            "allowlist_",
            "one_market_",
            "dual_market_",
            "preflight_",
            "dry_run_",
            "human_",
            "activation_",
            "paper_",
            "live_",
        )
    ):
        return M605ScenarioClass.GOVERNANCE
    return M605ScenarioClass.CONTRACT


def evaluation_from_junit(path: Path) -> M6RuntimeProviderValidationEvaluation:
    root = ElementTree.parse(path).getroot()
    cases = list(root.iter("testcase"))
    if not cases or any(
        case.find(tag) is not None
        for case in cases
        for tag in ("failure", "error", "skipped")
    ):
        raise ValueError("M6-05 test evidence did not pass completely")
    evidence: list[M605ScenarioEvidence] = []
    for scenario in SCENARIOS:
        name = f"test_m605_scenario[{scenario}]"
        matches = [
            case
            for case in cases
            if case.get("name") == name
            and case.get("classname", "").endswith("test_runtime_provider_validation")
        ]
        if len(matches) != 1:
            raise ValueError("M6-05 scenario result missing or duplicate")
        evidence.append(
            M605ScenarioEvidence(
                scenario_id=scenario,
                classification=_classification(scenario),
                test_node=f"{matches[0].get('classname')}.{name}",
            )
        )
    integration = tuple(
        sorted(
            f"{case.get('classname')}.{case.get('name')}"
            for case in cases
            if "integration.persistence.test_runtime_provider_validation"
            in case.get("classname", "")
        )
    )
    evidence_hash = portfolio_semantic_hash(
        {
            "scenarios": [item.model_dump(mode="json") for item in evidence],
            "integration_nodes": integration,
            "qmt_real_smoke": "NOT_RUN_CONFIGURATION_MISSING",
            "alpaca_real_smoke": "NOT_RUN_CONFIGURATION_MISSING",
        }
    )
    return M6RuntimeProviderValidationEvaluation(
        scenarios=tuple(evidence),
        integration_nodes=integration,
        evidence_hash=evidence_hash,
    )


def create_m605_artifacts(
    bundle: M605RuntimeBundle,
    evaluation: M6RuntimeProviderValidationEvaluation,
) -> M605ArtifactSet:
    architecture = M6RuntimeProviderValidationArchitecture(
        runtime_bundle_hash=bundle.content_hash,
        qmt_configuration_hash=bundle.qmt_configuration.content_hash,
        alpaca_configuration_hash=bundle.alpaca_configuration.content_hash,
        qmt_status_hash=bundle.qmt_status.content_hash,
        alpaca_status_hash=bundle.alpaca_status.content_hash,
        qmt_evidence_hash=bundle.qmt_evidence.content_hash,
        alpaca_evidence_hash=bundle.alpaca_evidence.content_hash,
    )
    decision = M6FormalInstrumentValidationDecision(
        formal_scope_hash=bundle.formal_scope.content_hash,
        allowlist_validation_hash=bundle.allowlist_validation.content_hash,
        metadata_evidence_hashes=tuple(
            item.content_hash for item in bundle.metadata_evidence
        ),
        rule_evidence_hashes=tuple(item.content_hash for item in bundle.rule_evidence),
        instrument_readiness_hashes=tuple(
            item.content_hash for item in bundle.instrument_readiness
        ),
    )
    return M605ArtifactSet(
        architecture=architecture,
        instrument_decision=decision,
        evaluation=evaluation,
        registry=M6ProviderValidationRemediationRegistry(
            architecture_hash=architecture.content_hash,
            instrument_decision_hash=decision.content_hash,
            evaluation_hash=evaluation.content_hash,
            remaining_blockers=bundle.preflight.blocker_codes,
        ),
    )
