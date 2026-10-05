"""Immutable M5-06 Paper operational-readiness and governance models."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator
from typing_extensions import Self

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.enums import KillSwitch

_Model = TypeVar("_Model", bound=DomainModel)

NAMESPACES = tuple(
    UUID(value)
    for value in (
        "334bfb15-d5b3-53fd-b930-b423047c82ea",
        "54a93a2a-a7dc-521f-8800-8df9f0284145",
        "d44e6faf-0c95-5679-a115-7d0e12232ec2",
        "e771f17c-9853-502d-af3e-3a01047038be",
        "df5700ea-97a3-5d08-a12e-0e4bc7e2de7d",
        "2b18f6e7-39ae-54ae-bfdf-b49de3a08143",
        "7ba31fde-8b74-5f8d-8f45-edb7906a2adf",
        "b9d02106-48c0-5212-98bf-c7a7b4463f6d",
        "b2834114-3d68-5304-84a4-5bc9a1455714",
        "bedfa5fb-e426-532d-ae8a-35fc753a841a",
        "e1e274d2-9c29-5cda-ae3a-15b2cc5f1a6f",
        "4cf3132a-c56f-54de-bc22-c21237b79db6",
    )
)


class PaperComponentStatus(StrEnum):
    READY = "READY"
    DEGRADED = "DEGRADED"
    BLOCKED = "BLOCKED"
    NOT_AUTHORIZED = "NOT_AUTHORIZED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class PaperOperationalReadinessStatus(StrEnum):
    READY_FOR_PAPER_ACTIVATION_REVIEW = "READY_FOR_PAPER_ACTIVATION_REVIEW"
    DEGRADED = "DEGRADED"
    RECOVERY_REQUIRED = "RECOVERY_REQUIRED"
    RECONCILIATION_REQUIRED = "RECONCILIATION_REQUIRED"
    BLOCKED = "BLOCKED"
    NOT_AUTHORIZED = "NOT_AUTHORIZED"


class PaperHealthStatus(StrEnum):
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    UNAVAILABLE = "UNAVAILABLE"


class PaperGovernanceApprovalStatus(StrEnum):
    NOT_AUTHORIZED = "NOT_AUTHORIZED"
    APPROVED = "APPROVED"
    SUSPENDED = "SUSPENDED"
    REVOKED = "REVOKED"
    EXPIRED = "EXPIRED"


class PaperActivationGateDecision(StrEnum):
    ALLOWED = "ALLOWED"
    DENIED = "DENIED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class PaperOperatorCommand(StrEnum):
    REQUEST_START = "REQUEST_START"
    REQUEST_PAUSE = "REQUEST_PAUSE"
    REQUEST_RESUME = "REQUEST_RESUME"
    REQUEST_STOP = "REQUEST_STOP"
    REQUEST_RECONCILIATION = "REQUEST_RECONCILIATION"
    REQUEST_RECOVERY_CHECK = "REQUEST_RECOVERY_CHECK"
    REQUEST_SESSION_CLOSE = "REQUEST_SESSION_CLOSE"


class PaperOperatorResult(StrEnum):
    ACCEPTED_FOR_FORMAL_SERVICE = "ACCEPTED_FOR_FORMAL_SERVICE"
    BLOCKED = "BLOCKED"
    DUPLICATE = "DUPLICATE"


class PaperChecklistStatus(StrEnum):
    PASS = "PASS"
    WARNING = "WARNING"
    BLOCKED = "BLOCKED"


class PaperAlertSeverity(StrEnum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class PaperIncidentCategory(StrEnum):
    DATABASE = "DATABASE"
    CACHE = "CACHE"
    ADAPTER = "ADAPTER"
    RUNTIME = "RUNTIME"
    VENUE = "VENUE"
    RECONCILIATION = "RECONCILIATION"
    RECOVERY = "RECOVERY"
    INTEGRITY = "INTEGRITY"
    GOVERNANCE = "GOVERNANCE"
    MARKET_AUTHORITY = "MARKET_AUTHORITY"


class PaperIncidentLifecycle(StrEnum):
    OPEN = "OPEN"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"


class PaperAuthorityBundle(DomainModel):
    account_hash: Sha256Hex
    venue_hash: Sha256Hex
    execution_policy_hash: Sha256Hex
    model_set_hash: Sha256Hex
    market_authority_hash: Sha256Hex
    runtime_policy_hash: Sha256Hex

    @property
    def authority_hash(self) -> Sha256Hex:
        return portfolio_semantic_hash(self.model_dump(mode="json"))


class PaperReadinessItem(DomainModel):
    component: NonEmptyStr
    status: PaperComponentStatus
    required: bool = True
    reason: NonEmptyStr


class PaperHealthSnapshot(DomainModel):
    process: PaperHealthStatus
    database: PaperHealthStatus
    cache: PaperHealthStatus
    adapter: PaperHealthStatus
    health_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        process: PaperHealthStatus,
        database: PaperHealthStatus,
        cache: PaperHealthStatus,
        adapter: PaperHealthStatus,
    ) -> PaperHealthSnapshot:
        return _finish(
            cls,
            {
                "process": process,
                "database": database,
                "cache": cache,
                "adapter": adapter,
            },
            None,
            "health_hash",
            NAMESPACES[0],
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, None, "health_hash", NAMESPACES[0])
        return self


class PaperGovernanceState(DomainModel):
    governance_id: UUID
    version: NonEmptyStr
    environment_target: Literal["PAPER"]
    approval_status: PaperGovernanceApprovalStatus
    effective_from: UtcDateTime | None = None
    expires_at: UtcDateTime | None = None
    authorities: PaperAuthorityBundle
    human_approver_reference: NonEmptyStr | None = None
    governance_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        version: str,
        approval_status: PaperGovernanceApprovalStatus,
        authorities: PaperAuthorityBundle,
        effective_from: UtcDateTime | None = None,
        expires_at: UtcDateTime | None = None,
        human_approver_reference: str | None = None,
    ) -> PaperGovernanceState:
        if approval_status is PaperGovernanceApprovalStatus.APPROVED and not (
            effective_from and human_approver_reference
        ):
            raise ValueError(
                "approved governance shape requires explicit human approval"
            )
        if expires_at and effective_from and expires_at <= effective_from:
            raise ValueError("governance expiry must follow effective time")
        return _finish(
            cls,
            {
                "version": version,
                "environment_target": "PAPER",
                "approval_status": approval_status,
                "effective_from": effective_from,
                "expires_at": expires_at,
                "authorities": authorities,
                "human_approver_reference": human_approver_reference,
            },
            "governance_id",
            "governance_hash",
            NAMESPACES[1],
        )

    @model_validator(mode="after")
    def validate_governance(self) -> Self:
        _check(self, "governance_id", "governance_hash", NAMESPACES[1])
        return self


class PaperOperationalReadinessEvaluation(DomainModel):
    evaluation_id: UUID
    components: tuple[PaperReadinessItem, ...] = Field(min_length=16)
    authorities: PaperAuthorityBundle
    governance_hash: Sha256Hex
    governance_status: PaperGovernanceApprovalStatus
    recovery_required: bool
    reconciliation_required: bool
    active_kill_switches: tuple[KillSwitch, ...]
    status: PaperOperationalReadinessStatus
    blockers: tuple[NonEmptyStr, ...]
    warnings: tuple[NonEmptyStr, ...]
    paper_activation_authorized: Literal[False]
    paper_enabled: Literal[False]
    live_enabled: Literal[False]
    evaluation_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        _check(self, "evaluation_id", "evaluation_hash", NAMESPACES[2])
        if self.paper_activation_authorized or self.paper_enabled or self.live_enabled:
            raise ValueError("M5-06 cannot activate PAPER or LIVE")
        return self


class PaperActivationGateResult(DomainModel):
    gate_result_id: UUID
    readiness_hash: Sha256Hex
    governance_hash: Sha256Hex
    requested_authority_hash: Sha256Hex
    decision: PaperActivationGateDecision
    blockers: tuple[NonEmptyStr, ...]
    actual_activation_performed: Literal[False]
    result_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        _check(self, "gate_result_id", "result_hash", NAMESPACES[3])
        if self.decision is PaperActivationGateDecision.ALLOWED:
            raise ValueError("M5-06 activation gate cannot allow actual activation")
        return self


class PaperOperatorControl(DomainModel):
    control_id: UUID
    operator_id: NonEmptyStr
    command: PaperOperatorCommand
    target_runtime_id: UUID | None = None
    target_session_id: UUID | None = None
    requested_at: UtcDateTime
    authority_snapshot_hash: Sha256Hex
    reason: NonEmptyStr
    control_hash: Sha256Hex

    @classmethod
    def create(cls, **values: object) -> PaperOperatorControl:
        if (
            values.get("target_runtime_id") is None
            and values.get("target_session_id") is None
        ):
            raise ValueError("operator request requires a runtime or session target")
        return _finish(
            cls,
            values,
            "control_id",
            "control_hash",
            NAMESPACES[4],
        )

    @model_validator(mode="after")
    def validate_control(self) -> Self:
        _check(self, "control_id", "control_hash", NAMESPACES[4])
        return self


class PaperOperatorAuditRecord(DomainModel):
    audit_id: UUID
    control_id: UUID
    operator_id: NonEmptyStr
    command: PaperOperatorCommand
    target_runtime_id: UUID | None
    target_session_id: UUID | None
    requested_at: UtcDateTime
    authority_snapshot_hash: Sha256Hex
    result: PaperOperatorResult
    reason: NonEmptyStr
    formal_service: NonEmptyStr
    direct_persistence_mutation: Literal[False]
    audit_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        control: PaperOperatorControl,
        *,
        result: PaperOperatorResult,
        reason: str,
        formal_service: str,
    ) -> PaperOperatorAuditRecord:
        return _finish(
            cls,
            {
                "control_id": control.control_id,
                "operator_id": control.operator_id,
                "command": control.command,
                "target_runtime_id": control.target_runtime_id,
                "target_session_id": control.target_session_id,
                "requested_at": control.requested_at,
                "authority_snapshot_hash": control.authority_snapshot_hash,
                "result": result,
                "reason": reason,
                "formal_service": formal_service,
                "direct_persistence_mutation": False,
            },
            "audit_id",
            "audit_hash",
            NAMESPACES[5],
        )

    @model_validator(mode="after")
    def validate_audit(self) -> Self:
        _check(self, "audit_id", "audit_hash", NAMESPACES[5])
        return self


class PaperOperationalMetrics(DomainModel):
    open_orders: int = Field(ge=0)
    pending_events: int = Field(ge=0)
    blocked_events: int = Field(ge=0)
    reconciliation_count: int = Field(ge=0)
    recovery_required_count: int = Field(ge=0)
    fills: int = Field(ge=0)
    trades: int = Field(ge=0)
    rejected_submissions: int = Field(ge=0)
    ambiguous_operations: int = Field(ge=0)


class PaperOperationalSnapshot(DomainModel):
    snapshot_id: UUID
    captured_at: UtcDateTime
    readiness_hash: Sha256Hex
    governance_hash: Sha256Hex
    runtime_status: NonEmptyStr
    venue_status: NonEmptyStr
    market_session_status: NonEmptyStr
    accounting_sequence: int = Field(ge=0)
    active_kill_switches: tuple[KillSwitch, ...]
    database_status: PaperHealthStatus
    cache_status: PaperHealthStatus
    adapter_status: PaperHealthStatus
    metrics: PaperOperationalMetrics
    snapshot_hash: Sha256Hex

    @classmethod
    def create(cls, **values: object) -> PaperOperationalSnapshot:
        return _finish(
            cls,
            values,
            "snapshot_id",
            "snapshot_hash",
            NAMESPACES[6],
        )

    @model_validator(mode="after")
    def validate_snapshot(self) -> Self:
        _check(self, "snapshot_id", "snapshot_hash", NAMESPACES[6])
        return self


class PaperOperationalAlert(DomainModel):
    alert_id: UUID
    severity: PaperAlertSeverity
    category: PaperIncidentCategory
    reason_code: NonEmptyStr
    affected_identity_hashes: tuple[Sha256Hex, ...]
    execution_blocked: bool
    alert_hash: Sha256Hex

    @classmethod
    def create(cls, **values: object) -> PaperOperationalAlert:
        return _finish(cls, values, "alert_id", "alert_hash", NAMESPACES[7])

    @model_validator(mode="after")
    def validate_alert(self) -> Self:
        _check(self, "alert_id", "alert_hash", NAMESPACES[7])
        critical_blockers = {
            PaperIncidentCategory.DATABASE,
            PaperIncidentCategory.INTEGRITY,
            PaperIncidentCategory.GOVERNANCE,
            PaperIncidentCategory.RECONCILIATION,
        }
        if self.category in critical_blockers and (
            self.severity is not PaperAlertSeverity.CRITICAL
            or not self.execution_blocked
        ):
            raise ValueError("critical operational condition must block execution")
        return self


class PaperOperationalIncident(DomainModel):
    incident_id: UUID
    severity: PaperAlertSeverity
    category: PaperIncidentCategory
    lifecycle: PaperIncidentLifecycle
    affected_identity_hashes: tuple[Sha256Hex, ...]
    detected_at: UtcDateTime
    execution_allowed: bool
    required_action: NonEmptyStr
    incident_hash: Sha256Hex

    @classmethod
    def create(cls, **values: object) -> PaperOperationalIncident:
        return _finish(cls, values, "incident_id", "incident_hash", NAMESPACES[8])

    @model_validator(mode="after")
    def validate_incident(self) -> Self:
        _check(self, "incident_id", "incident_hash", NAMESPACES[8])
        if self.severity is PaperAlertSeverity.CRITICAL and self.execution_allowed:
            raise ValueError("critical incident cannot allow execution")
        return self


class PaperChecklistItem(DomainModel):
    sequence: int = Field(gt=0)
    check: NonEmptyStr
    status: PaperChecklistStatus
    reason: NonEmptyStr


class PaperStartupReadinessResult(DomainModel):
    result_id: UUID
    checks: tuple[PaperChecklistItem, ...] = Field(min_length=13, max_length=13)
    blockers: tuple[NonEmptyStr, ...]
    warnings: tuple[NonEmptyStr, ...]
    authorization_state: PaperGovernanceApprovalStatus
    activation_allowed: Literal[False]
    result_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        _check(self, "result_id", "result_hash", NAMESPACES[9])
        if tuple(item.sequence for item in self.checks) != tuple(range(1, 14)):
            raise ValueError("startup checklist sequence differs")
        return self


class PaperShutdownReadinessResult(DomainModel):
    result_id: UUID
    checks: tuple[PaperChecklistItem, ...] = Field(min_length=10, max_length=10)
    blockers: tuple[NonEmptyStr, ...]
    warnings: tuple[NonEmptyStr, ...]
    auto_cancel_orders: Literal[False]
    durable_facts_preserved: Literal[True]
    result_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        _check(self, "result_id", "result_hash", NAMESPACES[10])
        if tuple(item.sequence for item in self.checks) != tuple(range(1, 11)):
            raise ValueError("shutdown checklist sequence differs")
        return self


class PaperEmergencyStopPlan(DomainModel):
    plan_id: UUID
    active_kill_switches: tuple[KillSwitch, ...]
    steps: tuple[NonEmptyStr, ...]
    cancellation_via_formal_path: Literal[True]
    close_positions_automation_status: Literal[
        "PAPER_CLOSE_POSITIONS_AUTOMATION_NOT_IMPLEMENTED"
    ]
    deletes_economic_facts: Literal[False]
    plan_hash: Sha256Hex

    @classmethod
    def create(
        cls, *, active_kill_switches: tuple[KillSwitch, ...]
    ) -> PaperEmergencyStopPlan:
        return _finish(
            cls,
            {
                "active_kill_switches": active_kill_switches,
                "steps": (
                    "STOP_NEW_ORDER_INTAKE",
                    "PRESERVE_DURABLE_FACTS",
                    "STOP_UNSAFE_MATCHING",
                    "RECONCILE_VENUE_AMBIGUITY",
                    "REQUEST_CANCELLATION_THROUGH_FORMAL_PATH_IF_AUTHORIZED",
                    "APPEND_OPERATOR_AUDIT",
                ),
                "cancellation_via_formal_path": True,
                "close_positions_automation_status": (
                    "PAPER_CLOSE_POSITIONS_AUTOMATION_NOT_IMPLEMENTED"
                ),
                "deletes_economic_facts": False,
            },
            "plan_id",
            "plan_hash",
            NAMESPACES[11],
        )

    @model_validator(mode="after")
    def validate_plan(self) -> Self:
        _check(self, "plan_id", "plan_hash", NAMESPACES[11])
        return self


class PaperActivationAuthority(DomainModel):
    """Future activation contract; M5-06 cannot create an enabled authority."""

    activation_id: UUID
    governance_hash: Sha256Hex
    authorities: PaperAuthorityBundle
    effective_from: UtcDateTime
    expires_at: UtcDateTime | None = None
    human_approver_reference: NonEmptyStr
    activation_enabled: Literal[False]
    activation_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_contract(self) -> Self:
        if self.expires_at and self.expires_at <= self.effective_from:
            raise ValueError("activation expiry must follow effective time")
        _check(self, "activation_id", "activation_hash", NAMESPACES[0])
        return self


class PaperActivationDryRunResult(DomainModel):
    dry_run_id: UUID
    readiness_hash: Sha256Hex
    governance_hash: Sha256Hex
    authority_hash: Sha256Hex
    blockers: tuple[NonEmptyStr, ...]
    warnings: tuple[NonEmptyStr, ...]
    would_allow_activation: bool
    actual_activation_performed: Literal[False]
    paper_enabled: Literal[False]
    live_enabled: Literal[False]
    result_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_dry_run(self) -> Self:
        _check(self, "dry_run_id", "result_hash", NAMESPACES[1])
        return self


def finish_operational_model(
    model: type[_Model],
    values: dict[str, object],
    *,
    id_field: str,
    hash_field: str,
    namespace: UUID,
) -> _Model:
    return _finish(model, values, id_field, hash_field, namespace)


def _finish(
    model: type[_Model],
    values: dict[str, object],
    id_field: str | None,
    hash_field: str,
    namespace: UUID,
) -> _Model:
    excluded = {hash_field}
    constructed = {**values, hash_field: "0" * 64}
    if id_field is not None:
        constructed[id_field] = UUID(int=0)
        excluded.add(id_field)
    provisional = cast(Any, model).model_construct(**constructed)
    digest = portfolio_semantic_hash(
        cast(DomainModel, provisional).model_dump(mode="json", exclude=excluded)
    )
    finished = {**values, hash_field: digest}
    if id_field is not None:
        finished[id_field] = uuid5(namespace, digest)
    return model.model_validate(finished)


def _check(
    value: DomainModel,
    id_field: str | None,
    hash_field: str,
    namespace: UUID,
) -> None:
    excluded = {hash_field}
    if id_field is not None:
        excluded.add(id_field)
    expected = portfolio_semantic_hash(value.model_dump(mode="json", exclude=excluded))
    if getattr(value, hash_field) != expected:
        raise ValueError(f"{hash_field} differs")
    if id_field is not None and getattr(value, id_field) != uuid5(namespace, expected):
        raise ValueError(f"{id_field} differs")
