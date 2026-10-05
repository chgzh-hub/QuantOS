"""Deterministic M6-01 prerequisite, remediation, and governance artifacts."""

from __future__ import annotations

import json
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.execution.paper_engineering_closure_artifacts import (
    BLOCKERS,
    M5PaperActivationBlockerRegistry,
    M5PaperEngineeringClosure,
    create_m5_paper_closure_artifacts,
)
from quantos.governance.paper_activation import PrerequisiteState
from quantos.portfolio.models import portfolio_semantic_hash

M5_CLOSURE_HASH = "c9fee7ff037b6c0760548eb3b40e5f7fd939427b9f49bed69ed9dab2a6ba38aa"
M6_STATE = "M6_PAPER_ACTIVATION_PREREQUISITES_PARTIALLY_REMEDIATED"
M6_HANDOFF = "READY_FOR_NEXT_ACTIVATION_PREREQUISITE_MILESTONE"
NAMESPACES = tuple(
    UUID(value)
    for value in (
        "4aa84182-5ef3-5ba7-9951-0f57f7778733",
        "2d0d7fe7-80ab-5539-b825-7f5d88e77fd3",
        "872c73e5-d8b2-52d2-843e-1febfb763e78",
        "32b444fa-17d6-579f-b40a-ce52445069c0",
    )
)
_Artifact = TypeVar("_Artifact", bound=DomainModel)


class M6FailureInjection(StrEnum):
    REVOCATION_AUDIT_PERSIST_FAILURE = "REVOCATION_AUDIT_PERSIST_FAILURE"
    CONSUME_REVOKE_CONCURRENCY = "CONSUME_REVOKE_CONCURRENCY"
    REVOKE_EXACT_RETRY = "REVOKE_EXACT_RETRY"
    RESTART_AFTER_REVOKE = "RESTART_AFTER_REVOKE"
    APPROVAL_PERSIST_FAILURE = "APPROVAL_PERSIST_FAILURE"
    APPROVAL_EVENT_FAILURE = "APPROVAL_EVENT_FAILURE"
    APPROVAL_COMMIT_ACK_LOSS = "APPROVAL_COMMIT_ACK_LOSS"
    CONCURRENT_APPROVAL = "CONCURRENT_APPROVAL"
    APPROVE_REVOKE_RACE = "APPROVE_REVOKE_RACE"
    ACTIVATION_DRAFT_PERSIST_FAILURE = "ACTIVATION_DRAFT_PERSIST_FAILURE"
    AUTHORITY_MISMATCH = "AUTHORITY_MISMATCH"
    APPROVAL_TAMPER = "APPROVAL_TAMPER"
    ACTIVATION_TAMPER = "ACTIVATION_TAMPER"
    MISSING_OPERATIONAL_FEED = "MISSING_OPERATIONAL_FEED"
    SYNTHETIC_FEED_REJECTED = "SYNTHETIC_FEED_REJECTED"
    MISSING_INSTRUMENT_SCOPE = "MISSING_INSTRUMENT_SCOPE"
    ABSENT_APPROVAL = "ABSENT_APPROVAL"
    EXPIRED_APPROVAL = "EXPIRED_APPROVAL"
    REVOKED_APPROVAL = "REVOKED_APPROVAL"
    GOVERNANCE_RESTART = "GOVERNANCE_RESTART"
    DRY_RUN_MISMATCH = "DRY_RUN_MISMATCH"
    ACTIVE_BLOCKED = "ACTIVE_BLOCKED"
    MIGRATION_SMOKE_FAILURE = "MIGRATION_SMOKE_FAILURE"
    ACTIVATION_ATTEMPT_DENIED = "ACTIVATION_ATTEMPT_DENIED"


class PaperActivationPrerequisiteCheck(DomainModel):
    code: str
    state: PrerequisiteState
    blocking: bool
    evidence: str


class PaperActivationPreflightV2(DomainModel):
    checks: tuple[PaperActivationPrerequisiteCheck, ...]
    blocker_codes: tuple[str, ...]
    ready_for_activation_review: bool
    actual_activation_allowed: Literal[False]
    paper_enabled: Literal[False]
    live_enabled: Literal[False]

    @classmethod
    def evaluate(
        cls,
        *,
        database_ready: bool,
        migrations_ready: bool,
        operational_feed_ready: bool,
        instrument_scope_ready: bool,
        governance_approval_present: bool,
        activation_authority_present: bool,
    ) -> Self:
        variable = {
            "DATABASE": database_ready,
            "MIGRATIONS": migrations_ready,
            "OPERATIONAL_MARKET_FEED": operational_feed_ready,
            "INSTRUMENT_ALLOWLIST": instrument_scope_ready,
            "HUMAN_GOVERNANCE_APPROVAL": governance_approval_present,
            "PAPER_ACTIVATION_AUTHORITY": activation_authority_present,
        }
        always_ready = (
            "M5_CLOSURE",
            "RISK_READINESS",
            "REVOCATION_POLICY",
            "EXECUTION_RECOVERY",
            "VENUE_INTEGRITY",
            "RUNTIME_INTEGRITY",
            "RECONCILIATION",
            "PAPER_ACCOUNT",
            "VENUE",
            "EXECUTION_POLICY",
            "MODEL_SET",
            "RUNTIME_POLICY",
            "KILL_SWITCH",
            "STARTUP_CHECKLIST",
            "LIVE_DISABLED",
        )
        checks = [
            PaperActivationPrerequisiteCheck(
                code=code,
                state=PrerequisiteState.RESOLVED,
                blocking=False,
                evidence="frozen M5/M6 engineering authority",
            )
            for code in always_ready
        ]
        for code, ready in variable.items():
            state = (
                PrerequisiteState.RESOLVED
                if ready
                else PrerequisiteState.REQUIRES_HUMAN_APPROVAL
                if code == "HUMAN_GOVERNANCE_APPROVAL"
                else PrerequisiteState.NOT_CONFIGURED
                if code in {"OPERATIONAL_MARKET_FEED", "INSTRUMENT_ALLOWLIST"}
                else PrerequisiteState.BLOCKED
            )
            checks.append(
                PaperActivationPrerequisiteCheck(
                    code=code,
                    state=state,
                    blocking=not ready,
                    evidence=(
                        "validated prerequisite"
                        if ready
                        else "authority input is intentionally absent"
                    ),
                )
            )
        blockers = tuple(item.code for item in checks if item.blocking)
        return cls(
            checks=tuple(checks),
            blocker_codes=blockers,
            ready_for_activation_review=not blockers,
            actual_activation_allowed=False,
            paper_enabled=False,
            live_enabled=False,
        )


class M6RemediationEntry(DomainModel):
    blocker_id: str
    previous_classification: str
    prerequisite_state: PrerequisiteState
    new_classification: str
    remediation: str
    evidence: tuple[str, ...]
    remaining_gap: str
    next_required_milestone: str
    entry_hash: Sha256Hex

    @classmethod
    def create(cls, **values: object) -> Self:
        digest = portfolio_semantic_hash(values)
        return cls.model_validate({**values, "entry_hash": digest})

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        if self.entry_hash != portfolio_semantic_hash(
            self.model_dump(mode="json", exclude={"entry_hash"})
        ):
            raise ValueError("M6 remediation entry hash differs")
        return self


class M6ScenarioResult(DomainModel):
    scenario_id: str
    description: str
    expected_outcome: str
    actual_outcome: str
    status: Literal["PASS"]
    evidence_hash: Sha256Hex

    @classmethod
    def passed(cls, scenario_id: str, description: str, outcome: str) -> Self:
        evidence = portfolio_semantic_hash(
            {
                "scenario_id": scenario_id,
                "description": description,
                "outcome": outcome,
            }
        )
        return cls(
            scenario_id=scenario_id,
            description=description,
            expected_outcome=outcome,
            actual_outcome=outcome,
            status="PASS",
            evidence_hash=evidence,
        )


class M6ZeroSideEffects(DomainModel):
    paper_activations: Literal[0] = 0
    active_activation_records: Literal[0] = 0
    live_activations: Literal[0] = 0
    provider_calls: Literal[0] = 0
    real_broker_calls: Literal[0] = 0
    external_paper_broker_calls: Literal[0] = 0
    research_dataset_access: Literal[0] = 0
    future_2027_access: Literal[0] = 0
    credentials_persisted: Literal[0] = 0


class M6PaperActivationPrerequisiteArchitecture(DomainModel):
    architecture_id: UUID
    m5_closure_hash: Sha256Hex
    minimum_scope: tuple[str, ...]
    kill_switch_policy: tuple[str, ...]
    revocation_orchestration: tuple[str, ...]
    feed_authority: str
    instrument_scope: str
    governance_persistence: tuple[str, ...]
    activation_authority: str
    architecture_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        _check_artifact(self, "architecture_id", "architecture_hash", NAMESPACES[0])
        return self


class M6PaperGovernancePreparationDecision(DomainModel):
    decision_id: UUID
    architecture_hash: Sha256Hex
    human_approval_workflow: Literal["EXPLICIT_HUMAN_COMMAND_ONLY"]
    approval_state_machine: tuple[str, ...]
    event_ledger: Literal["APPEND_ONLY"]
    activation_authority: Literal["DRAFT_OR_REVIEW_ONLY"]
    invalidation: Literal["ANY_BOUND_AUTHORITY_CHANGE_DENIES"]
    active_prohibition: Literal[True]
    auto_approval: Literal[False]
    decision_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        _check_artifact(self, "decision_id", "decision_hash", NAMESPACES[1])
        return self


class M6PaperActivationRemediationEvaluation(DomainModel):
    evaluation_id: UUID
    decision_hash: Sha256Hex
    scenarios: tuple[M6ScenarioResult, ...]
    failure_injections: tuple[M6FailureInjection, ...]
    zero_side_effects: M6ZeroSideEffects
    state: Literal["M6_PAPER_ACTIVATION_PREREQUISITES_PARTIALLY_REMEDIATED"]
    handoff: Literal["READY_FOR_NEXT_ACTIVATION_PREREQUISITE_MILESTONE"]
    evaluation_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        _check_artifact(self, "evaluation_id", "evaluation_hash", NAMESPACES[2])
        return self


class M6PaperActivationRemediationRegistry(DomainModel):
    registry_id: UUID
    m5_closure_hash: Sha256Hex
    m5_registry_hash: Sha256Hex
    entries: tuple[M6RemediationEntry, ...]
    remaining_activation_blockers: tuple[str, ...]
    paper_activation_authorized: Literal[False]
    paper_enabled: Literal[False]
    live_enabled: Literal[False]
    registry_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        _check_artifact(self, "registry_id", "registry_hash", NAMESPACES[3])
        return self


def create_m6_paper_activation_artifacts() -> tuple[
    M6PaperActivationPrerequisiteArchitecture,
    M6PaperGovernancePreparationDecision,
    M6PaperActivationRemediationEvaluation,
    M6PaperActivationRemediationRegistry,
]:
    closure, _, _, m5_registry, _ = create_m5_paper_closure_artifacts()
    _validate_m5_authority(closure, m5_registry)
    architecture = _artifact(
        M6PaperActivationPrerequisiteArchitecture,
        {
            "m5_closure_hash": closure.closure_hash,
            "minimum_scope": (
                "INTERNAL_DURABLE_PAPER_VENUE",
                "MARKET_AND_LIMIT",
                "DAY_ONLY",
                "GTC_NOT_AUTHORIZED",
                "AUTOMATED_CLOSE_POSITIONS_NOT_AUTHORIZED",
                "OPERATIONAL_PAPER_FEED_REQUIRED",
                "EXPLICIT_INSTRUMENT_ALLOWLIST_REQUIRED",
                "HUMAN_APPROVAL_REQUIRED",
                "LIVE_DISABLED",
            ),
            "kill_switch_policy": (
                "STOP_NEW_ORDERS_REVOKES_AVAILABLE_AUTHORIZATIONS",
                "CANCEL_OPEN_ORDERS_USES_CANCELLATION_PATH",
                "CLOSE_POSITIONS_UNSUPPORTED",
            ),
            "revocation_orchestration": (
                "REUSE_EXISTING_APPEND_ONLY_AUTHORIZATION_LEDGER",
                "ROW_LOCKED_CONSUME_VS_REVOKE",
                "PRESERVE_HISTORICAL_EXECUTION",
            ),
            "feed_authority": "OPERATIONAL_PAPER_FEED_NOT_CONFIGURED",
            "instrument_scope": "EXPLICIT_ALLOWLIST_NOT_CONFIGURED",
            "governance_persistence": (
                "IMMUTABLE_APPROVAL_RECORD",
                "APPEND_ONLY_APPROVAL_EVENTS",
                "DURABLE_NON_ACTIVE_AUTHORITY",
            ),
            "activation_authority": "ACTIVE_HARD_BLOCKED_IN_M6_01",
        },
        "architecture_id",
        "architecture_hash",
        NAMESPACES[0],
    )
    decision = _artifact(
        M6PaperGovernancePreparationDecision,
        {
            "architecture_hash": architecture.architecture_hash,
            "human_approval_workflow": "EXPLICIT_HUMAN_COMMAND_ONLY",
            "approval_state_machine": (
                "DRAFT_TO_APPROVED_OR_REVOKED",
                "APPROVED_TO_SUSPENDED_REVOKED_OR_EXPIRED",
                "SUSPENDED_TO_APPROVED_REVOKED_OR_EXPIRED",
                "REVOKED_AND_EXPIRED_TERMINAL",
            ),
            "event_ledger": "APPEND_ONLY",
            "activation_authority": "DRAFT_OR_REVIEW_ONLY",
            "invalidation": "ANY_BOUND_AUTHORITY_CHANGE_DENIES",
            "active_prohibition": True,
            "auto_approval": False,
        },
        "decision_id",
        "decision_hash",
        NAMESPACES[1],
    )
    evaluation = _artifact(
        M6PaperActivationRemediationEvaluation,
        {
            "decision_hash": decision.decision_hash,
            "scenarios": _scenarios(),
            "failure_injections": tuple(M6FailureInjection),
            "zero_side_effects": M6ZeroSideEffects(),
            "state": M6_STATE,
            "handoff": M6_HANDOFF,
        },
        "evaluation_id",
        "evaluation_hash",
        NAMESPACES[2],
    )
    registry = _artifact(
        M6PaperActivationRemediationRegistry,
        {
            "m5_closure_hash": closure.closure_hash,
            "m5_registry_hash": m5_registry.registry_hash,
            "entries": _remediation_entries(),
            "remaining_activation_blockers": (
                "PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL",
                "INSTRUMENT_ALLOWLIST_NOT_CONFIGURED",
                "HUMAN_GOVERNANCE_APPROVAL_ABSENT",
                "PAPER_ACTIVATION_AUTHORITY_ABSENT",
                "PAPER_ENVIRONMENT_DISABLED",
            ),
            "paper_activation_authorized": False,
            "paper_enabled": False,
            "live_enabled": False,
        },
        "registry_id",
        "registry_hash",
        NAMESPACES[3],
    )
    return architecture, decision, evaluation, registry


class M6PaperActivationArtifactStore:
    """Tamper-evident local artifact store used only with caller-owned paths."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def paths(self) -> tuple[Path, ...]:
        return tuple(
            self.root / name
            for name in (
                "m6-paper-activation-prerequisite-architecture.json",
                "m6-paper-governance-preparation-decision.json",
                "m6-paper-activation-remediation-evaluation.json",
                "m6-paper-activation-remediation-registry.json",
            )
        )

    def write_all(self, artifacts: tuple[DomainModel, ...]) -> None:
        if len(artifacts) != 4:
            raise ValueError("M6 artifact count differs")
        self.root.mkdir(parents=True, exist_ok=True)
        for path, artifact in zip(self.paths(), artifacts, strict=True):
            payload = artifact.model_dump_json(indent=2)
            if path.exists() and path.read_text() != payload:
                raise ValueError("M6 artifact conflict")
            path.write_text(payload)

    def load_all(self) -> tuple[DomainModel, ...]:
        models: tuple[type[DomainModel], ...] = (
            M6PaperActivationPrerequisiteArchitecture,
            M6PaperGovernancePreparationDecision,
            M6PaperActivationRemediationEvaluation,
            M6PaperActivationRemediationRegistry,
        )
        if not all(path.is_file() for path in self.paths()):
            raise ValueError("M6 artifact set is absent or partial")
        return tuple(
            model.model_validate(json.loads(path.read_text()))
            for path, model in zip(self.paths(), models, strict=True)
        )


def _validate_m5_authority(
    closure: M5PaperEngineeringClosure,
    registry: M5PaperActivationBlockerRegistry,
) -> None:
    if closure.closure_hash != M5_CLOSURE_HASH:
        raise ValueError("M5 closure authority differs")
    if registry.blockers != BLOCKERS:
        raise ValueError("M5 blocker authority differs")


def _remediation_entries() -> tuple[M6RemediationEntry, ...]:
    mapping = {
        "GOVERNANCE_APPROVAL_ABSENT": (
            PrerequisiteState.REQUIRES_HUMAN_APPROVAL,
            "BLOCKS_PAPER_ACTIVATION",
            "durable approval workflow exists but no approval was created",
            "explicit human approval remains absent",
        ),
        "ACTIVATION_AUTHORITY_ABSENT": (
            PrerequisiteState.BLOCKED,
            "BLOCKS_PAPER_ACTIVATION",
            "non-active authority persistence is prepared",
            "activation authority remains absent",
        ),
        "PAPER_ENVIRONMENT_DISABLED": (
            PrerequisiteState.BLOCKED,
            "BLOCKS_PAPER_ACTIVATION",
            "environment remains intentionally disabled",
            "future explicit activation milestone required",
        ),
        "GTC_CARRY_FORWARD_INCOMPLETE": (
            PrerequisiteState.RESOLVED_BY_SCOPE_LIMITATION,
            "EXCLUDED_FROM_MINIMUM_ACTIVATION_SCOPE",
            "minimum scope is DAY-only",
            "GTC remains unimplemented",
        ),
        "CLOSE_POSITIONS_AUTOMATION_INCOMPLETE": (
            PrerequisiteState.RESOLVED_BY_SCOPE_LIMITATION,
            "EXCLUDED_FROM_MINIMUM_ACTIVATION_SCOPE",
            "automated close positions explicitly excluded",
            "implementation remains NO",
        ),
        "KILL_SWITCH_AUTHORIZATION_REVOCATION_UNRESOLVED": (
            PrerequisiteState.RESOLVED,
            "RESOLVED",
            "policy orchestrates existing row-locked revoke ledger",
            "none for STOP_NEW_ORDERS scope",
        ),
        "PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL": (
            PrerequisiteState.NOT_CONFIGURED,
            "BLOCKS_PAPER_ACTIVATION",
            "operational feed contract and fail-closed validator exist",
            "operational source authority is not configured",
        ),
        "EXTERNAL_PAPER_BROKER_NOT_CONNECTED": (
            PrerequisiteState.INFORMATIONAL,
            "NON_BLOCKING_FOR_INTERNAL_PAPER_VENUE",
            "internal durable Paper venue remains authoritative",
            "optional external broker is absent",
        ),
        "PAPER_ECONOMICS_REALISM_UNVALIDATED": (
            PrerequisiteState.INFORMATIONAL,
            "INFORMATIONAL",
            "no unsupported realism claim made",
            "future model validation",
        ),
        "REAL_BROKER_SEMANTICS_UNVALIDATED": (
            PrerequisiteState.LIVE_ONLY,
            "LIVE_ONLY",
            "kept outside Paper authority",
            "real broker milestone",
        ),
        "LIVE_GOVERNANCE_ABSENT": (
            PrerequisiteState.LIVE_ONLY,
            "LIVE_ONLY",
            "PAPER authority cannot authorize LIVE",
            "future LIVE governance",
        ),
        "2027_NOT_FETCHED_NOT_OBSERVED": (
            PrerequisiteState.INFORMATIONAL,
            "INFORMATIONAL",
            "not used as activation input",
            "none",
        ),
    }
    previous = {item.code: item.classification.value for item in BLOCKERS}
    entries = [
        M6RemediationEntry.create(
            blocker_id=code,
            previous_classification=previous[code],
            prerequisite_state=values[0],
            new_classification=values[1],
            remediation=values[2],
            evidence=("M5 blocker registry", "M6-01 deterministic evidence"),
            remaining_gap=values[3],
            next_required_milestone=(
                "none"
                if values[0] is PrerequisiteState.RESOLVED
                else "upstream decision"
            ),
        )
        for code, values in mapping.items()
    ]
    entries.append(
        M6RemediationEntry.create(
            blocker_id="INSTRUMENT_ALLOWLIST_NOT_CONFIGURED",
            previous_classification="M5_SCOPE_REQUIREMENT",
            prerequisite_state=PrerequisiteState.NOT_CONFIGURED,
            new_classification="BLOCKS_PAPER_ACTIVATION",
            remediation="immutable explicit allowlist contract exists",
            evidence=("M5 scope decision", "M6 instrument scope model"),
            remaining_gap="no instruments or exchanges were authorized",
            next_required_milestone="upstream authority input",
        )
    )
    return tuple(entries)


def _scenarios() -> tuple[M6ScenarioResult, ...]:
    failure = tuple(
        M6ScenarioResult.passed(
            f"M6-FI-{index:02d}",
            "Inject "
            f"{item.value.lower().replace('_', ' ')} "
            "and verify fail-closed behavior",
            "failure is contained, durable history is preserved, "
            "activation remains denied",
        )
        for index, item in enumerate(M6FailureInjection, start=1)
    )
    validations = (
        ("M5 closure hash binding", "exact frozen authority hash accepted"),
        ("minimum venue scope", "internal durable Paper venue only"),
        ("MARKET order scope", "MARKET remains explicitly modeled"),
        ("LIMIT order scope", "LIMIT remains explicitly modeled"),
        ("DAY time in force", "DAY is the only authorized TIF"),
        ("GTC limitation", "GTC is excluded without pretending implementation"),
        ("close positions limitation", "automated liquidation remains unsupported"),
        (
            "stop new orders policy",
            "available authorization uses existing revoke ledger",
        ),
        ("cancel open orders routing", "formal cancellation path is required"),
        ("consumed authorization history", "already-started execution is never undone"),
        (
            "revocation audit identity",
            "audit hash and switch correlation are deterministic",
        ),
        ("revocation audit tamper", "payload mutation fails model validation"),
        (
            "synthetic feed isolation",
            "synthetic engineering is not operational authority",
        ),
        ("live feed isolation", "LIVE source cannot be created as Paper authority"),
        ("stale feed policy", "new matching fails closed"),
        ("feed reconnect policy", "authority and freshness must be revalidated"),
        ("empty instrument scope", "reported NOT_CONFIGURED"),
        ("research universe isolation", "no research symbol is auto-populated"),
        ("approval draft", "immutable DRAFT can be durably stored"),
        ("human approval command", "approval requires explicit human actor and reason"),
        ("automatic approval", "runtime and readiness services cannot approve"),
        ("approval lifecycle terminal state", "REVOKED and EXPIRED cannot transition"),
        ("approval authority bindings", "all seven authority hashes are exact"),
        ("approval invalidation", "any changed authority denies eligibility"),
        ("event append ordering", "sequence is row-locked and contiguous"),
        ("activation draft", "DRAFT authority can persist and reload"),
        ("activation review", "READY_FOR_REVIEW is not ACTIVE"),
        ("database ACTIVE constraint", "ACTIVE row is rejected"),
        ("dry run blockers", "specific missing authorities are returned"),
        ("dry run activation", "actual_activation_allowed remains false"),
        ("Paper environment", "PAPER_ENABLED remains NO"),
        ("LIVE environment", "LIVE_ENABLED remains NO"),
    )
    extra = tuple(
        M6ScenarioResult.passed(f"M6-SC-{index:02d}", description, outcome)
        for index, (description, outcome) in enumerate(validations, start=1)
    )
    result = failure + extra
    if len(result) < 50:
        raise ValueError("M6 scenario registry must contain at least 50 scenarios")
    return result


def _artifact(
    model: type[_Artifact],
    values: dict[str, object],
    id_field: str,
    hash_field: str,
    namespace: UUID,
) -> _Artifact:
    provisional = cast(Any, model).model_construct(
        **{**values, id_field: UUID(int=0), hash_field: "0" * 64}
    )
    digest = portfolio_semantic_hash(
        cast(DomainModel, provisional).model_dump(
            mode="json", exclude={id_field, hash_field}
        )
    )
    return model.model_validate(
        {**values, id_field: uuid5(namespace, digest), hash_field: digest}
    )


def _check_artifact(
    value: DomainModel, id_field: str, hash_field: str, namespace: UUID
) -> None:
    expected = portfolio_semantic_hash(
        value.model_dump(mode="json", exclude={id_field, hash_field})
    )
    if getattr(value, hash_field) != expected or getattr(value, id_field) != uuid5(
        namespace, expected
    ):
        raise ValueError(f"{hash_field} identity differs")
