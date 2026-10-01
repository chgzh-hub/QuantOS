"""Execution-wide recovery analysis, integrity, replay, and readiness models."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import model_validator
from pydantic_core import to_jsonable_python

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import UtcDateTime
from quantos.portfolio.models import portfolio_semantic_hash

SNAPSHOT_NAMESPACE = UUID("82b5facb-95b7-5a5f-9f98-48d0cbbf3ba9")
PLAN_NAMESPACE = UUID("6b0847b1-41ac-57af-b32d-f26b77c4fb7f")
AUDIT_NAMESPACE = UUID("9d531bd1-5780-502a-a006-b03e5814f20f")
READINESS_NAMESPACE = UUID("c96b374a-9209-54c8-a6e8-b2bd17733762")

_Model = TypeVar("_Model", bound=DomainModel)


class ExecutionRecoveryClassification(StrEnum):
    CONSISTENT = "CONSISTENT"
    INCOMPLETE_LOCAL_TRANSACTION = "INCOMPLETE_LOCAL_TRANSACTION"
    SUBMISSION_RECONCILIATION_REQUIRED = "SUBMISSION_RECONCILIATION_REQUIRED"
    FILL_RECONCILIATION_REQUIRED = "FILL_RECONCILIATION_REQUIRED"
    CANCEL_RECONCILIATION_REQUIRED = "CANCEL_RECONCILIATION_REQUIRED"
    ACCOUNTING_RECONCILIATION_REQUIRED = "ACCOUNTING_RECONCILIATION_REQUIRED"
    AUTHORIZATION_REEVALUATION_REQUIRED = "AUTHORIZATION_REEVALUATION_REQUIRED"
    INTEGRITY_FAILURE = "INTEGRITY_FAILURE"
    MANUAL_REVIEW_REQUIRED = "MANUAL_REVIEW_REQUIRED"
    BLOCKED = "BLOCKED"


class ExecutionRecoveryAction(StrEnum):
    NO_ACTION = "NO_ACTION"
    RESUME_LOCAL_TRANSACTION = "RESUME_LOCAL_TRANSACTION"
    RECONCILE_SUBMISSION = "RECONCILE_SUBMISSION"
    FETCH_MISSING_FILLS = "FETCH_MISSING_FILLS"
    RECONCILE_CANCEL = "RECONCILE_CANCEL"
    REPLAY_ACCOUNTING = "REPLAY_ACCOUNTING"
    RECHECK_AUTHORIZATION = "RECHECK_AUTHORIZATION"
    REBUILD_LOCAL_SNAPSHOT = "REBUILD_LOCAL_SNAPSHOT"
    MANUAL_REVIEW_REQUIRED = "MANUAL_REVIEW_REQUIRED"
    BLOCK_EXECUTION = "BLOCK_EXECUTION"


class ExecutionDegradedMode(StrEnum):
    NORMAL = "NORMAL"
    DATABASE_DEGRADED = "DATABASE_DEGRADED"
    CACHE_DEGRADED = "CACHE_DEGRADED"
    BROKER_ADAPTER_DEGRADED = "BROKER_ADAPTER_DEGRADED"
    RECONCILIATION_REQUIRED = "RECONCILIATION_REQUIRED"
    BLOCKED = "BLOCKED"


class ExecutionReadinessStatus(StrEnum):
    READY = "READY"
    NOT_READY = "NOT_READY"


class ExecutionReplayDivergence(StrEnum):
    EXECUTION_CHAIN_REPLAY_DIVERGENCE = "EXECUTION_CHAIN_REPLAY_DIVERGENCE"
    ORDER_REPLAY_DIVERGENCE = "ORDER_REPLAY_DIVERGENCE"
    SUBMISSION_REPLAY_DIVERGENCE = "SUBMISSION_REPLAY_DIVERGENCE"
    FILL_REPLAY_DIVERGENCE = "FILL_REPLAY_DIVERGENCE"
    ACCOUNTING_REPLAY_DIVERGENCE = "ACCOUNTING_REPLAY_DIVERGENCE"


class OrphanDetectionStatus(StrEnum):
    PREVENTED_BY_SCHEMA = "PREVENTED_BY_SCHEMA"
    DETECTED = "DETECTED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class ExecutionRecoveryLookup(DomainModel):
    """Exactly one supported execution-chain lookup identity."""

    authorization_id: UUID | None = None
    execution_request_id: UUID | None = None
    execution_attempt_id: UUID | None = None
    order_id: UUID | None = None
    client_order_id: str | None = None

    @model_validator(mode="after")
    def validate_lookup(self) -> Self:
        values = (
            self.authorization_id,
            self.execution_request_id,
            self.execution_attempt_id,
            self.order_id,
            self.client_order_id,
        )
        if sum(value is not None for value in values) != 1:
            raise ValueError("exactly one execution recovery identity is required")
        return self


class ExecutionChainFacts(DomainModel):
    """Typed durable identities and hashes for one execution chain."""

    authorization_id: UUID
    authorization_status: str
    authorization_hash: Sha256Hex
    execution_request_id: UUID | None = None
    execution_request_hash: Sha256Hex | None = None
    execution_attempt_id: UUID | None = None
    attempt_hash: Sha256Hex | None = None
    order_id: UUID | None = None
    order_hash: Sha256Hex | None = None
    order_status: str | None = None
    ordered_quantity: str | None = None
    filled_quantity: str | None = None
    order_link_hash: Sha256Hex | None = None
    client_order_id: str | None = None
    submission_state: str | None = None
    submission_hash: Sha256Hex | None = None
    broker_order_id: str | None = None
    broker_link_hash: Sha256Hex | None = None
    fill_hashes: tuple[Sha256Hex, ...] = ()
    fill_quantities: tuple[str, ...] = ()
    fill_commissions: tuple[str, ...] = ()
    trade_ids: tuple[UUID, ...] = ()
    trade_hashes: tuple[Sha256Hex, ...] = ()
    trade_quantities: tuple[str, ...] = ()
    trade_commissions: tuple[str, ...] = ()
    trade_link_hashes: tuple[Sha256Hex, ...] = ()
    accounting_transition_ids: tuple[UUID, ...] = ()
    accounting_transition_hashes: tuple[Sha256Hex, ...] = ()
    accounting_state_hash: Sha256Hex | None = None
    cancel_state: str | None = None
    cancel_hash: Sha256Hex | None = None
    reconciliation_state: str | None = None
    reconciliation_hash: Sha256Hex | None = None
    lifecycle_hashes: tuple[Sha256Hex, ...] = ()
    durable_facts_hash: Sha256Hex

    @classmethod
    def create(cls, **values: object) -> ExecutionChainFacts:
        body = dict(values)
        provisional = cast(Any, cls).model_construct(
            **{**body, "durable_facts_hash": "0" * 64}
        )
        body["durable_facts_hash"] = portfolio_semantic_hash(
            provisional.model_dump(mode="json", exclude={"durable_facts_hash"})
        )
        return cls.model_validate(body)

    @model_validator(mode="after")
    def validate_facts(self) -> Self:
        expected = portfolio_semantic_hash(
            self.model_dump(mode="json", exclude={"durable_facts_hash"})
        )
        if self.durable_facts_hash != expected:
            raise ValueError("execution durable facts hash differs")
        paired = (
            (self.execution_request_id, self.execution_request_hash),
            (self.execution_attempt_id, self.attempt_hash),
            (self.order_id, self.order_hash),
        )
        if any((identity is None) != (digest is None) for identity, digest in paired):
            raise ValueError("execution identity/hash pair is incomplete")
        return self


class ExecutionRecoverySnapshot(DomainModel):
    recovery_snapshot_id: UUID
    chain_identity: str
    facts: ExecutionChainFacts
    classification: ExecutionRecoveryClassification
    detected_issues: tuple[str, ...]
    inspected_at: UtcDateTime
    recovery_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        facts: ExecutionChainFacts,
        classification: ExecutionRecoveryClassification,
        detected_issues: tuple[str, ...],
        inspected_at: datetime,
    ) -> ExecutionRecoverySnapshot:
        values: dict[str, object] = {
            "chain_identity": f"authorization:{facts.authorization_id}",
            "facts": facts,
            "classification": classification,
            "detected_issues": detected_issues,
            "inspected_at": inspected_at,
        }
        return _finalize(
            cls,
            values,
            "recovery_snapshot",
            SNAPSHOT_NAMESPACE,
            hash_field="recovery_hash",
        )

    @model_validator(mode="after")
    def validate_snapshot(self) -> Self:
        _validate(
            self,
            "recovery_snapshot",
            SNAPSHOT_NAMESPACE,
            hash_field="recovery_hash",
        )
        return self


class ExecutionRecoveryPlan(DomainModel):
    recovery_plan_id: UUID
    recovery_snapshot_id: UUID
    chain_identity: str
    detected_issues: tuple[str, ...]
    durable_facts_hash: Sha256Hex
    required_actions: tuple[ExecutionRecoveryAction, ...]
    automatic_safe_actions: tuple[ExecutionRecoveryAction, ...]
    reconciliation_actions: tuple[ExecutionRecoveryAction, ...]
    manual_review_required: bool
    execution_allowed: bool
    plan_hash: Sha256Hex

    @classmethod
    def create(cls, snapshot: ExecutionRecoverySnapshot) -> ExecutionRecoveryPlan:
        actions = _actions(snapshot.classification, snapshot.detected_issues)
        safe = tuple(
            action
            for action in actions
            if action
            in {
                ExecutionRecoveryAction.NO_ACTION,
                ExecutionRecoveryAction.RESUME_LOCAL_TRANSACTION,
                ExecutionRecoveryAction.REBUILD_LOCAL_SNAPSHOT,
                ExecutionRecoveryAction.REPLAY_ACCOUNTING,
            }
        )
        reconciliation = tuple(
            action
            for action in actions
            if action
            in {
                ExecutionRecoveryAction.RECONCILE_SUBMISSION,
                ExecutionRecoveryAction.FETCH_MISSING_FILLS,
                ExecutionRecoveryAction.RECONCILE_CANCEL,
                ExecutionRecoveryAction.RECHECK_AUTHORIZATION,
            }
        )
        values: dict[str, object] = {
            "recovery_snapshot_id": snapshot.recovery_snapshot_id,
            "chain_identity": snapshot.chain_identity,
            "detected_issues": snapshot.detected_issues,
            "durable_facts_hash": snapshot.facts.durable_facts_hash,
            "required_actions": actions,
            "automatic_safe_actions": safe,
            "reconciliation_actions": reconciliation,
            "manual_review_required": ExecutionRecoveryAction.MANUAL_REVIEW_REQUIRED
            in actions,
            "execution_allowed": snapshot.classification
            is ExecutionRecoveryClassification.CONSISTENT,
        }
        return _finalize(
            cls, values, "recovery_plan", PLAN_NAMESPACE, hash_field="plan_hash"
        )

    @model_validator(mode="after")
    def validate_plan(self) -> Self:
        if self.execution_allowed != (
            self.required_actions == (ExecutionRecoveryAction.NO_ACTION,)
        ):
            raise ValueError("execution recovery plan allowance differs")
        _validate(self, "recovery_plan", PLAN_NAMESPACE, hash_field="plan_hash")
        return self


class ExecutionRecoveryAuditRecord(DomainModel):
    recovery_audit_id: UUID
    recovery_plan_id: UUID
    chain_identity: str
    issue: str
    action: ExecutionRecoveryAction
    result: str
    affected_identities: tuple[str, ...]
    timestamp: UtcDateTime
    audit_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        plan: ExecutionRecoveryPlan,
        issue: str,
        action: ExecutionRecoveryAction,
        result: str,
        affected_identities: tuple[str, ...],
        timestamp: datetime,
    ) -> ExecutionRecoveryAuditRecord:
        values: dict[str, object] = {
            "recovery_plan_id": plan.recovery_plan_id,
            "chain_identity": plan.chain_identity,
            "issue": issue,
            "action": action,
            "result": result,
            "affected_identities": affected_identities,
            "timestamp": timestamp,
        }
        return _finalize(
            cls, values, "recovery_audit", AUDIT_NAMESPACE, hash_field="audit_hash"
        )

    @model_validator(mode="after")
    def validate_audit(self) -> Self:
        _validate(self, "recovery_audit", AUDIT_NAMESPACE, hash_field="audit_hash")
        return self


class ExecutionDependencyState(DomainModel):
    portfolio_risk_ready: bool = True
    authorization_ledger_available: bool = True
    execution_database_available: bool = True
    lifecycle_integrity_valid: bool = True
    unresolved_submission: bool = False
    unresolved_fill: bool = False
    unresolved_cancel: bool = False
    adapter_available: bool = True
    environment_authorized: bool = False
    cache_available: bool = True


class ExecutionReadinessEvaluation(DomainModel):
    readiness_id: UUID
    dependencies: ExecutionDependencyState
    mode: ExecutionDegradedMode
    status: ExecutionReadinessStatus
    reasons: tuple[str, ...]
    application_health_may_be_healthy: Literal[True]
    paper_enabled: Literal[False]
    live_enabled: Literal[False]
    evaluated_at: UtcDateTime
    readiness_hash: Sha256Hex

    @classmethod
    def evaluate(
        cls, *, dependencies: ExecutionDependencyState, evaluated_at: datetime
    ) -> ExecutionReadinessEvaluation:
        reasons = _readiness_reasons(dependencies)
        mode = _mode(dependencies, reasons)
        values: dict[str, object] = {
            "dependencies": dependencies,
            "mode": mode,
            "status": (
                ExecutionReadinessStatus.READY
                if not reasons
                else ExecutionReadinessStatus.NOT_READY
            ),
            "reasons": reasons,
            "application_health_may_be_healthy": True,
            "paper_enabled": False,
            "live_enabled": False,
            "evaluated_at": evaluated_at,
        }
        return _finalize(cls, values, "readiness", READINESS_NAMESPACE)

    @model_validator(mode="after")
    def validate_readiness(self) -> Self:
        if self.status is ExecutionReadinessStatus.READY and self.reasons:
            raise ValueError("ready execution state contains blockers")
        _validate(self, "readiness", READINESS_NAMESPACE)
        return self


class ExecutionChainIntegrityChecker:
    """Fail-closed cross-layer checks over immutable durable facts."""

    def validate(self, facts: ExecutionChainFacts) -> tuple[str, ...]:
        issues: list[str] = []
        if (
            facts.execution_attempt_id is not None
            and facts.execution_request_id is None
        ):
            issues.append("ATTEMPT_WITHOUT_REQUEST")
        if facts.order_id is not None and facts.execution_attempt_id is None:
            issues.append("ORDER_WITHOUT_ATTEMPT")
        if facts.order_id is not None and facts.order_link_hash is None:
            issues.append("ORDER_LINK_MISSING")
        if facts.submission_hash is not None and facts.order_id is None:
            issues.append("SUBMISSION_WITHOUT_ORDER")
        if facts.broker_link_hash is not None and facts.submission_hash is None:
            issues.append("BROKER_LINK_WITHOUT_SUBMISSION")
        if facts.fill_hashes and facts.broker_link_hash is None:
            issues.append("FILL_WITHOUT_BROKER_LINK")
        if len(facts.fill_hashes) != len(facts.trade_ids):
            issues.append("FILL_TRADE_CARDINALITY_MISMATCH")
        if len(facts.trade_ids) != len(facts.trade_link_hashes):
            issues.append("TRADE_LINK_CARDINALITY_MISMATCH")
        if len(facts.trade_ids) != len(facts.accounting_transition_ids):
            issues.append("TRADE_ACCOUNTING_CARDINALITY_MISMATCH")
        if facts.fill_quantities != facts.trade_quantities:
            issues.append("FILL_TRADE_QUANTITY_MISMATCH")
        if facts.fill_commissions != facts.trade_commissions:
            issues.append("COMMISSION_MISMATCH")
        if facts.filled_quantity is not None and facts.trade_quantities:
            from decimal import Decimal

            if Decimal(facts.filled_quantity) != sum(
                (Decimal(value) for value in facts.trade_quantities), Decimal("0")
            ):
                issues.append("ORDER_CUMULATIVE_FILL_MISMATCH")
        if facts.cancel_state == "ambiguous":
            issues.append("CANCEL_RECONCILIATION_REQUIRED")
        if facts.submission_state == "ambiguous":
            issues.append("SUBMISSION_RECONCILIATION_REQUIRED")
        return tuple(issues)

    def replay(
        self, facts: ExecutionChainFacts
    ) -> tuple[ExecutionReplayDivergence, ...]:
        issues = self.validate(facts)
        divergences: list[ExecutionReplayDivergence] = []
        if any("ORDER" in issue for issue in issues):
            divergences.append(ExecutionReplayDivergence.ORDER_REPLAY_DIVERGENCE)
        if any("SUBMISSION" in issue or "BROKER_LINK" in issue for issue in issues):
            divergences.append(ExecutionReplayDivergence.SUBMISSION_REPLAY_DIVERGENCE)
        if any("FILL" in issue or "TRADE" in issue for issue in issues):
            divergences.append(ExecutionReplayDivergence.FILL_REPLAY_DIVERGENCE)
        if any("ACCOUNTING" in issue or "COMMISSION" in issue for issue in issues):
            divergences.append(ExecutionReplayDivergence.ACCOUNTING_REPLAY_DIVERGENCE)
        if issues and not divergences:
            divergences.append(
                ExecutionReplayDivergence.EXECUTION_CHAIN_REPLAY_DIVERGENCE
            )
        return tuple(dict.fromkeys(divergences))


class ExecutionRecoveryCoordinator:
    """Analysis-first coordinator; it never invokes a broker adapter."""

    def __init__(self, checker: ExecutionChainIntegrityChecker | None = None) -> None:
        self._checker = checker or ExecutionChainIntegrityChecker()

    def inspect(
        self, *, facts: ExecutionChainFacts, inspected_at: datetime
    ) -> tuple[ExecutionRecoverySnapshot, ExecutionRecoveryPlan]:
        issue_list = list(self._checker.validate(facts))
        if (
            facts.authorization_status == "consumed"
            and facts.execution_attempt_id is None
        ):
            issue_list.append("CONSUMED_WITHOUT_EXECUTION_FACT")
        elif facts.execution_attempt_id is not None and facts.order_id is None:
            issue_list.append("ATTEMPT_READY_NO_ORDER")
        issues = tuple(issue_list)
        classification = _classification(facts, issues)
        snapshot = ExecutionRecoverySnapshot.create(
            facts=facts,
            classification=classification,
            detected_issues=issues,
            inspected_at=inspected_at,
        )
        return snapshot, ExecutionRecoveryPlan.create(snapshot)


def _classification(
    facts: ExecutionChainFacts, issues: tuple[str, ...]
) -> ExecutionRecoveryClassification:
    if "TRADE_ACCOUNTING_CARDINALITY_MISMATCH" in issues:
        return ExecutionRecoveryClassification.ACCOUNTING_RECONCILIATION_REQUIRED
    if "FILL_TRADE_CARDINALITY_MISMATCH" in issues:
        return ExecutionRecoveryClassification.FILL_RECONCILIATION_REQUIRED
    if any("TAMPER" in issue or "MISMATCH" in issue for issue in issues):
        return ExecutionRecoveryClassification.INTEGRITY_FAILURE
    if "SUBMISSION_RECONCILIATION_REQUIRED" in issues:
        return ExecutionRecoveryClassification.SUBMISSION_RECONCILIATION_REQUIRED
    if "CANCEL_RECONCILIATION_REQUIRED" in issues:
        return ExecutionRecoveryClassification.CANCEL_RECONCILIATION_REQUIRED
    if (
        facts.authorization_status == "consumed" and facts.execution_attempt_id is None
    ) or (facts.execution_attempt_id is not None and facts.order_id is None):
        return ExecutionRecoveryClassification.INCOMPLETE_LOCAL_TRANSACTION
    if facts.authorization_status not in {"available", "consumed"}:
        return ExecutionRecoveryClassification.AUTHORIZATION_REEVALUATION_REQUIRED
    return ExecutionRecoveryClassification.CONSISTENT


def _actions(
    classification: ExecutionRecoveryClassification,
    issues: tuple[str, ...] = (),
) -> tuple[ExecutionRecoveryAction, ...]:
    if (
        classification is ExecutionRecoveryClassification.INCOMPLETE_LOCAL_TRANSACTION
        and "CONSUMED_WITHOUT_EXECUTION_FACT" in issues
    ):
        return (
            ExecutionRecoveryAction.MANUAL_REVIEW_REQUIRED,
            ExecutionRecoveryAction.BLOCK_EXECUTION,
        )
    mapping = {
        ExecutionRecoveryClassification.CONSISTENT: (
            ExecutionRecoveryAction.NO_ACTION,
        ),
        ExecutionRecoveryClassification.INCOMPLETE_LOCAL_TRANSACTION: (
            ExecutionRecoveryAction.RESUME_LOCAL_TRANSACTION,
            ExecutionRecoveryAction.BLOCK_EXECUTION,
        ),
        ExecutionRecoveryClassification.SUBMISSION_RECONCILIATION_REQUIRED: (
            ExecutionRecoveryAction.RECONCILE_SUBMISSION,
            ExecutionRecoveryAction.BLOCK_EXECUTION,
        ),
        ExecutionRecoveryClassification.FILL_RECONCILIATION_REQUIRED: (
            ExecutionRecoveryAction.FETCH_MISSING_FILLS,
            ExecutionRecoveryAction.BLOCK_EXECUTION,
        ),
        ExecutionRecoveryClassification.CANCEL_RECONCILIATION_REQUIRED: (
            ExecutionRecoveryAction.RECONCILE_CANCEL,
            ExecutionRecoveryAction.BLOCK_EXECUTION,
        ),
        ExecutionRecoveryClassification.ACCOUNTING_RECONCILIATION_REQUIRED: (
            ExecutionRecoveryAction.REPLAY_ACCOUNTING,
            ExecutionRecoveryAction.BLOCK_EXECUTION,
        ),
        ExecutionRecoveryClassification.AUTHORIZATION_REEVALUATION_REQUIRED: (
            ExecutionRecoveryAction.RECHECK_AUTHORIZATION,
            ExecutionRecoveryAction.BLOCK_EXECUTION,
        ),
        ExecutionRecoveryClassification.INTEGRITY_FAILURE: (
            ExecutionRecoveryAction.MANUAL_REVIEW_REQUIRED,
            ExecutionRecoveryAction.BLOCK_EXECUTION,
        ),
        ExecutionRecoveryClassification.MANUAL_REVIEW_REQUIRED: (
            ExecutionRecoveryAction.MANUAL_REVIEW_REQUIRED,
            ExecutionRecoveryAction.BLOCK_EXECUTION,
        ),
        ExecutionRecoveryClassification.BLOCKED: (
            ExecutionRecoveryAction.BLOCK_EXECUTION,
        ),
    }
    return mapping[classification]


def _readiness_reasons(state: ExecutionDependencyState) -> tuple[str, ...]:
    checks = (
        (state.portfolio_risk_ready, "PORTFOLIO_RISK_NOT_READY"),
        (state.authorization_ledger_available, "AUTHORIZATION_LEDGER_UNAVAILABLE"),
        (state.execution_database_available, "EXECUTION_DATABASE_UNAVAILABLE"),
        (state.lifecycle_integrity_valid, "LIFECYCLE_INTEGRITY_FAILURE"),
        (not state.unresolved_submission, "SUBMISSION_RECONCILIATION_REQUIRED"),
        (not state.unresolved_fill, "FILL_RECONCILIATION_REQUIRED"),
        (not state.unresolved_cancel, "CANCEL_RECONCILIATION_REQUIRED"),
        (state.adapter_available, "BROKER_ADAPTER_UNAVAILABLE"),
        (state.environment_authorized, "ENVIRONMENT_NOT_AUTHORIZED"),
    )
    return tuple(reason for passed, reason in checks if not passed)


def _mode(
    state: ExecutionDependencyState, reasons: tuple[str, ...]
) -> ExecutionDegradedMode:
    if not state.execution_database_available:
        return ExecutionDegradedMode.DATABASE_DEGRADED
    if any("RECONCILIATION" in reason for reason in reasons):
        return ExecutionDegradedMode.RECONCILIATION_REQUIRED
    if not state.adapter_available:
        return ExecutionDegradedMode.BROKER_ADAPTER_DEGRADED
    if not state.cache_available and not reasons:
        return ExecutionDegradedMode.CACHE_DEGRADED
    if reasons:
        return ExecutionDegradedMode.BLOCKED
    return ExecutionDegradedMode.NORMAL


def _finalize(
    model: type[_Model],
    values: dict[str, object],
    prefix: str,
    namespace: UUID,
    *,
    hash_field: str | None = None,
) -> _Model:
    digest = portfolio_semantic_hash(to_jsonable_python(values))
    body = dict(values)
    body[hash_field or f"{prefix}_hash"] = digest
    body[f"{prefix}_id"] = uuid5(namespace, digest)
    return model.model_validate(body)


def _validate(
    model: DomainModel,
    prefix: str,
    namespace: UUID,
    *,
    hash_field: str | None = None,
) -> None:
    data = model.model_dump(mode="json")
    identity = data.pop(f"{prefix}_id")
    digest = data.pop(hash_field or f"{prefix}_hash")
    expected = portfolio_semantic_hash(data)
    if digest != expected or identity != str(uuid5(namespace, expected)):
        raise ValueError(f"{prefix} identity differs")
