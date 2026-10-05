"""M6-02 conservative preflight and evidence-backed foundation artifacts."""

from datetime import datetime
from pathlib import Path
from typing import Literal, Self
from xml.etree import ElementTree

from pydantic import model_validator

from quantos.execution.paper_feed_models import FeedSealedModel
from quantos.execution.paper_feed_service import PaperMarketFeedService
from quantos.governance.paper_activation_artifacts import PaperActivationPreflightV2
from quantos.portfolio.models import portfolio_semantic_hash

M601_HASHES = (
    "b2f7cc9aede8122ec7491b1d9791c34f4cfbe82f6b478d8e296f2d2df9f44c5c",
    "d8fdc35062281164ef9f288a1b99a5a2fc833d024f4e2629e1354e938cc4bb26",
    "c81aa4256b1e44878be6fce1d17cc3a094226e6cd7a7909d0967f0008c707e50",
    "d4865f01263a02e34ff3e3f809b47c7281bf3a462e31c1fc3365f07d54358f6c",
)
BLOCKERS = (
    "PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL",
    "INSTRUMENT_ALLOWLIST_NOT_CONFIGURED",
    "HUMAN_GOVERNANCE_APPROVAL_ABSENT",
    "PAPER_ACTIVATION_AUTHORITY_ABSENT",
    "PAPER_ENVIRONMENT_DISABLED",
)
SCENARIOS = (
    "protocol",
    "identity",
    "capability",
    "connect",
    "disconnect",
    "quote_valid",
    "quote_duplicate",
    "quote_crossed",
    "quote_zero_bid",
    "quote_zero_ask",
    "quote_future",
    "quote_stale",
    "quote_out_of_order",
    "bar_valid",
    "bar_ohlc",
    "bar_volume",
    "bar_timeframe",
    "connect_failure",
    "reconnect",
    "reconnect_stale",
    "sequence_gap",
    "restart",
    "scope_missing",
    "scope_draft",
    "scope_test_only",
    "scope_allowed",
    "scope_unknown",
    "scope_exchange",
    "market_allowed",
    "limit_allowed",
    "day_allowed",
    "gtc_blocked",
    "capability_supported",
    "capability_unsupported",
    "schema_mismatch",
    "provider_mismatch",
    "healthy",
    "degraded",
    "blocked",
    "not_configured",
    "feed_blocker",
    "scope_blocker",
    "both_blockers",
    "test_config",
    "activation_denied",
    "human_absent",
    "activation_authority_absent",
    "paper_disabled",
    "live_disabled",
    "zero_provider",
    "zero_broker",
    "zero_research",
    "zero_2027",
    "message_conflict",
    "reconnect_failure",
    "authority_mismatch",
    "scope_revoked",
    "audit_failure",
    "float_rejected",
    "naive_rejected",
    "scope_policy",
    "scope_model",
    "scope_venue",
    "scope_expired",
    "scope_future",
    "hash_tamper",
    "duplicate_after_reconnect",
    "future_received",
    "late_message",
)


class PaperActivationPreflightV3(FeedSealedModel):
    v2: PaperActivationPreflightV2
    technical_feed_ready: bool
    durable_scope_valid: bool
    provider_environment: Literal["TEST_ONLY", "PAPER"] | None
    real_provider_configured: bool
    real_provider_validated: Literal[False] = False
    # No real adapter validation authority is implemented in this milestone.
    blocker_codes: tuple[str, ...]
    actual_activation_allowed: Literal[False] = False
    paper_enabled: Literal[False] = False
    live_enabled: Literal[False] = False

    @classmethod
    async def evaluate(
        cls,
        *,
        service: PaperMarketFeedService | None,
        now: datetime,
        database_ready: bool,
        migrations_ready: bool,
    ) -> Self:
        feed_ready = False
        scope_valid = False
        environment: Literal["TEST_ONLY", "PAPER"] | None = None
        if service is not None and service.provider is not None:
            environment = service.provider.identity.environment
            feed_ready = await service.readiness(now)
            if service.scope is not None:
                durable = await service.store.get_allowlist(service.scope.content_hash)
                scope_valid = durable == service.scope and feed_ready
        real_scope = scope_valid and environment == "PAPER"
        blockers = list(BLOCKERS)
        if real_scope:
            blockers.remove("INSTRUMENT_ALLOWLIST_NOT_CONFIGURED")
        if not database_ready:
            blockers.append("DATABASE_NOT_READY")
        if not migrations_ready:
            blockers.append("MIGRATIONS_NOT_READY")
        return cls(
            v2=PaperActivationPreflightV2.evaluate(
                database_ready=database_ready,
                migrations_ready=migrations_ready,
                operational_feed_ready=False,
                instrument_scope_ready=real_scope,
                governance_approval_present=False,
                activation_authority_present=False,
            ),
            technical_feed_ready=feed_ready,
            durable_scope_valid=scope_valid,
            provider_environment=environment,
            real_provider_configured=environment == "PAPER",
            blocker_codes=tuple(blockers),
        )


class PaperActivationDryRunV3(FeedSealedModel):
    preflight: PaperActivationPreflightV3
    actual_activation_allowed: Literal[False] = False
    side_effects: Literal["NONE"] = "NONE"


class M6FeedArtifact(FeedSealedModel):
    m601_hashes: tuple[str, ...] = M601_HASHES
    paper_activation_authorized: Literal[False] = False
    paper_enabled: Literal[False] = False
    live_enabled: Literal[False] = False

    @model_validator(mode="after")
    def frozen_authority(self) -> Self:
        if self.m601_hashes != M601_HASHES:
            raise ValueError("M6-01 authority mismatch")
        return self


class M6PaperOperationalFeedArchitecture(M6FeedArtifact):
    contract: Literal["CONTRACT_READY"] = "CONTRACT_READY"
    test_adapter: Literal["TEST_ADAPTER_READY"] = "TEST_ADAPTER_READY"
    components: tuple[str, ...] = (
        "provider-neutral protocol",
        "versioned identity and numerical outage policy",
        "append-only normalized feed audit",
        "ephemeral connection latch",
        "Decimal quote/bar",
        "freshness/sequence/authority/scope boundary",
        "explicit operational context distinct from synthetic M5 context",
    )
    real_provider_configured: Literal[False] = False
    real_provider_validated: Literal[False] = False


class M6PaperInstrumentScopeDecision(M6FeedArtifact):
    status: Literal["NOT_CONFIGURED"] = "NOT_CONFIGURED"
    requirements: tuple[str, ...] = (
        "explicit operator-selected exact instrument/exchange pairs",
        "immutable durable version and effective window",
        "no research-universe or provider-capability inheritance",
        "MARKET/LIMIT only",
        "DAY only",
        "no GTC",
        "no automated CLOSE_POSITIONS",
        "internal durable venue",
        "policy/model/feed authority binding",
    )


class ScenarioEvidence(FeedSealedModel):
    scenario_id: str
    test_node: str
    outcome: Literal["passed"]


class M6PaperFeedScopeEvaluation(M6FeedArtifact):
    scenarios: tuple[ScenarioEvidence, ...]
    integration_nodes: tuple[str, ...]
    test_evidence_hash: str

    @model_validator(mode="after")
    def complete_evidence(self) -> Self:
        if tuple(s.scenario_id for s in self.scenarios) != SCENARIOS:
            raise ValueError("M6-02 incomplete scenario evidence")
        if len(self.integration_nodes) < 3 or not any(
            "migration" in n for n in self.integration_nodes
        ):
            raise ValueError("M6-02 missing persistence/migration evidence")
        expected = portfolio_semantic_hash(
            {
                "scenarios": [s.model_dump(mode="json") for s in self.scenarios],
                "integration": self.integration_nodes,
            }
        )
        if self.test_evidence_hash != expected:
            raise ValueError("M6-02 evidence hash mismatch")
        return self


class M6PaperFeedScopeRemediationRegistry(M6FeedArtifact):
    architecture_hash: str
    scope_decision_hash: str
    evaluation_hash: str
    remaining_blockers: tuple[str, ...] = BLOCKERS
    configuration_status: Literal["NOT_CONFIGURED / BLOCKS_PAPER_ACTIVATION"] = (
        "NOT_CONFIGURED / BLOCKS_PAPER_ACTIVATION"
    )
    state: Literal["M6_PAPER_FEED_SCOPE_FOUNDATION_READY_CONFIGURATION_PENDING"] = (
        "M6_PAPER_FEED_SCOPE_FOUNDATION_READY_CONFIGURATION_PENDING"
    )
    handoff: Literal["AWAITING_OPERATIONAL_FEED_AND_INSTRUMENT_SCOPE_INPUTS"] = (
        "AWAITING_OPERATIONAL_FEED_AND_INSTRUMENT_SCOPE_INPUTS"
    )
    next_inputs: tuple[str, ...] = (
        "explicit operational provider identity/configuration and validation",
        "explicit instrument UUID/symbol/exchange scope and effective window",
        "explicit policy/model binding",
        "separate human governance/activation milestone; never implied by tests",
    )


def evaluation_from_junit(path: Path) -> M6PaperFeedScopeEvaluation:
    """Consume actual pytest evidence; do not synthesize passing scenarios."""
    root = ElementTree.parse(path).getroot()
    cases = list(root.iter("testcase"))
    if not cases or any(
        c.find(tag) is not None
        for c in cases
        for tag in ("failure", "error", "skipped")
    ):
        raise ValueError("M6-02 test evidence did not pass completely")
    evidence: list[ScenarioEvidence] = []
    for scenario in SCENARIOS:
        name = f"test_feed_scenario[{scenario}]"
        matches = [
            c
            for c in cases
            if c.get("name") == name
            and c.get("classname", "").endswith("test_paper_feed")
        ]
        if len(matches) != 1:
            raise ValueError("M6-02 missing or duplicate scenario result")
        evidence.append(
            ScenarioEvidence(
                scenario_id=scenario,
                test_node=f"{matches[0].get('classname')}.{name}",
                outcome="passed",
            )
        )
    integration = tuple(
        sorted(
            f"{c.get('classname')}.{c.get('name')}"
            for c in cases
            if "integration.persistence.test_paper_feed" in c.get("classname", "")
        )
    )
    evidence_hash = portfolio_semantic_hash(
        {
            "scenarios": [s.model_dump(mode="json") for s in evidence],
            "integration": integration,
        }
    )
    return M6PaperFeedScopeEvaluation(
        scenarios=tuple(evidence),
        integration_nodes=integration,
        test_evidence_hash=evidence_hash,
    )


class M6PaperFeedScopeArtifactSet(FeedSealedModel):
    architecture: M6PaperOperationalFeedArchitecture
    scope_decision: M6PaperInstrumentScopeDecision
    evaluation: M6PaperFeedScopeEvaluation
    registry: M6PaperFeedScopeRemediationRegistry

    @model_validator(mode="after")
    def verify_bindings(self) -> Self:
        if (
            self.registry.architecture_hash != self.architecture.content_hash
            or self.registry.scope_decision_hash != self.scope_decision.content_hash
            or self.registry.evaluation_hash != self.evaluation.content_hash
            or self.registry.remaining_blockers != BLOCKERS
        ):
            raise ValueError("M6-02 artifact binding mismatch")
        return self


def create_m6_feed_scope_artifacts(
    evaluation: M6PaperFeedScopeEvaluation,
) -> M6PaperFeedScopeArtifactSet:
    architecture = M6PaperOperationalFeedArchitecture()
    scope = M6PaperInstrumentScopeDecision()
    return M6PaperFeedScopeArtifactSet(
        architecture=architecture,
        scope_decision=scope,
        evaluation=evaluation,
        registry=M6PaperFeedScopeRemediationRegistry(
            architecture_hash=architecture.content_hash,
            scope_decision_hash=scope.content_hash,
            evaluation_hash=evaluation.content_hash,
        ),
    )
