"""M6-03 preflight V4 and evidence-backed dual-market artifacts."""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Self
from xml.etree import ElementTree

from pydantic import model_validator

from quantos.execution.paper_feed_models import FeedSealedModel
from quantos.governance.paper_feed_scope import BLOCKERS as M602_BLOCKERS
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.providers.operational_models import DualMarketReadiness

M602_HASHES = (
    "9d385976317cdb5ddbc44c96d49190d82a134f83eb171f51dbec46a76373d8d6",
    "1480bfd5ac6b4ccbbdd160509034fe6802fa3b4f74831ec9a43aba5dcb572d12",
    "3dbe62ac48f928db4c146d673de91c01a5a4764d3c5bbfbe1509279659cc7e74",
    "30f97f86dce2e31696d37365b28f16857ad01879b8cff124cf2fad546871746d",
)
STATE = "M6_DUAL_MARKET_FEED_INTEGRATION_READY_CONFIGURATION_PENDING"
HANDOFF = "AWAITING_QMT_AND_ALPACA_OPERATIONAL_CONFIGURATION"
SCENARIOS = (
    "qmt_protocol",
    "qmt_gateway_identity",
    "qmt_security_boundary",
    "qmt_heartbeat",
    "qmt_subscribe",
    "qmt_unsubscribe",
    "qmt_quote",
    "qmt_stale_quote",
    "qmt_bar",
    "qmt_sequence",
    "qmt_disconnect",
    "qmt_reconnect",
    "qmt_restart",
    "qmt_unavailable",
    "qmt_gateway_offline",
    "qmt_heartbeat_stale",
    "qmt_bad_sequence",
    "qmt_quote_malformed",
    "qmt_bar_malformed",
    "qmt_symbol_unmapped",
    "qmt_subscription_lost",
    "qmt_future_quote",
    "qmt_identity_conflict",
    "qmt_error_delivery",
    "alpaca_protocol",
    "alpaca_identity",
    "alpaca_credentials_absent",
    "alpaca_connection_failure",
    "alpaca_auth_rejected",
    "alpaca_subscribe",
    "alpaca_subscription_failure",
    "alpaca_quote",
    "alpaca_bar",
    "alpaca_disconnect",
    "alpaca_reconnect",
    "alpaca_stale_quote",
    "alpaca_future_quote",
    "alpaca_invalid_payload",
    "alpaca_unsupported_symbol",
    "alpaca_capability_mismatch",
    "alpaca_duplicate",
    "alpaca_conflict",
    "alpaca_no_trading_api",
    "alpaca_no_silent_fallback",
    "mapping_cn",
    "mapping_us",
    "mapping_unmapped",
    "mapping_provider_mismatch",
    "mapping_source_conflict",
    "mapping_instrument_conflict",
    "mapping_inactive",
    "mapping_tamper",
    "mapping_reload",
    "mapping_wrong_security",
    "cn_rule_per_instrument",
    "cn_limit_allowed",
    "cn_market_blocked",
    "cn_day_allowed",
    "cn_invalid_lot",
    "cn_invalid_tick",
    "cn_session_open",
    "cn_session_closed",
    "cn_lunch_break",
    "cn_halt",
    "cn_price_limit_authority",
    "cn_rule_missing",
    "us_market_allowed",
    "us_limit_allowed",
    "us_day_allowed",
    "us_gtc_blocked",
    "us_extended_blocked",
    "us_fractional_blocked",
    "us_invalid_tick",
    "us_session_closed",
    "us_authority_mismatch",
    "router_no_symbol_inference",
    "coordinator_cn_route",
    "coordinator_us_route",
    "coordinator_cross_provider_blocked",
    "readiness_cn_pending",
    "readiness_us_pending",
    "readiness_partial_not_global",
    "readiness_dual_requires_both",
    "test_scope_not_formal",
    "formal_scope_requires_human",
    "preflight_feed_blocker",
    "preflight_scope_blocker",
    "dry_run_activation_false",
    "governance_absent",
    "paper_disabled",
    "live_disabled",
    "real_broker_zero",
    "external_paper_broker_zero",
    "research_zero",
    "future_2027_zero",
    "secret_persistence_zero",
)


class PaperActivationPreflightV4(FeedSealedModel):
    dual_market_readiness: DualMarketReadiness
    mapping_authority_ready: bool
    qmt_contract_ready: Literal[True] = True
    qmt_configured: bool
    qmt_validated: bool
    alpaca_contract_ready: Literal[True] = True
    alpaca_credentials_configured: bool
    alpaca_validated: bool
    cn_rule_authority_ready: bool
    us_rule_authority_ready: bool
    formal_instrument_scope_configured: bool
    blocker_codes: tuple[str, ...]
    detailed_reasons: tuple[str, ...]
    paper_activation_authorized: Literal[False] = False
    actual_activation_allowed: Literal[False] = False
    paper_enabled: Literal[False] = False
    live_enabled: Literal[False] = False

    @classmethod
    def evaluate(
        cls,
        *,
        readiness: DualMarketReadiness,
        mapping_authority_ready: bool,
        qmt_configured: bool,
        qmt_validated: bool,
        alpaca_credentials_configured: bool,
        alpaca_validated: bool,
        cn_rule_authority_ready: bool,
        us_rule_authority_ready: bool,
        formal_instrument_scope_configured: bool,
    ) -> Self:
        feed_ready = readiness.aggregate_ready and qmt_validated and alpaca_validated
        blockers = list(M602_BLOCKERS)
        if feed_ready:
            blockers.remove("PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL")
        if formal_instrument_scope_configured:
            blockers.remove("INSTRUMENT_ALLOWLIST_NOT_CONFIGURED")
        reasons: list[str] = []
        for label, value in (
            ("PROVIDER_MAPPING_NOT_READY", mapping_authority_ready),
            ("QMT_NOT_CONFIGURED", qmt_configured),
            ("QMT_NOT_VALIDATED", qmt_validated),
            ("ALPACA_CREDENTIALS_MISSING", alpaca_credentials_configured),
            ("ALPACA_NOT_VALIDATED", alpaca_validated),
            ("CN_RULE_AUTHORITY_NOT_READY", cn_rule_authority_ready),
            ("US_RULE_AUTHORITY_NOT_READY", us_rule_authority_ready),
            ("FORMAL_INSTRUMENT_SCOPE_MISSING", formal_instrument_scope_configured),
        ):
            if not value:
                reasons.append(label)
        return cls(
            dual_market_readiness=readiness,
            mapping_authority_ready=mapping_authority_ready,
            qmt_configured=qmt_configured,
            qmt_validated=qmt_validated,
            alpaca_credentials_configured=alpaca_credentials_configured,
            alpaca_validated=alpaca_validated,
            cn_rule_authority_ready=cn_rule_authority_ready,
            us_rule_authority_ready=us_rule_authority_ready,
            formal_instrument_scope_configured=formal_instrument_scope_configured,
            blocker_codes=tuple(blockers),
            detailed_reasons=tuple(reasons),
        )


class PaperActivationDryRunV4(FeedSealedModel):
    preflight: PaperActivationPreflightV4
    actual_activation_allowed: Literal[False] = False
    economic_side_effects: Literal["NONE"] = "NONE"


class M603Artifact(FeedSealedModel):
    m602_hashes: tuple[str, ...] = M602_HASHES
    paper_activation_authorized: Literal[False] = False
    paper_enabled: Literal[False] = False
    live_enabled: Literal[False] = False

    @model_validator(mode="after")
    def frozen_authority(self) -> Self:
        if self.m602_hashes != M602_HASHES:
            raise ValueError("M6-02 authority mismatch")
        return self


class M6DualMarketFeedArchitecture(M603Artifact):
    qmt: Literal["CONTRACT_READY_CONFIGURATION_PENDING"] = (
        "CONTRACT_READY_CONFIGURATION_PENDING"
    )
    alpaca: Literal["CONTRACT_READY_CONFIGURATION_PENDING"] = (
        "CONTRACT_READY_CONFIGURATION_PENDING"
    )
    gateway_transport: Literal["TRANSPORT_FOUNDATION_ONLY"] = (
        "TRANSPORT_FOUNDATION_ONLY"
    )
    components: tuple[str, ...] = (
        "Windows-only QMT/XtData gateway boundary",
        "Mac provider-neutral gateway client with no XtData import",
        "Alpaca market-data-only injected transport",
        "explicit provider instrument mapping",
        "CN and US market-rule authorities",
        "provider-preserving dual-market coordinator",
    )
    real_qmt_configured: Literal[False] = False
    real_qmt_validated: Literal[False] = False
    alpaca_credentials_configured: Literal[False] = False
    real_alpaca_validated: Literal[False] = False


class M6CnUsMarketRuleDecision(M603Artifact):
    cn_order_types: tuple[Literal["LIMIT"], ...] = ("LIMIT",)
    us_order_types: tuple[Literal["MARKET", "LIMIT"], ...] = ("MARKET", "LIMIT")
    tif: tuple[Literal["DAY"], ...] = ("DAY",)
    cn_market_order_authorized: Literal[False] = False
    gtc_authorized: Literal[False] = False
    us_extended_hours_authorized: Literal[False] = False
    us_fractional_shares_authorized: Literal[False] = False
    rule_semantics: tuple[str, ...] = (
        "CN rules are explicit per instrument/category authority",
        "CN lot/tick/session/price-limit authority checked after Risk before venue",
        "US tick/session/order/TIF authority checked after Risk before venue",
        "routing uses instrument UUID and market authority, never symbol suffix",
    )


class M603ScenarioEvidence(FeedSealedModel):
    scenario_id: str
    test_node: str
    outcome: Literal["passed"]


class M6DualMarketFeedEvaluation(M603Artifact):
    scenarios: tuple[M603ScenarioEvidence, ...]
    integration_nodes: tuple[str, ...]
    qmt_real_smoke: Literal["NOT_RUN_CONFIGURATION_MISSING"] = (
        "NOT_RUN_CONFIGURATION_MISSING"
    )
    alpaca_real_smoke: Literal["NOT_RUN_CONFIGURATION_MISSING"] = (
        "NOT_RUN_CONFIGURATION_MISSING"
    )
    test_evidence_hash: str
    provider_calls: Literal[0] = 0
    broker_calls: Literal[0] = 0
    research_access: Literal[0] = 0
    future_2027_access: Literal[0] = 0

    @model_validator(mode="after")
    def complete_evidence(self) -> Self:
        if tuple(item.scenario_id for item in self.scenarios) != SCENARIOS:
            raise ValueError("M6-03 scenario evidence incomplete")
        if len(self.integration_nodes) < 3 or not any(
            "migration" in item for item in self.integration_nodes
        ):
            raise ValueError("M6-03 integration evidence incomplete")
        expected = portfolio_semantic_hash(
            {
                "scenarios": [item.model_dump(mode="json") for item in self.scenarios],
                "integration": self.integration_nodes,
                "qmt_real_smoke": self.qmt_real_smoke,
                "alpaca_real_smoke": self.alpaca_real_smoke,
            }
        )
        if self.test_evidence_hash != expected:
            raise ValueError("M6-03 evidence hash mismatch")
        return self


class M6DualMarketActivationRemediationRegistry(M603Artifact):
    architecture_hash: str
    rule_decision_hash: str
    evaluation_hash: str
    qmt_status: Literal["CONTRACT_READY_CONFIGURATION_PENDING"] = (
        "CONTRACT_READY_CONFIGURATION_PENDING"
    )
    alpaca_status: Literal["CONTRACT_READY_CONFIGURATION_PENDING"] = (
        "CONTRACT_READY_CONFIGURATION_PENDING"
    )
    instrument_scope_status: Literal["TEST_ONLY_FORMAL_ALLOWLIST_NOT_CONFIGURED"] = (
        "TEST_ONLY_FORMAL_ALLOWLIST_NOT_CONFIGURED"
    )
    market_rule_status: Literal["TEST_AUTHORITY_READY_FORMAL_INPUT_PENDING"] = (
        "TEST_AUTHORITY_READY_FORMAL_INPUT_PENDING"
    )
    blockers: tuple[str, ...] = M602_BLOCKERS
    state: Literal["M6_DUAL_MARKET_FEED_INTEGRATION_READY_CONFIGURATION_PENDING"] = (
        "M6_DUAL_MARKET_FEED_INTEGRATION_READY_CONFIGURATION_PENDING"
    )
    handoff: Literal["AWAITING_QMT_AND_ALPACA_OPERATIONAL_CONFIGURATION"] = (
        "AWAITING_QMT_AND_ALPACA_OPERATIONAL_CONFIGURATION"
    )
    required_external_inputs: tuple[str, ...] = (
        "trusted Windows QMT/MiniQMT/XtData environment and gateway configuration",
        "Alpaca market-data credentials through runtime environment",
        "verified Alpaca feed class and capabilities",
        "explicit non-test provider mappings and formal instrument scope",
        "formal per-instrument CN/US market-rule sources",
    )


class M6DualMarketArtifactSet(FeedSealedModel):
    architecture: M6DualMarketFeedArchitecture
    rule_decision: M6CnUsMarketRuleDecision
    evaluation: M6DualMarketFeedEvaluation
    registry: M6DualMarketActivationRemediationRegistry

    @model_validator(mode="after")
    def bindings(self) -> Self:
        if (
            self.registry.architecture_hash != self.architecture.content_hash
            or self.registry.rule_decision_hash != self.rule_decision.content_hash
            or self.registry.evaluation_hash != self.evaluation.content_hash
            or self.registry.blockers != M602_BLOCKERS
        ):
            raise ValueError("M6-03 artifact binding mismatch")
        return self


def evaluation_from_junit(path: Path) -> M6DualMarketFeedEvaluation:
    root = ElementTree.parse(path).getroot()
    cases = list(root.iter("testcase"))
    if not cases or any(
        case.find(tag) is not None
        for case in cases
        for tag in ("failure", "error", "skipped")
    ):
        raise ValueError("M6-03 test evidence did not pass completely")
    evidence: list[M603ScenarioEvidence] = []
    for scenario in SCENARIOS:
        name = f"test_m603_scenario[{scenario}]"
        matches = [
            case
            for case in cases
            if case.get("name") == name
            and case.get("classname", "").endswith("test_dual_market_feed")
        ]
        if len(matches) != 1:
            raise ValueError("M6-03 missing or duplicate scenario result")
        evidence.append(
            M603ScenarioEvidence(
                scenario_id=scenario,
                test_node=f"{matches[0].get('classname')}.{name}",
                outcome="passed",
            )
        )
    integration = tuple(
        sorted(
            f"{case.get('classname')}.{case.get('name')}"
            for case in cases
            if "integration.persistence.test_dual_market_feed"
            in case.get("classname", "")
        )
    )
    evidence_hash = portfolio_semantic_hash(
        {
            "scenarios": [item.model_dump(mode="json") for item in evidence],
            "integration": integration,
            "qmt_real_smoke": "NOT_RUN_CONFIGURATION_MISSING",
            "alpaca_real_smoke": "NOT_RUN_CONFIGURATION_MISSING",
        }
    )
    return M6DualMarketFeedEvaluation(
        scenarios=tuple(evidence),
        integration_nodes=integration,
        test_evidence_hash=evidence_hash,
    )


def create_m603_artifacts(
    evaluation: M6DualMarketFeedEvaluation,
) -> M6DualMarketArtifactSet:
    architecture = M6DualMarketFeedArchitecture()
    rules = M6CnUsMarketRuleDecision()
    return M6DualMarketArtifactSet(
        architecture=architecture,
        rule_decision=rules,
        evaluation=evaluation,
        registry=M6DualMarketActivationRemediationRegistry(
            architecture_hash=architecture.content_hash,
            rule_decision_hash=rules.content_hash,
            evaluation_hash=evaluation.content_hash,
        ),
    )
