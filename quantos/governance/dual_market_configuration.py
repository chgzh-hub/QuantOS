"""M6-04 formal candidate scope and non-secret operational configuration authority."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Literal, Self
from uuid import UUID, uuid4
from xml.etree import ElementTree

from pydantic import Field, model_validator
from pydantic_core import to_jsonable_python

from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.execution.paper_feed_models import FeedInstrument, FeedSealedModel
from quantos.governance.paper_feed_scope import BLOCKERS as M602_BLOCKERS
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.providers.alpaca.adapter import AlpacaFeedClass
from quantos.providers.operational_models import OperationalMarket, OperationalProvider

M603_HASHES = (
    "f80ec4c9102747bfef987e5b8a3475b4f62aec62c50bd2127b4f6b84d18d7236",
    "fbd5302b19da0ac53ec24b7af05934847953b6771c0e3d87742404e3afb6815a",
    "7032d0d0349d18a1e6bea3370edda1488a7411b6da69e4bf3e3f7e6bf0999269",
    "2e87fa186e95f001143ed7aedcc6a6abb992ae668d65febd4f3a90029b2f22ce",
)
STATE = "M6_DUAL_MARKET_OPERATIONAL_SCOPE_CONFIGURED_PROVIDER_VALIDATION_PENDING"
HANDOFF = "AWAITING_QMT_AND_ALPACA_RUNTIME_CONFIGURATION"


class OperationalConfigurationState(StrEnum):
    DRAFT = "DRAFT"
    CONFIGURATION_PENDING = "CONFIGURATION_PENDING"
    VALIDATION_PENDING = "VALIDATION_PENDING"
    OPERATIONAL_VALIDATED = "OPERATIONAL_VALIDATED"
    BLOCKED = "BLOCKED"
    REVOKED = "REVOKED"


class ProviderValidationStage(StrEnum):
    CONTRACT_READY = "CONTRACT_READY"
    CONFIGURATION_PENDING = "CONFIGURATION_PENDING"
    GATEWAY_REACHABLE = "GATEWAY_REACHABLE"
    PROVIDER_CONNECTED = "PROVIDER_CONNECTED"
    MARKET_DATA_VALIDATED = "MARKET_DATA_VALIDATED"
    OPERATIONAL_VALIDATED = "OPERATIONAL_VALIDATED"


class CanonicalIdentityStatus(StrEnum):
    METADATA_VALIDATION_PENDING = "METADATA_VALIDATION_PENDING"
    METADATA_MATCH_PROVENANCE_PENDING = "METADATA_MATCH_PROVENANCE_PENDING"
    VALIDATED = "VALIDATED"
    BLOCKED = "BLOCKED"


class RuleSourceStatus(StrEnum):
    RULE_SOURCE_VALIDATION_PENDING = "RULE_SOURCE_VALIDATION_PENDING"
    VALIDATED = "VALIDATED"
    BLOCKED = "BLOCKED"


class FormalScopeStatus(StrEnum):
    READY_FOR_VALIDATION = "READY_FOR_VALIDATION"
    OPERATIONALLY_APPROVED = "OPERATIONALLY_APPROVED"
    REVOKED = "REVOKED"


class ProviderValidationType(StrEnum):
    DISCOVERY_ONLY = "DISCOVERY_ONLY"
    REAL_PROVIDER_SMOKE = "REAL_PROVIDER_SMOKE"


class ProviderValidationOutcome(StrEnum):
    NOT_RUN_CONFIGURATION_MISSING = "NOT_RUN_CONFIGURATION_MISSING"
    PASSED = "PASSED"
    FAILED = "FAILED"


class ScenarioClassification(StrEnum):
    CONFIGURATION_TEST = "CONFIGURATION_TEST"
    CONTRACT_TEST = "CONTRACT_TEST"
    REAL_PROVIDER_SMOKE = "REAL_PROVIDER_SMOKE"
    PERSISTENCE = "PERSISTENCE"
    GOVERNANCE = "GOVERNANCE"


class CanonicalInstrumentCandidate(FeedSealedModel):
    instrument: FeedInstrument
    name: NonEmptyStr
    asset_type: Literal["ETF"] = "ETF"
    currency: Literal["CNY", "USD"]
    identity_status: CanonicalIdentityStatus
    metadata_source_reference: NonEmptyStr
    core_instrument_reused: bool


class CandidateMarketRuleAuthority(FeedSealedModel):
    instrument: FeedInstrument
    market: OperationalMarket
    instrument_type: Literal["ETF"] = "ETF"
    source_status: RuleSourceStatus
    source_reference: NonEmptyStr
    order_types: tuple[Literal["MARKET", "LIMIT"], ...]
    tif: tuple[Literal["DAY"], ...] = ("DAY",)
    lot_size: str | None = None
    tick_size: str | None = None
    session_authority: NonEmptyStr
    price_limit_authority: NonEmptyStr | None = None
    extended_hours_authorized: Literal[False] = False
    fractional_shares_authorized: Literal[False] = False
    automated_close_positions: Literal[False] = False
    operationally_usable: bool

    @model_validator(mode="after")
    def source_controls_usability(self) -> Self:
        if self.operationally_usable != (
            self.source_status is RuleSourceStatus.VALIDATED
        ):
            raise ValueError("M6_04_RULE_SOURCE_STATE_INVALID")
        if self.market is OperationalMarket.CN:
            if self.order_types != ("LIMIT",) or self.price_limit_authority is None:
                raise ValueError("M6_04_CN_RULE_SCOPE_INVALID")
        elif self.order_types != ("MARKET", "LIMIT"):
            raise ValueError("M6_04_US_RULE_SCOPE_INVALID")
        return self


class FormalScopeEntry(FeedSealedModel):
    canonical_instrument: CanonicalInstrumentCandidate
    market: OperationalMarket
    provider: OperationalProvider
    provider_symbol: NonEmptyStr
    mapping_hash: Sha256Hex
    rule_authority_hash: Sha256Hex
    order_types: tuple[Literal["MARKET", "LIMIT"], ...]
    tif: tuple[Literal["DAY"], ...] = ("DAY",)
    extended_hours_authorized: Literal[False] = False
    fractional_shares_authorized: Literal[False] = False
    automated_close_positions: Literal[False] = False

    @model_validator(mode="after")
    def market_boundary(self) -> Self:
        expected_provider = {
            OperationalMarket.CN: OperationalProvider.QMT_GATEWAY,
            OperationalMarket.US: OperationalProvider.ALPACA_MARKET_DATA,
        }[self.market]
        expected_orders = {
            OperationalMarket.CN: ("LIMIT",),
            OperationalMarket.US: ("MARKET", "LIMIT"),
        }[self.market]
        if (
            self.provider is not expected_provider
            or self.order_types != expected_orders
        ):
            raise ValueError("M6_04_FORMAL_SCOPE_MARKET_BOUNDARY_INVALID")
        return self


class M6FormalPaperInstrumentScope(FeedSealedModel):
    scope_id: UUID = Field(default_factory=uuid4)
    version: NonEmptyStr
    base_allowlist_hash: Sha256Hex
    status: FormalScopeStatus
    entries: tuple[FormalScopeEntry, ...]
    effective_from: UtcDateTime
    expires_at: UtcDateTime | None = None
    operator_reference: NonEmptyStr
    test_only: Literal[False] = False
    governance_approved: Literal[False] = False
    operationally_approved: Literal[False] = False

    @model_validator(mode="after")
    def complete_scope(self) -> Self:
        identities = [
            item.canonical_instrument.instrument.instrument_id for item in self.entries
        ]
        if len(identities) != len(set(identities)):
            raise ValueError("M6_04_FORMAL_SCOPE_IDENTITY_CONFLICT")
        if self.expires_at is not None and self.expires_at <= self.effective_from:
            raise ValueError("M6_04_FORMAL_SCOPE_WINDOW_INVALID")
        symbols = {
            (item.market.value, item.canonical_instrument.instrument.symbol)
            for item in self.entries
        }
        required = {("CN", "510300"), ("CN", "159915"), ("US", "SPY"), ("US", "QQQ")}
        if symbols != required:
            raise ValueError("M6_04_FORMAL_SCOPE_MEMBERSHIP_INVALID")
        return self


class SanitizedProviderConfiguration(FeedSealedModel):
    provider: OperationalProvider
    stage: ProviderValidationStage
    configured: bool
    sanitized_configuration_identity: NonEmptyStr
    feed_capability: NonEmptyStr
    credential_values_persisted: Literal[False] = False
    trading_endpoint_enabled: Literal[False] = False

    @model_validator(mode="after")
    def stage_is_truthful(self) -> Self:
        if (
            not self.configured
            and self.stage is not ProviderValidationStage.CONFIGURATION_PENDING
        ):
            raise ValueError("M6_04_PROVIDER_STAGE_INVALID")
        return self


class DualMarketOperationalConfiguration(FeedSealedModel):
    configuration_id: UUID = Field(default_factory=uuid4)
    version: NonEmptyStr
    cn_provider: SanitizedProviderConfiguration
    us_provider: SanitizedProviderConfiguration
    qmt_gateway_endpoint_identity: NonEmptyStr | None = None
    alpaca_feed_capability: AlpacaFeedClass
    instrument_scope_hash: Sha256Hex
    durable_allowlist_hash: Sha256Hex
    provider_mapping_hashes: tuple[Sha256Hex, ...]
    cn_rule_authority_hashes: tuple[Sha256Hex, ...]
    us_rule_authority_hashes: tuple[Sha256Hex, ...]
    effective_from: UtcDateTime
    expires_at: UtcDateTime | None = None
    state: OperationalConfigurationState
    secret_values_persisted: Literal[False] = False
    trading_active: Literal[False] = False

    @model_validator(mode="after")
    def configuration_consistency(self) -> Self:
        if self.cn_provider.provider is not OperationalProvider.QMT_GATEWAY:
            raise ValueError("M6_04_CN_PROVIDER_INVALID")
        if self.us_provider.provider is not OperationalProvider.ALPACA_MARKET_DATA:
            raise ValueError("M6_04_US_PROVIDER_INVALID")
        if len(self.provider_mapping_hashes) != 4:
            raise ValueError("M6_04_MAPPING_SET_INCOMPLETE")
        if (
            len(self.cn_rule_authority_hashes) != 2
            or len(self.us_rule_authority_hashes) != 2
        ):
            raise ValueError("M6_04_RULE_SET_INCOMPLETE")
        if self.expires_at is not None and self.expires_at <= self.effective_from:
            raise ValueError("M6_04_CONFIGURATION_WINDOW_INVALID")
        if self.state is OperationalConfigurationState.OPERATIONAL_VALIDATED and not (
            self.cn_provider.stage is ProviderValidationStage.OPERATIONAL_VALIDATED
            and self.us_provider.stage is ProviderValidationStage.OPERATIONAL_VALIDATED
        ):
            raise ValueError("M6_04_OPERATIONAL_STATE_UNSUPPORTED")
        return self


class OperationalProviderValidationAudit(FeedSealedModel):
    audit_id: UUID = Field(default_factory=uuid4)
    configuration_hash: Sha256Hex
    provider: OperationalProvider
    validation_type: ProviderValidationType
    sanitized_configuration_identity: NonEmptyStr
    instruments: tuple[FeedInstrument, ...]
    started_at: UtcDateTime
    completed_at: UtcDateTime
    capability: NonEmptyStr
    outcome: ProviderValidationOutcome
    evidence_hash: Sha256Hex
    provider_call_count: int
    trading_endpoint_call_count: Literal[0] = 0
    secret_values_persisted: Literal[False] = False

    @model_validator(mode="after")
    def evidence_is_consistent(self) -> Self:
        if self.completed_at < self.started_at:
            raise ValueError("M6_04_VALIDATION_TIME_INVALID")
        if (
            self.outcome is ProviderValidationOutcome.NOT_RUN_CONFIGURATION_MISSING
            and self.provider_call_count != 0
        ):
            raise ValueError("M6_04_NOT_RUN_PROVIDER_CALL_INVALID")
        expected = portfolio_semantic_hash(
            self.model_dump(mode="json", exclude={"content_hash", "evidence_hash"})
        )
        if self.evidence_hash != expected:
            raise ValueError("M6_04_VALIDATION_EVIDENCE_HASH_MISMATCH")
        return self


def make_validation_audit(
    *,
    configuration_hash: str,
    provider: OperationalProvider,
    instruments: tuple[FeedInstrument, ...],
    timestamp: datetime,
    capability: str,
    outcome: ProviderValidationOutcome,
    provider_call_count: int,
    audit_id: UUID,
) -> OperationalProviderValidationAudit:
    values = {
        "audit_id": audit_id,
        "configuration_hash": configuration_hash,
        "provider": provider,
        "validation_type": (
            ProviderValidationType.DISCOVERY_ONLY
            if outcome is ProviderValidationOutcome.NOT_RUN_CONFIGURATION_MISSING
            else ProviderValidationType.REAL_PROVIDER_SMOKE
        ),
        "sanitized_configuration_identity": "NOT_CONFIGURED"
        if provider_call_count == 0
        else "RUNTIME_CONFIGURATION_PRESENT",
        "instruments": instruments,
        "started_at": timestamp,
        "completed_at": timestamp,
        "capability": capability,
        "outcome": outcome,
        "provider_call_count": provider_call_count,
        "trading_endpoint_call_count": 0,
        "secret_values_persisted": False,
    }
    evidence_hash = portfolio_semantic_hash(to_jsonable_python(values))
    return OperationalProviderValidationAudit.model_validate(
        {**values, "evidence_hash": evidence_hash}
    )


class PaperActivationPreflightV5(FeedSealedModel):
    configuration_hash: Sha256Hex
    formal_scope_hash: Sha256Hex
    formal_scope_configured: bool
    mapping_integrity_valid: bool
    rule_bindings_complete: bool
    rule_sources_validated: bool
    qmt_operational_validated: bool
    alpaca_operational_validated: bool
    actual_provider_evidence_complete: bool
    blocker_codes: tuple[NonEmptyStr, ...]
    paper_governance_approved: Literal[False] = False
    paper_activation_authorized: Literal[False] = False
    actual_activation_allowed: Literal[False] = False
    paper_enabled: Literal[False] = False
    live_enabled: Literal[False] = False

    @classmethod
    def evaluate(
        cls,
        *,
        configuration: DualMarketOperationalConfiguration,
        scope: M6FormalPaperInstrumentScope,
        mapping_integrity_valid: bool,
        rule_bindings_complete: bool,
        rule_sources_validated: bool,
        qmt_operational_validated: bool,
        alpaca_operational_validated: bool,
    ) -> Self:
        formal = (
            scope.status is FormalScopeStatus.READY_FOR_VALIDATION
            and not scope.test_only
        )
        blockers = list(M602_BLOCKERS)
        if formal and mapping_integrity_valid and rule_bindings_complete:
            blockers.remove("INSTRUMENT_ALLOWLIST_NOT_CONFIGURED")
        if qmt_operational_validated and alpaca_operational_validated:
            blockers.remove("PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL")
        if not qmt_operational_validated:
            blockers.append("QMT_CONFIGURATION_OR_VALIDATION_PENDING")
        if not alpaca_operational_validated:
            blockers.append("ALPACA_CONFIGURATION_OR_VALIDATION_PENDING")
        if not rule_sources_validated:
            blockers.append("MARKET_RULE_SOURCE_VALIDATION_PENDING")
        if any(
            entry.canonical_instrument.identity_status
            is not CanonicalIdentityStatus.VALIDATED
            for entry in scope.entries
        ):
            blockers.append("CANONICAL_INSTRUMENT_VALIDATION_PENDING")
        return cls(
            configuration_hash=configuration.content_hash,
            formal_scope_hash=scope.content_hash,
            formal_scope_configured=formal,
            mapping_integrity_valid=mapping_integrity_valid,
            rule_bindings_complete=rule_bindings_complete,
            rule_sources_validated=rule_sources_validated,
            qmt_operational_validated=qmt_operational_validated,
            alpaca_operational_validated=alpaca_operational_validated,
            actual_provider_evidence_complete=qmt_operational_validated
            and alpaca_operational_validated,
            blocker_codes=tuple(blockers),
        )


class PaperActivationDryRunV5(FeedSealedModel):
    preflight: PaperActivationPreflightV5
    actual_activation_allowed: Literal[False] = False
    side_effects: Literal["NONE"] = "NONE"


SCENARIOS = (
    "discovery_all_absent",
    "discovery_invalid_port",
    "discovery_invalid_gateway_id",
    "discovery_invalid_feed",
    "discovery_invalid_security",
    "discovery_secret_not_retained",
    "configuration_states",
    "configuration_no_trading_active",
    "configuration_expired",
    "configuration_hash_tamper",
    "qmt_configuration_pending",
    "alpaca_configuration_pending",
    "qmt_endpoint_missing",
    "qmt_heartbeat_stale",
    "qmt_wrong_gateway_identity",
    "qmt_subscription_failure",
    "qmt_mapping_mismatch",
    "qmt_future_data",
    "qmt_stale_data",
    "alpaca_key_absent",
    "alpaca_secret_absent",
    "alpaca_auth_failure",
    "alpaca_feed_capability_mismatch",
    "alpaca_spy_missing",
    "alpaca_qqq_missing",
    "trading_endpoint_zero",
    "provider_symbol_mismatch",
    "provider_smoke_not_run",
    "cn_510300_identity",
    "cn_159915_identity",
    "us_spy_identity",
    "us_qqq_identity",
    "cn_metadata_pending",
    "us_provenance_pending",
    "formal_scope_membership",
    "formal_scope_not_test",
    "formal_scope_not_governance",
    "formal_scope_not_operational",
    "formal_scope_tamper",
    "formal_scope_expired",
    "formal_scope_duplicate_identity",
    "mapping_set_complete",
    "mapping_validation_pending",
    "mapping_tamper",
    "mapping_provider_mismatch",
    "rule_binding_complete",
    "rule_binding_mismatch",
    "cn_limit_only",
    "cn_day_only",
    "cn_market_blocked",
    "us_market_limit",
    "us_day_only",
    "us_gtc_blocked",
    "us_extended_blocked",
    "us_fractional_blocked",
    "rule_source_pending",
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
    "audit_evidence_hash",
    "audit_secret_zero",
    "persistence_configuration",
    "persistence_audit",
    "migration_roundtrip",
    "research_access_zero",
    "future_2027_access_zero",
    "paper_activation_zero",
    "live_activation_zero",
)


class M604ScenarioEvidence(FeedSealedModel):
    scenario_id: NonEmptyStr
    classification: ScenarioClassification
    test_node: NonEmptyStr
    outcome: Literal["passed"] = "passed"


class M604Artifact(FeedSealedModel):
    m603_hashes: tuple[str, ...] = M603_HASHES
    paper_governance_approved: Literal[False] = False
    paper_activation_authorized: Literal[False] = False
    paper_enabled: Literal[False] = False
    live_enabled: Literal[False] = False

    @model_validator(mode="after")
    def authority(self) -> Self:
        if self.m603_hashes != M603_HASHES:
            raise ValueError("M6-03 authority mismatch")
        return self


class M6DualMarketOperationalConfigurationArchitecture(M604Artifact):
    configuration_hash: Sha256Hex
    formal_scope_hash: Sha256Hex
    secret_boundary: Literal["RUNTIME_ONLY_NEVER_PERSIST"] = (
        "RUNTIME_ONLY_NEVER_PERSIST"
    )
    qmt_state: Literal["CONFIGURATION_PENDING"] = "CONFIGURATION_PENDING"
    alpaca_state: Literal["CONFIGURATION_PENDING"] = "CONFIGURATION_PENDING"


class M6DualMarketFormalScopeDecision(M604Artifact):
    scope_hash: Sha256Hex
    allowlist_hash: Sha256Hex
    cn_symbols: tuple[Literal["510300", "159915"], ...] = ("510300", "159915")
    us_symbols: tuple[Literal["SPY", "QQQ"], ...] = ("SPY", "QQQ")
    cn_order_types: tuple[Literal["LIMIT"], ...] = ("LIMIT",)
    us_order_types: tuple[Literal["MARKET", "LIMIT"], ...] = ("MARKET", "LIMIT")
    tif: tuple[Literal["DAY"], ...] = ("DAY",)
    test_only: Literal[False] = False
    governance_approved: Literal[False] = False


class M6DualMarketOperationalValidationEvaluation(M604Artifact):
    scenarios: tuple[M604ScenarioEvidence, ...]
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
            raise ValueError("M6-04 scenario evidence incomplete")
        if len(self.integration_nodes) < 3 or not any(
            "migration" in item for item in self.integration_nodes
        ):
            raise ValueError("M6-04 integration evidence incomplete")
        expected = portfolio_semantic_hash(
            {
                "scenarios": [item.model_dump(mode="json") for item in self.scenarios],
                "integration_nodes": self.integration_nodes,
                "qmt_real_smoke": self.qmt_real_smoke,
                "alpaca_real_smoke": self.alpaca_real_smoke,
            }
        )
        if self.evidence_hash != expected:
            raise ValueError("M6-04 evaluation evidence mismatch")
        return self


class M6DualMarketConfigurationRemediationRegistry(M604Artifact):
    architecture_hash: Sha256Hex
    scope_decision_hash: Sha256Hex
    evaluation_hash: Sha256Hex
    feed_blocker: Literal["PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL"] = (
        "PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL"
    )
    allowlist_blocker: Literal["RESOLVED_FORMAL_CANDIDATE_CONFIGURED"] = (
        "RESOLVED_FORMAL_CANDIDATE_CONFIGURED"
    )
    qmt_state: Literal["QMT_CONFIGURATION_PENDING"] = "QMT_CONFIGURATION_PENDING"
    alpaca_state: Literal["ALPACA_CONFIGURATION_PENDING"] = (
        "ALPACA_CONFIGURATION_PENDING"
    )
    remaining_blockers: tuple[NonEmptyStr, ...]
    state: Literal[
        "M6_DUAL_MARKET_OPERATIONAL_SCOPE_CONFIGURED_PROVIDER_VALIDATION_PENDING"
    ] = "M6_DUAL_MARKET_OPERATIONAL_SCOPE_CONFIGURED_PROVIDER_VALIDATION_PENDING"
    handoff: Literal["AWAITING_QMT_AND_ALPACA_RUNTIME_CONFIGURATION"] = (
        "AWAITING_QMT_AND_ALPACA_RUNTIME_CONFIGURATION"
    )


class M6DualMarketConfigurationArtifactSet(FeedSealedModel):
    architecture: M6DualMarketOperationalConfigurationArchitecture
    scope_decision: M6DualMarketFormalScopeDecision
    evaluation: M6DualMarketOperationalValidationEvaluation
    registry: M6DualMarketConfigurationRemediationRegistry

    @model_validator(mode="after")
    def bindings(self) -> Self:
        if (
            self.registry.architecture_hash != self.architecture.content_hash
            or self.registry.scope_decision_hash != self.scope_decision.content_hash
            or self.registry.evaluation_hash != self.evaluation.content_hash
        ):
            raise ValueError("M6-04 artifact binding mismatch")
        return self


def _classification(scenario: str) -> ScenarioClassification:
    if scenario.startswith("persistence_") or scenario == "migration_roundtrip":
        return ScenarioClassification.PERSISTENCE
    if scenario in {"provider_smoke_not_run", "trading_endpoint_zero"}:
        return ScenarioClassification.REAL_PROVIDER_SMOKE
    if scenario.startswith(("discovery_", "configuration_", "qmt_", "alpaca_")):
        return ScenarioClassification.CONFIGURATION_TEST
    if scenario.startswith(
        ("human_", "activation_", "paper_", "live_", "preflight_", "dry_run_")
    ):
        return ScenarioClassification.GOVERNANCE
    return ScenarioClassification.CONTRACT_TEST


def evaluation_from_junit(path: Path) -> M6DualMarketOperationalValidationEvaluation:
    root = ElementTree.parse(path).getroot()
    cases = list(root.iter("testcase"))
    if not cases or any(
        case.find(tag) is not None
        for case in cases
        for tag in ("failure", "error", "skipped")
    ):
        raise ValueError("M6-04 test evidence did not pass completely")
    evidence: list[M604ScenarioEvidence] = []
    for scenario in SCENARIOS:
        name = f"test_m604_scenario[{scenario}]"
        matches = [
            case
            for case in cases
            if case.get("name") == name
            and case.get("classname", "").endswith("test_dual_market_configuration")
        ]
        if len(matches) != 1:
            raise ValueError("M6-04 scenario result missing or duplicate")
        evidence.append(
            M604ScenarioEvidence(
                scenario_id=scenario,
                classification=_classification(scenario),
                test_node=f"{matches[0].get('classname')}.{name}",
            )
        )
    integration = tuple(
        sorted(
            f"{case.get('classname')}.{case.get('name')}"
            for case in cases
            if "integration.persistence.test_dual_market_configuration"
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
    return M6DualMarketOperationalValidationEvaluation(
        scenarios=tuple(evidence),
        integration_nodes=integration,
        evidence_hash=evidence_hash,
    )


def create_m604_artifacts(
    configuration: DualMarketOperationalConfiguration,
    scope: M6FormalPaperInstrumentScope,
    evaluation: M6DualMarketOperationalValidationEvaluation,
    preflight: PaperActivationPreflightV5,
) -> M6DualMarketConfigurationArtifactSet:
    architecture = M6DualMarketOperationalConfigurationArchitecture(
        configuration_hash=configuration.content_hash,
        formal_scope_hash=scope.content_hash,
    )
    decision = M6DualMarketFormalScopeDecision(
        scope_hash=scope.content_hash, allowlist_hash=scope.base_allowlist_hash
    )
    return M6DualMarketConfigurationArtifactSet(
        architecture=architecture,
        scope_decision=decision,
        evaluation=evaluation,
        registry=M6DualMarketConfigurationRemediationRegistry(
            architecture_hash=architecture.content_hash,
            scope_decision_hash=decision.content_hash,
            evaluation_hash=evaluation.content_hash,
            remaining_blockers=preflight.blocker_codes,
        ),
    )
