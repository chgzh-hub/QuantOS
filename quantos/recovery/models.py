"""Immutable M3-07 recovery, reconciliation, integrity, and readiness models."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.models import Trade
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import SemanticVersion, Sha256Hex
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.portfolio.accounting_models import (
    PortfolioAccountingState,
    PortfolioTradeTransition,
    TradeAccountingContext,
    TradeAccountingPolicy,
)
from quantos.portfolio.models import PortfolioValuation, portfolio_semantic_hash
from quantos.risk.authorization import RiskAuthorizationRecord

RECOVERY_SNAPSHOT_NAMESPACE = UUID("f46be00e-6378-5c31-b426-ed5802346b88")
RECOVERY_POLICY_NAMESPACE = UUID("b3558415-df37-540f-ac97-e80ef7b9ea01")
RECONCILIATION_NAMESPACE = UUID("3b59f582-8058-537f-951b-66ee1e97ebd5")
RECOVERY_PLAN_NAMESPACE = UUID("59d865b1-79bf-54d4-bb33-464315f7942f")
READINESS_NAMESPACE = UUID("c48a7451-7239-5074-b204-50d9ebc18eb0")

_Hashed = TypeVar("_Hashed", bound=DomainModel)


class ReconciliationOutcome(StrEnum):
    CONSISTENT = "consistent"
    REEVALUATION_REQUIRED = "reevaluation_required"
    AUTHORIZATION_STALE = "authorization_stale"
    LEDGER_INCOMPLETE = "ledger_incomplete"
    PORTFOLIO_STATE_MISMATCH = "portfolio_state_mismatch"
    VALUATION_STATE_MISMATCH = "valuation_state_mismatch"
    POLICY_MISMATCH = "policy_mismatch"
    OPERATIONAL_STATE_MISMATCH = "operational_state_mismatch"
    RECOVERY_BLOCKED = "recovery_blocked"
    ACCOUNTING_REPLAY_DIVERGENCE = "accounting_replay_divergence"
    VALUATION_REBUILD_DIVERGENCE = "valuation_rebuild_divergence"


class RecoveryAction(StrEnum):
    NO_ACTION = "no_action"
    RELOAD_FROM_DURABLE_STATE = "reload_from_durable_state"
    REBUILD_VALUATION = "rebuild_valuation"
    RISK_REEVALUATION_REQUIRED = "risk_reevaluation_required"
    REVOKE_STALE_AUTHORIZATION = "revoke_stale_authorization"
    MANUAL_REVIEW_REQUIRED = "manual_review_required"
    BLOCK_EXECUTION = "block_execution"


class RecoveryMode(StrEnum):
    NORMAL = "normal"
    RISK_LEDGER_DEGRADED = "risk_ledger_degraded"
    PORTFOLIO_RECOVERY_DEGRADED = "portfolio_recovery_degraded"
    BLOCKED = "blocked"


class RecoveryReadinessStatus(StrEnum):
    READY = "ready"
    NOT_READY = "not_ready"


class RecoveryEligibilityStatus(StrEnum):
    FUTURE_HANDOFF_ELIGIBLE = "future_handoff_eligible"
    AUTHORIZATION_LEDGER_UNAVAILABLE = "authorization_ledger_unavailable"
    RECOVERY_INCOMPLETE = "recovery_incomplete"
    RECONCILIATION_REQUIRED = "reconciliation_required"


class LedgerIntegrityStatus(StrEnum):
    VALID = "valid"
    LEDGER_INCOMPLETE = "ledger_incomplete"
    HASH_MISMATCH = "hash_mismatch"
    INVALID_DECISION_MAPPING = "invalid_decision_mapping"
    INVALID_EVENT_SEQUENCE = "invalid_event_sequence"
    PAYLOAD_INVALID = "payload_invalid"


class OrphanAttemptStatus(StrEnum):
    PREVENTED_BY_SCHEMA = "prevented_by_schema"
    LEDGER_INCOMPLETE = "ledger_incomplete"


class RecoveryFault(StrEnum):
    DB_UNAVAILABLE_BEFORE_AUTHORIZATION_LOOKUP = (
        "db_unavailable_before_authorization_lookup"
    )
    DB_FAILURE_DURING_TRANSACTION = "db_failure_during_transaction"
    DB_CONNECTION_LOST_AFTER_COMMIT = "db_connection_lost_after_commit"
    REDIS_UNAVAILABLE = "redis_unavailable"
    IN_MEMORY_CACHE_WIPED = "in_memory_cache_wiped"
    REPOSITORY_RESTART = "repository_restart"
    SERVICE_RESTART = "service_restart"
    STALE_PORTFOLIO_AUTHORITY = "stale_portfolio_authority"
    STALE_VALUATION_AUTHORITY = "stale_valuation_authority"
    EFFECTIVE_POLICY_CHANGED = "effective_policy_changed"
    OPERATIONAL_STATE_CHANGED = "operational_state_changed"
    MISSING_AUDIT_ROW_ATTEMPT = "missing_audit_row_attempt"
    MISSING_AUTHORIZATION_EVENT_ATTEMPT = "missing_authorization_event_attempt"
    DUPLICATE_RECOVERY_ATTEMPT = "duplicate_recovery_attempt"
    TAMPERED_HASH_PAYLOAD = "tampered_hash_payload"


class PortfolioRecoverySnapshot(DomainModel):
    recovery_snapshot_id: UUID
    portfolio_id: UUID
    accounting_state_id: UUID
    accounting_state_hash: Sha256Hex
    sequence: int
    applied_trade_ledger_hash: Sha256Hex
    cash: str
    position_facts_hash: Sha256Hex
    realized_pnl: str
    cumulative_commission: str
    recovery_timestamp: UtcDateTime
    state: PortfolioAccountingState
    recovery_snapshot_hash: Sha256Hex

    @classmethod
    def create(
        cls, state: PortfolioAccountingState, *, recovery_timestamp: datetime
    ) -> PortfolioRecoverySnapshot:
        values: dict[str, object] = {
            "portfolio_id": state.portfolio_id,
            "accounting_state_id": state.state_id,
            "accounting_state_hash": state.state_hash,
            "sequence": state.sequence,
            "applied_trade_ledger_hash": portfolio_semantic_hash(
                [item.model_dump(mode="json") for item in state.applied_trades]
            ),
            "cash": str(state.cash),
            "position_facts_hash": portfolio_semantic_hash(
                [item.model_dump(mode="json") for item in state.positions]
            ),
            "realized_pnl": str(state.realized_pnl),
            "cumulative_commission": str(state.cumulative_commission),
            "recovery_timestamp": recovery_timestamp,
            "state": state,
        }
        return _finalize(
            cls, values, "recovery_snapshot", RECOVERY_SNAPSHOT_NAMESPACE
        )

    @model_validator(mode="after")
    def validate_snapshot(self) -> Self:
        if (
            self.accounting_state_id != self.state.state_id
            or self.accounting_state_hash != self.state.state_hash
            or self.sequence != self.state.sequence
            or self.cash != str(self.state.cash)
            or self.realized_pnl != str(self.state.realized_pnl)
            or self.cumulative_commission != str(self.state.cumulative_commission)
        ):
            raise ValueError("portfolio recovery snapshot economic facts differ")
        expected = _hash(
            self, {"recovery_snapshot_id", "recovery_snapshot_hash"}
        )
        if self.recovery_snapshot_hash != expected or (
            self.recovery_snapshot_id
            != uuid5(RECOVERY_SNAPSHOT_NAMESPACE, expected)
        ):
            raise ValueError("portfolio recovery snapshot identity differs")
        return self


class DurableAccountingTransitionFact(DomainModel):
    portfolio_id: UUID
    sequence: int
    prior_state_id: UUID
    resulting_state_id: UUID
    trade: Trade
    context: TradeAccountingContext
    policy: TradeAccountingPolicy
    transition: PortfolioTradeTransition


class DurableAccountingHistory(DomainModel):
    initial_state: PortfolioAccountingState
    latest_state: PortfolioAccountingState
    states: tuple[PortfolioAccountingState, ...]
    transitions: tuple[DurableAccountingTransitionFact, ...]

    @model_validator(mode="after")
    def validate_history(self) -> Self:
        if (
            not self.states
            or self.states[0] != self.initial_state
            or self.states[-1] != self.latest_state
            or tuple(item.sequence for item in self.states)
            != tuple(range(len(self.states)))
            or tuple(item.sequence for item in self.transitions)
            != tuple(range(1, len(self.transitions) + 1))
            or len(self.states) != len(self.transitions) + 1
        ):
            raise ValueError("durable accounting history is not contiguous")
        return self


class RecoveryPolicyRule(DomainModel):
    issue: ReconciliationOutcome
    actions: tuple[RecoveryAction, ...]
    executable: bool
    reevaluation_required: bool
    human_intervention_required: bool


class PortfolioRiskRecoveryPolicy(DomainModel):
    recovery_policy_id: UUID
    version: SemanticVersion
    authority: Literal["SYNTHETIC_TEST_ONLY"]
    issue_actions: tuple[RecoveryPolicyRule, ...]
    fail_safe_behavior: Literal["BLOCK_EXECUTION_WHEN_UNCERTAIN"]
    stale_authorization_handling: Literal[
        "REEVALUATE_OR_EXPLICIT_TYPED_REVOCATION"
    ]
    corruption_handling: Literal["BLOCK_AND_REQUIRE_MANUAL_REVIEW"]
    dependency_outage_behavior: Literal["NOT_READY_AND_NOT_ELIGIBLE"]
    historical_rewrite: Literal["FORBIDDEN"]
    kill_switch_revocation_policy: Literal[
        "KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED"
    ]
    created_at: UtcDateTime
    recovery_policy_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls, *, created_at: datetime
    ) -> PortfolioRiskRecoveryPolicy:
        rules = tuple(
            RecoveryPolicyRule(
                issue=issue,
                actions=(
                    (RecoveryAction.NO_ACTION,)
                    if issue is ReconciliationOutcome.CONSISTENT
                    else _actions_for_issue(issue)
                ),
                executable=issue is ReconciliationOutcome.CONSISTENT,
                reevaluation_required=issue
                in {
                    ReconciliationOutcome.REEVALUATION_REQUIRED,
                    ReconciliationOutcome.AUTHORIZATION_STALE,
                    ReconciliationOutcome.PORTFOLIO_STATE_MISMATCH,
                    ReconciliationOutcome.VALUATION_STATE_MISMATCH,
                    ReconciliationOutcome.POLICY_MISMATCH,
                    ReconciliationOutcome.OPERATIONAL_STATE_MISMATCH,
                },
                human_intervention_required=issue
                in {
                    ReconciliationOutcome.LEDGER_INCOMPLETE,
                    ReconciliationOutcome.RECOVERY_BLOCKED,
                    ReconciliationOutcome.ACCOUNTING_REPLAY_DIVERGENCE,
                    ReconciliationOutcome.VALUATION_REBUILD_DIVERGENCE,
                },
            )
            for issue in ReconciliationOutcome
        )
        values: dict[str, object] = {
            "version": "1.0.0",
            "authority": "SYNTHETIC_TEST_ONLY",
            "issue_actions": rules,
            "fail_safe_behavior": "BLOCK_EXECUTION_WHEN_UNCERTAIN",
            "stale_authorization_handling": (
                "REEVALUATE_OR_EXPLICIT_TYPED_REVOCATION"
            ),
            "corruption_handling": "BLOCK_AND_REQUIRE_MANUAL_REVIEW",
            "dependency_outage_behavior": "NOT_READY_AND_NOT_ELIGIBLE",
            "historical_rewrite": "FORBIDDEN",
            "kill_switch_revocation_policy": (
                "KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED"
            ),
            "created_at": created_at,
        }
        return _finalize(
            cls, values, "recovery_policy", RECOVERY_POLICY_NAMESPACE
        )

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        if tuple(item.issue for item in self.issue_actions) != tuple(
            ReconciliationOutcome
        ):
            raise ValueError("recovery policy issue registry differs")
        expected = _hash(self, {"recovery_policy_id", "recovery_policy_hash"})
        if self.recovery_policy_hash != expected or self.recovery_policy_id != uuid5(
            RECOVERY_POLICY_NAMESPACE, expected
        ):
            raise ValueError("recovery policy identity differs")
        return self


class ReconciliationAuthority(DomainModel):
    current_accounting_state_hash: Sha256Hex
    current_valuation_hash: Sha256Hex
    risk_context_accounting_state_hash: Sha256Hex
    risk_context_valuation_hash: Sha256Hex
    effective_policy_hash: Sha256Hex
    operational_state_hash: Sha256Hex


class PortfolioRiskReconciliation(DomainModel):
    reconciliation_id: UUID
    authorization_id: UUID
    durable_accounting_state_hash: Sha256Hex
    durable_valuation_hash: Sha256Hex
    current_authority: ReconciliationAuthority
    bound_authority_hash: Sha256Hex
    ledger_complete: bool
    issues: tuple[ReconciliationOutcome, ...]
    outcome: ReconciliationOutcome
    executable: bool
    evaluated_at: UtcDateTime
    reconciliation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        authorization: RiskAuthorizationRecord,
        durable_accounting_state_hash: str,
        durable_valuation_hash: str,
        current_authority: ReconciliationAuthority,
        ledger_complete: bool,
        evaluated_at: datetime,
    ) -> PortfolioRiskReconciliation:
        issues = _reconciliation_issues(
            authorization=authorization,
            durable_accounting_state_hash=durable_accounting_state_hash,
            durable_valuation_hash=durable_valuation_hash,
            current=current_authority,
            ledger_complete=ledger_complete,
        )
        outcome = issues[0] if issues else ReconciliationOutcome.CONSISTENT
        values: dict[str, object] = {
            "authorization_id": authorization.authorization_id,
            "durable_accounting_state_hash": durable_accounting_state_hash,
            "durable_valuation_hash": durable_valuation_hash,
            "current_authority": current_authority,
            "bound_authority_hash": portfolio_semantic_hash(
                authorization.authority_identity.model_dump(mode="json")
            ),
            "ledger_complete": ledger_complete,
            "issues": issues,
            "outcome": outcome,
            "executable": outcome is ReconciliationOutcome.CONSISTENT,
            "evaluated_at": evaluated_at,
        }
        return _finalize(cls, values, "reconciliation", RECONCILIATION_NAMESPACE)

    @model_validator(mode="after")
    def validate_reconciliation(self) -> Self:
        if self.executable != (
            self.outcome is ReconciliationOutcome.CONSISTENT
        ):
            raise ValueError("reconciliation execution boundary differs")
        expected = _hash(self, {"reconciliation_id", "reconciliation_hash"})
        if self.reconciliation_hash != expected or self.reconciliation_id != uuid5(
            RECONCILIATION_NAMESPACE, expected
        ):
            raise ValueError("reconciliation identity differs")
        return self


class RecoveryPlan(DomainModel):
    recovery_plan_id: UUID
    reconciliation_id: UUID
    detected_issues: tuple[ReconciliationOutcome, ...]
    current_authority_hash: Sha256Hex
    durable_authority_hash: Sha256Hex
    required_actions: tuple[RecoveryAction, ...]
    executable: bool
    reevaluation_required: bool
    human_intervention_required: bool
    policy_hash: Sha256Hex
    recovery_plan_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        reconciliation: PortfolioRiskReconciliation,
        policy: PortfolioRiskRecoveryPolicy,
    ) -> RecoveryPlan:
        rule_by_issue = {item.issue: item for item in policy.issue_actions}
        selected = tuple(
            rule_by_issue[item]
            for item in (
                reconciliation.issues
                or (ReconciliationOutcome.CONSISTENT,)
            )
        )
        actions = tuple(
            dict.fromkeys(
                action for rule in selected for action in rule.actions
            )
        )
        values: dict[str, object] = {
            "reconciliation_id": reconciliation.reconciliation_id,
            "detected_issues": reconciliation.issues,
            "current_authority_hash": portfolio_semantic_hash(
                reconciliation.current_authority.model_dump(mode="json")
            ),
            "durable_authority_hash": reconciliation.bound_authority_hash,
            "required_actions": actions,
            "executable": all(item.executable for item in selected),
            "reevaluation_required": any(
                item.reevaluation_required for item in selected
            ),
            "human_intervention_required": any(
                item.human_intervention_required for item in selected
            ),
            "policy_hash": policy.recovery_policy_hash,
        }
        return _finalize(cls, values, "recovery_plan", RECOVERY_PLAN_NAMESPACE)

    @model_validator(mode="after")
    def validate_plan(self) -> Self:
        if (
            not self.executable
            and RecoveryAction.BLOCK_EXECUTION not in self.required_actions
        ):
            raise ValueError("non-executable recovery plan must block execution")
        expected = _hash(self, {"recovery_plan_id", "recovery_plan_hash"})
        if self.recovery_plan_hash != expected or self.recovery_plan_id != uuid5(
            RECOVERY_PLAN_NAMESPACE, expected
        ):
            raise ValueError("recovery plan identity differs")
        return self


class RiskLedgerIntegrityIssue(DomainModel):
    status: LedgerIntegrityStatus
    record_type: NonEmptyStr
    record_id: NonEmptyStr
    reason_code: NonEmptyStr


class RiskLedgerIntegrityReport(DomainModel):
    status: LedgerIntegrityStatus
    checked_authorizations: int
    issues: tuple[RiskLedgerIntegrityIssue, ...]
    checked_at: UtcDateTime


class RecoveryReadiness(DomainModel):
    readiness_id: UUID
    health: Literal["healthy"]
    readiness: RecoveryReadinessStatus
    mode: RecoveryMode
    portfolio_recovered: bool
    risk_ledger_recovered: bool
    redis_available: bool
    audit_query_available: bool
    future_handoff_eligibility: RecoveryEligibilityStatus
    execution_allowed: Literal[False]
    evaluated_at: UtcDateTime
    readiness_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        postgres_available: bool,
        redis_available: bool,
        portfolio_recovered: bool,
        risk_ledger_recovered: bool,
        reconciliation_consistent: bool,
        evaluated_at: datetime,
    ) -> RecoveryReadiness:
        if not postgres_available:
            mode = RecoveryMode.BLOCKED
            readiness = RecoveryReadinessStatus.NOT_READY
            eligibility = RecoveryEligibilityStatus.AUTHORIZATION_LEDGER_UNAVAILABLE
        elif not portfolio_recovered:
            mode = RecoveryMode.PORTFOLIO_RECOVERY_DEGRADED
            readiness = RecoveryReadinessStatus.NOT_READY
            eligibility = RecoveryEligibilityStatus.RECOVERY_INCOMPLETE
        elif not risk_ledger_recovered or not redis_available:
            mode = RecoveryMode.RISK_LEDGER_DEGRADED
            readiness = RecoveryReadinessStatus.NOT_READY
            eligibility = RecoveryEligibilityStatus.RECOVERY_INCOMPLETE
        elif not reconciliation_consistent:
            mode = RecoveryMode.BLOCKED
            readiness = RecoveryReadinessStatus.NOT_READY
            eligibility = RecoveryEligibilityStatus.RECONCILIATION_REQUIRED
        else:
            mode = RecoveryMode.NORMAL
            readiness = RecoveryReadinessStatus.READY
            eligibility = RecoveryEligibilityStatus.FUTURE_HANDOFF_ELIGIBLE
        values: dict[str, object] = {
            "health": "healthy",
            "readiness": readiness,
            "mode": mode,
            "portfolio_recovered": portfolio_recovered,
            "risk_ledger_recovered": risk_ledger_recovered,
            "redis_available": redis_available,
            "audit_query_available": postgres_available,
            "future_handoff_eligibility": eligibility,
            "execution_allowed": False,
            "evaluated_at": evaluated_at,
        }
        return _finalize(cls, values, "readiness", READINESS_NAMESPACE)

    @model_validator(mode="after")
    def validate_readiness(self) -> Self:
        expected = _hash(self, {"readiness_id", "readiness_hash"})
        if self.readiness_hash != expected or self.readiness_id != uuid5(
            READINESS_NAMESPACE, expected
        ):
            raise ValueError("recovery readiness identity differs")
        return self


def valuation_rebuild_matches(
    expected: PortfolioValuation, rebuilt: PortfolioValuation
) -> bool:
    return expected.valuation_hash == rebuilt.valuation_hash and expected == rebuilt


def _actions_for_issue(
    issue: ReconciliationOutcome,
) -> tuple[RecoveryAction, ...]:
    if issue is ReconciliationOutcome.VALUATION_STATE_MISMATCH:
        return (
            RecoveryAction.REBUILD_VALUATION,
            RecoveryAction.RISK_REEVALUATION_REQUIRED,
            RecoveryAction.BLOCK_EXECUTION,
        )
    if issue in {
        ReconciliationOutcome.PORTFOLIO_STATE_MISMATCH,
        ReconciliationOutcome.POLICY_MISMATCH,
        ReconciliationOutcome.OPERATIONAL_STATE_MISMATCH,
        ReconciliationOutcome.REEVALUATION_REQUIRED,
        ReconciliationOutcome.AUTHORIZATION_STALE,
    }:
        return (
            RecoveryAction.RISK_REEVALUATION_REQUIRED,
            RecoveryAction.BLOCK_EXECUTION,
        )
    return (
        RecoveryAction.MANUAL_REVIEW_REQUIRED,
        RecoveryAction.BLOCK_EXECUTION,
    )


def _reconciliation_issues(
    *,
    authorization: RiskAuthorizationRecord,
    durable_accounting_state_hash: str,
    durable_valuation_hash: str,
    current: ReconciliationAuthority,
    ledger_complete: bool,
) -> tuple[ReconciliationOutcome, ...]:
    issues: list[ReconciliationOutcome] = []
    if not ledger_complete:
        issues.append(ReconciliationOutcome.LEDGER_INCOMPLETE)
    if (
        current.current_accounting_state_hash != durable_accounting_state_hash
        or current.risk_context_accounting_state_hash
        != current.current_accounting_state_hash
        or authorization.accounting_state_hash
        != current.current_accounting_state_hash
    ):
        issues.append(ReconciliationOutcome.PORTFOLIO_STATE_MISMATCH)
    if (
        current.current_valuation_hash != durable_valuation_hash
        or current.risk_context_valuation_hash != current.current_valuation_hash
        or authorization.portfolio_valuation_hash
        != current.current_valuation_hash
    ):
        issues.append(ReconciliationOutcome.VALUATION_STATE_MISMATCH)
    if authorization.effective_policy_hash != current.effective_policy_hash:
        issues.append(ReconciliationOutcome.POLICY_MISMATCH)
    if authorization.operational_state_hash != current.operational_state_hash:
        issues.append(ReconciliationOutcome.OPERATIONAL_STATE_MISMATCH)
    return tuple(issues)


def _hash(value: DomainModel, exclude: set[str]) -> str:
    return portfolio_semantic_hash(value.model_dump(mode="json", exclude=exclude))


def _finalize(
    model: type[_Hashed], values: dict[str, object], prefix: str, namespace: UUID
) -> _Hashed:
    provisional_values: dict[str, Any] = {
        **values,
        f"{prefix}_id": UUID(int=0),
        f"{prefix}_hash": "0" * 64,
    }
    provisional = model.model_construct(**provisional_values)
    value_hash = _hash(
        cast(DomainModel, provisional), {f"{prefix}_id", f"{prefix}_hash"}
    )
    return model.model_validate(
        {
            **values,
            f"{prefix}_id": uuid5(namespace, value_hash),
            f"{prefix}_hash": value_hash,
        }
    )
