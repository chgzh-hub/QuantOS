"""M6-06 local provider setup, smoke safety, and V7 activation evidence."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Literal, Self
from xml.etree import ElementTree

from pydantic import model_validator

from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonEmptyStr
from quantos.execution.paper_feed_models import FeedInstrument, FeedSealedModel
from quantos.governance.dual_market_configuration import (
    OperationalProviderValidationAudit,
)
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.providers.operational_models import MappingStatus, OperationalProvider
from quantos.providers.smoke import ProviderSmokeValidationResult

M605_HASHES = (
    "def1c173a543d5304a13f918d430f70cdb3b172ef6cc1275338138bb0c2e5a93",
    "4963016cf97a1222d253cefb4b6b723f926c35f094e2a37732d35a6deb953c07",
    "3a596ba77140e2f62e2decfcc744e6f5ba64d05d0f742df8103459ab8c020721",
    "8036d6d850633244b328ad52083656305e88768a08af9aad05d08c0a61933340",
)
STATE = "M6_LOCAL_PROVIDER_SETUP_READY_CONFIGURATION_PENDING"
HANDOFF = "AWAITING_USER_LOCAL_PROVIDER_CONFIGURATION"


class LocalRuntimeSetupState(StrEnum):
    LOCAL_SETUP_READY_RUNTIME_CONFIGURATION_PENDING = (
        "LOCAL_SETUP_READY_RUNTIME_CONFIGURATION_PENDING"
    )
    READ_ONLY_SMOKE_VALIDATED = "READ_ONLY_SMOKE_VALIDATED"
    BLOCKED = "BLOCKED"


class EvidenceState(StrEnum):
    PENDING = "PENDING"
    VALIDATED = "VALIDATED"
    BLOCKED = "BLOCKED"


class LocalProviderSetupStatus(FeedSealedModel):
    provider: OperationalProvider
    doctor_available: Literal[True] = True
    setup_guide_available: Literal[True] = True
    smoke_command_available: Literal[True] = True
    configuration_complete: bool
    real_smoke_validated: bool
    state: LocalRuntimeSetupState
    trading_capability_present: Literal[False] = False

    @model_validator(mode="after")
    def truthful(self) -> Self:
        if self.state is LocalRuntimeSetupState.READ_ONLY_SMOKE_VALIDATED and not (
            self.configuration_complete and self.real_smoke_validated
        ):
            raise ValueError("M6_06_PROVIDER_SETUP_OVERCLAIM")
        pending = (
            LocalRuntimeSetupState.LOCAL_SETUP_READY_RUNTIME_CONFIGURATION_PENDING
        )
        if not self.configuration_complete and self.state is not pending:
            raise ValueError("M6_06_PROVIDER_CONFIGURATION_STATE_INVALID")
        return self


class FormalInstrumentRuntimeStatus(FeedSealedModel):
    instrument: FeedInstrument
    provider: OperationalProvider
    metadata: EvidenceState
    mapping: MappingStatus
    provider_smoke: EvidenceState
    rules: EvidenceState
    readiness: EvidenceState
    blockers: tuple[NonEmptyStr, ...]

    @model_validator(mode="after")
    def complete_only(self) -> Self:
        ready = (
            self.metadata is EvidenceState.VALIDATED
            and self.mapping is MappingStatus.APPROVED_FOR_SCOPE_CONFIGURATION
            and self.provider_smoke is EvidenceState.VALIDATED
            and self.rules is EvidenceState.VALIDATED
            and not self.blockers
        )
        if (self.readiness is EvidenceState.VALIDATED) != ready:
            raise ValueError("M6_06_INSTRUMENT_READINESS_OVERCLAIM")
        return self


class PaperActivationPreflightV7(FeedSealedModel):
    provider_doctor_complete: bool
    runtime_configuration_complete: bool
    real_smoke_evidence_complete: bool
    gateway_boot_identity_validated: bool
    sanitized_provider_evidence_complete: bool
    all_instruments_ready: bool
    rule_source_provenance_complete: bool
    blocker_codes: tuple[NonEmptyStr, ...]
    paper_governance_approved: Literal[False] = False
    paper_activation_authorized: Literal[False] = False
    actual_activation_allowed: Literal[False] = False
    paper_enabled: Literal[False] = False
    live_enabled: Literal[False] = False


class PaperActivationDryRunV7(FeedSealedModel):
    preflight: PaperActivationPreflightV7
    actual_activation_allowed: Literal[False] = False
    side_effects: Literal["NONE"] = "NONE"


class M606Bundle(FeedSealedModel):
    m605_hashes: tuple[Sha256Hex, ...] = M605_HASHES
    qmt_setup: LocalProviderSetupStatus
    alpaca_setup: LocalProviderSetupStatus
    qmt_smoke: ProviderSmokeValidationResult
    alpaca_smoke: ProviderSmokeValidationResult
    qmt_windows_smoke: Literal["NOT_RUN_ENVIRONMENT_UNAVAILABLE"]
    instrument_statuses: tuple[FormalInstrumentRuntimeStatus, ...]
    preflight: PaperActivationPreflightV7
    dry_run: PaperActivationDryRunV7
    sanitized_audits: tuple[OperationalProviderValidationAudit, ...]

    @model_validator(mode="after")
    def authority(self) -> Self:
        if self.m605_hashes != M605_HASHES:
            raise ValueError("M6-05 authority mismatch")
        if len(self.instrument_statuses) != 4 or len(self.sanitized_audits) != 2:
            raise ValueError("M6_06_EVIDENCE_SET_INCOMPLETE")
        return self


SCENARIOS = (
    "doctor_all_absent",
    "doctor_alpaca_only",
    "doctor_qmt_only",
    "doctor_all",
    "doctor_no_network_default",
    "doctor_secret_redaction",
    "doctor_secret_prefix_redaction",
    "doctor_secret_suffix_redaction",
    "doctor_secret_length_redaction",
    "doctor_secret_hash_redaction",
    "alpaca_key_missing",
    "alpaca_secret_missing",
    "alpaca_feed_missing",
    "alpaca_endpoint_missing",
    "alpaca_invalid_feed",
    "alpaca_trading_endpoint_rejected",
    "alpaca_auth_failure",
    "alpaca_feed_permission_failure",
    "alpaca_spy_quote_missing",
    "alpaca_qqq_quote_missing",
    "alpaca_spy_bar_missing",
    "alpaca_qqq_bar_missing",
    "alpaca_stale_data",
    "alpaca_future_timestamp",
    "alpaca_schema_invalid",
    "alpaca_mapping_mismatch",
    "alpaca_second_request",
    "alpaca_trading_calls_zero",
    "qmt_windows_unavailable",
    "qmt_xtdata_missing",
    "qmt_unsafe_public_bind",
    "qmt_security_missing",
    "qmt_invalid_port",
    "qmt_invalid_identity",
    "qmt_scope_mismatch",
    "qmt_stale_heartbeat",
    "qmt_old_boot_identity",
    "qmt_sequence_not_advanced",
    "qmt_missing_subscription",
    "qmt_stale_quote",
    "qmt_mapping_mismatch",
    "qmt_provider_drop",
    "qmt_subscription_failure",
    "qmt_trading_module_absent",
    "qmt_trading_calls_zero",
    "gateway_health_not_readiness",
    "gateway_heartbeat_hash",
    "gateway_new_boot_identity",
    "gateway_localhost_default",
    "instrument_510300_pending",
    "instrument_159915_pending",
    "instrument_spy_pending",
    "instrument_qqq_pending",
    "cn_rule_source_pending",
    "us_rule_source_pending",
    "preflight_v7_denied",
    "dry_run_v7_denied",
    "governance_approval_absent",
    "activation_authority_absent",
    "paper_disabled",
    "live_disabled",
    "audit_sanitized",
    "migration_none",
    "artifact_reload",
    "artifact_tamper",
)


class M606ScenarioEvidence(FeedSealedModel):
    scenario_id: NonEmptyStr
    test_node: NonEmptyStr
    outcome: Literal["passed"] = "passed"


class M606Artifact(FeedSealedModel):
    m605_hashes: tuple[Sha256Hex, ...] = M605_HASHES
    paper_activation_authorized: Literal[False] = False
    paper_enabled: Literal[False] = False
    live_enabled: Literal[False] = False


class M6LocalProviderSetupArchitecture(M606Artifact):
    bundle_hash: Sha256Hex
    qmt_setup_hash: Sha256Hex
    alpaca_setup_hash: Sha256Hex
    qmt_smoke_hash: Sha256Hex
    alpaca_smoke_hash: Sha256Hex
    doctor_mode: Literal["OFFLINE_BY_DEFAULT"] = "OFFLINE_BY_DEFAULT"
    windows_boundary: Literal["XTDATA_MARKET_DATA_ONLY"] = "XTDATA_MARKET_DATA_ONLY"


class M6ProviderSmokeSafetyDecision(M606Artifact):
    trading_api_calls: Literal[0] = 0
    qmt_trading_calls: Literal[0] = 0
    secret_values_retained: Literal[False] = False
    raw_payloads_retained: Literal[False] = False
    real_provider_validation_passed: Literal[False] = False
    decision: Literal["SETUP_READY_CONFIGURATION_PENDING"] = (
        "SETUP_READY_CONFIGURATION_PENDING"
    )


class M6LocalProviderSetupEvaluation(M606Artifact):
    scenarios: tuple[M606ScenarioEvidence, ...]
    integration_nodes: tuple[NonEmptyStr, ...]
    qmt_windows_smoke: Literal["NOT_RUN_ENVIRONMENT_UNAVAILABLE"]
    qmt_mac_smoke: Literal["NOT_RUN_CONFIGURATION_MISSING"]
    alpaca_smoke: Literal["NOT_RUN_CONFIGURATION_MISSING"]
    provider_calls: Literal[0] = 0
    trading_calls: Literal[0] = 0
    evidence_hash: Sha256Hex

    @model_validator(mode="after")
    def complete(self) -> Self:
        if tuple(item.scenario_id for item in self.scenarios) != SCENARIOS:
            raise ValueError("M6-06 scenario evidence incomplete")
        expected = portfolio_semantic_hash(
            {
                "scenarios": [item.model_dump(mode="json") for item in self.scenarios],
                "integration_nodes": self.integration_nodes,
                "qmt_windows_smoke": self.qmt_windows_smoke,
                "qmt_mac_smoke": self.qmt_mac_smoke,
                "alpaca_smoke": self.alpaca_smoke,
            }
        )
        if self.evidence_hash != expected:
            raise ValueError("M6-06 evaluation evidence mismatch")
        return self


class M6LocalProviderSetupRemediationRegistry(M606Artifact):
    architecture_hash: Sha256Hex
    safety_decision_hash: Sha256Hex
    evaluation_hash: Sha256Hex
    remaining_blockers: tuple[NonEmptyStr, ...]
    state: Literal["M6_LOCAL_PROVIDER_SETUP_READY_CONFIGURATION_PENDING"] = (
        "M6_LOCAL_PROVIDER_SETUP_READY_CONFIGURATION_PENDING"
    )
    handoff: Literal["AWAITING_USER_LOCAL_PROVIDER_CONFIGURATION"] = (
        "AWAITING_USER_LOCAL_PROVIDER_CONFIGURATION"
    )


class M606ArtifactSet(FeedSealedModel):
    architecture: M6LocalProviderSetupArchitecture
    safety_decision: M6ProviderSmokeSafetyDecision
    evaluation: M6LocalProviderSetupEvaluation
    registry: M6LocalProviderSetupRemediationRegistry

    @model_validator(mode="after")
    def bindings(self) -> Self:
        if (
            self.registry.architecture_hash != self.architecture.content_hash
            or self.registry.safety_decision_hash != self.safety_decision.content_hash
            or self.registry.evaluation_hash != self.evaluation.content_hash
        ):
            raise ValueError("M6-06 artifact binding mismatch")
        return self


def evaluation_from_junit(path: Path) -> M6LocalProviderSetupEvaluation:
    root = ElementTree.parse(path).getroot()
    cases = list(root.iter("testcase"))
    if not cases or any(
        case.find(tag) is not None
        for case in cases
        for tag in ("failure", "error", "skipped")
    ):
        raise ValueError("M6-06 test evidence did not pass completely")
    evidence: list[M606ScenarioEvidence] = []
    for scenario in SCENARIOS:
        expected_name = f"test_m606_scenario[{scenario}]"
        matches = [case for case in cases if case.get("name") == expected_name]
        if len(matches) != 1:
            raise ValueError("M6-06 scenario result missing or duplicate")
        evidence.append(
            M606ScenarioEvidence(
                scenario_id=scenario,
                test_node=f"{matches[0].get('classname')}.{expected_name}",
            )
        )
    integration = tuple(
        sorted(
            f"{case.get('classname')}.{case.get('name')}"
            for case in cases
            if "integration.persistence.test_local_provider_setup"
            in case.get("classname", "")
        )
    )
    material = {
        "scenarios": [item.model_dump(mode="json") for item in evidence],
        "integration_nodes": integration,
        "qmt_windows_smoke": "NOT_RUN_ENVIRONMENT_UNAVAILABLE",
        "qmt_mac_smoke": "NOT_RUN_CONFIGURATION_MISSING",
        "alpaca_smoke": "NOT_RUN_CONFIGURATION_MISSING",
    }
    return M6LocalProviderSetupEvaluation(
        scenarios=tuple(evidence),
        integration_nodes=integration,
        qmt_windows_smoke="NOT_RUN_ENVIRONMENT_UNAVAILABLE",
        qmt_mac_smoke="NOT_RUN_CONFIGURATION_MISSING",
        alpaca_smoke="NOT_RUN_CONFIGURATION_MISSING",
        evidence_hash=portfolio_semantic_hash(material),
    )


def create_m606_artifacts(
    bundle: M606Bundle,
    evaluation: M6LocalProviderSetupEvaluation,
) -> M606ArtifactSet:
    architecture = M6LocalProviderSetupArchitecture(
        bundle_hash=bundle.content_hash,
        qmt_setup_hash=bundle.qmt_setup.content_hash,
        alpaca_setup_hash=bundle.alpaca_setup.content_hash,
        qmt_smoke_hash=bundle.qmt_smoke.content_hash,
        alpaca_smoke_hash=bundle.alpaca_smoke.content_hash,
    )
    safety = M6ProviderSmokeSafetyDecision()
    return M606ArtifactSet(
        architecture=architecture,
        safety_decision=safety,
        evaluation=evaluation,
        registry=M6LocalProviderSetupRemediationRegistry(
            architecture_hash=architecture.content_hash,
            safety_decision_hash=safety.content_hash,
            evaluation_hash=evaluation.content_hash,
            remaining_blockers=bundle.preflight.blocker_codes,
        ),
    )
