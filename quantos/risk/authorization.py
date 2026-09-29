"""Immutable M3-06 risk authorization and execution-eligibility contracts."""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Literal, Protocol, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.enums import RiskDecisionType
from quantos.core.models import OrderIntent
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import SemanticVersion, Sha256Hex
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.risk.enums import RiskPolicyStatus
from quantos.risk.integration import IntegratedRiskContext
from quantos.risk.limit_engine import (
    VersionedRiskAuditRecord,
    VersionedRiskEvaluation,
)
from quantos.risk.limit_models import EffectiveRiskPolicy
from quantos.risk.models import RiskModificationProposal, deterministic_hash

AUTHORIZATION_POLICY_NAMESPACE = UUID("c4b250e2-112c-5acb-8abd-054ec19e639d")
AUTHORIZATION_NAMESPACE = UUID("3e6a518b-3cb4-5e60-a6eb-f7653df184ae")
AUTHORIZATION_EVENT_NAMESPACE = UUID("291713a2-b021-580b-bc55-b4b1aa6cd10a")

_Hashed = TypeVar("_Hashed", bound=DomainModel)


class RiskAuthorizationStatus(StrEnum):
    AUTHORIZED = "authorized"
    NOT_AUTHORIZED = "not_authorized"
    REVOKED = "revoked"
    EXPIRED = "expired"


class AuthorizationConsumptionState(StrEnum):
    AVAILABLE = "available"
    CONSUMED = "consumed"
    NOT_APPLICABLE = "not_applicable"


class AuthorizationExpiryBehavior(StrEnum):
    NO_EXPIRY = "no_expiry"
    FIXED_TTL = "fixed_ttl"


class AuthorizationEventType(StrEnum):
    CONSUMED = "consumed"
    REVOKED = "revoked"
    EXPIRED = "expired"


class AuthorizationRevocationReason(StrEnum):
    POLICY_CHANGED = "POLICY_CHANGED"
    PORTFOLIO_STATE_CHANGED = "PORTFOLIO_STATE_CHANGED"
    MARKET_CONTEXT_CHANGED = "MARKET_CONTEXT_CHANGED"
    OPERATIONAL_STATE_CHANGED = "OPERATIONAL_STATE_CHANGED"
    MANUAL_GOVERNANCE_REVOCATION = "MANUAL_GOVERNANCE_REVOCATION"
    AUTHORIZATION_EXPIRED = "AUTHORIZATION_EXPIRED"


class ExecutionEligibilityStatus(StrEnum):
    ELIGIBLE = "eligible"
    REEVALUATION_REQUIRED = "reevaluation_required"
    REVOKED = "revoked"
    EXPIRED = "expired"
    ALREADY_CONSUMED = "already_consumed"
    NOT_AUTHORIZED = "not_authorized"
    AUTHORITY_MISMATCH = "authority_mismatch"


class ConsumptionAttemptStatus(StrEnum):
    CONSUMED = "consumed"
    ALREADY_CONSUMED = "already_consumed"
    NOT_AUTHORIZED = "not_authorized"
    REVOKED = "revoked"
    EXPIRED = "expired"


class RiskAuthorizationPolicy(DomainModel):
    authorization_policy_id: UUID
    version: SemanticVersion
    status: Literal[RiskPolicyStatus.TESTING]
    expiry_behavior: AuthorizationExpiryBehavior
    ttl_seconds: int | None
    revocation_semantics: tuple[NonEmptyStr, ...]
    consumption_semantics: Literal["SINGLE_USE_ATOMIC_COMPARE_AND_SET"]
    reevaluation_requirement: Literal["ANY_BOUND_AUTHORITY_CHANGE"]
    kill_switch_revocation_policy: Literal[
        "KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED"
    ]
    authority: Literal["SYNTHETIC_TEST_ONLY"]
    created_at: UtcDateTime
    authorization_policy_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls,
        *,
        version: str,
        created_at: datetime,
        expiry_behavior: AuthorizationExpiryBehavior = (
            AuthorizationExpiryBehavior.NO_EXPIRY
        ),
        ttl_seconds: int | None = None,
    ) -> RiskAuthorizationPolicy:
        return _finalize(
            cls,
            {
                "version": version,
                "status": RiskPolicyStatus.TESTING,
                "expiry_behavior": expiry_behavior,
                "ttl_seconds": ttl_seconds,
                "revocation_semantics": (
                    "revocation appends an immutable event",
                    "historical evaluation and decision remain unchanged",
                    "manual governance requires explicit machine reason",
                ),
                "consumption_semantics": "SINGLE_USE_ATOMIC_COMPARE_AND_SET",
                "reevaluation_requirement": "ANY_BOUND_AUTHORITY_CHANGE",
                "kill_switch_revocation_policy": (
                    "KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED"
                ),
                "authority": "SYNTHETIC_TEST_ONLY",
                "created_at": created_at,
            },
            "authorization_policy",
            AUTHORIZATION_POLICY_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        fixed = self.expiry_behavior is AuthorizationExpiryBehavior.FIXED_TTL
        if fixed != (self.ttl_seconds is not None):
            raise ValueError("fixed TTL behavior and ttl_seconds must match")
        if self.ttl_seconds is not None and self.ttl_seconds <= 0:
            raise ValueError("testing TTL must be positive")
        expected = _hash(self, {"authorization_policy_id", "authorization_policy_hash"})
        if self.authorization_policy_hash != expected or (
            self.authorization_policy_id
            != uuid5(AUTHORIZATION_POLICY_NAMESPACE, expected)
        ):
            raise ValueError("risk authorization policy identity differs")
        return self


class ExecutionAuthorityIdentity(DomainModel):
    order_intent_id: UUID
    effective_intent_hash: Sha256Hex
    accounting_state_hash: Sha256Hex
    portfolio_valuation_hash: Sha256Hex
    market_context_hash: Sha256Hex
    policy_hash: Sha256Hex
    effective_policy_hash: Sha256Hex
    limit_set_hash: Sha256Hex
    operational_state_hash: Sha256Hex


class RiskAuthorizationRecord(DomainModel):
    authorization_id: UUID
    evaluation_id: UUID
    evaluation_hash: Sha256Hex
    audit_id: UUID
    audit_hash: Sha256Hex
    order_intent_id: UUID
    correlation_id: UUID
    normalized_intent_hash: Sha256Hex
    original_intent_hash: Sha256Hex
    effective_intent: OrderIntent
    effective_intent_hash: Sha256Hex
    policy_id: UUID
    policy_version: SemanticVersion
    policy_hash: Sha256Hex
    effective_policy_hash: Sha256Hex
    limit_set_hash: Sha256Hex
    accounting_state_hash: Sha256Hex
    portfolio_valuation_hash: Sha256Hex
    market_context_hash: Sha256Hex
    operational_state_hash: Sha256Hex
    decision_type: RiskDecisionType
    authorization_status: RiskAuthorizationStatus
    issued_at: UtcDateTime
    valid_until: UtcDateTime | None
    initial_consumption_state: AuthorizationConsumptionState
    modification_provenance: RiskModificationProposal | None
    downstream_eligibility: bool
    authorization_policy_id: UUID
    authorization_policy_hash: Sha256Hex
    issuance_authority: Literal["SYNTHETIC_TEST_ONLY"]
    authorization_hash: Sha256Hex

    @property
    def authority_identity(self) -> ExecutionAuthorityIdentity:
        return ExecutionAuthorityIdentity(
            order_intent_id=self.order_intent_id,
            effective_intent_hash=self.effective_intent_hash,
            accounting_state_hash=self.accounting_state_hash,
            portfolio_valuation_hash=self.portfolio_valuation_hash,
            market_context_hash=self.market_context_hash,
            policy_hash=self.policy_hash,
            effective_policy_hash=self.effective_policy_hash,
            limit_set_hash=self.limit_set_hash,
            operational_state_hash=self.operational_state_hash,
        )

    @model_validator(mode="after")
    def validate_authorization(self) -> Self:
        authorized = self.authorization_status is RiskAuthorizationStatus.AUTHORIZED
        if authorized != self.downstream_eligibility:
            raise ValueError("authorization status and eligibility differ")
        expected_consumption = (
            AuthorizationConsumptionState.AVAILABLE
            if authorized
            else AuthorizationConsumptionState.NOT_APPLICABLE
        )
        if self.initial_consumption_state is not expected_consumption:
            raise ValueError("authorization consumption foundation differs")
        if self.effective_intent.order_intent_id != self.order_intent_id:
            raise ValueError("effective intent identity differs")
        if _semantic_intent_hash(self.effective_intent) != self.effective_intent_hash:
            raise ValueError("effective intent hash differs")
        if (
            self.decision_type is RiskDecisionType.MODIFY
            and self.modification_provenance is None
        ):
            raise ValueError("MODIFY authorization requires modification provenance")
        if (
            self.decision_type is RiskDecisionType.PASS
            and self.modification_provenance is not None
        ):
            raise ValueError(
                "PASS authorization cannot contain modification provenance"
            )
        expected = _hash(self, {"authorization_id", "authorization_hash"})
        if self.authorization_hash != expected or self.authorization_id != uuid5(
            AUTHORIZATION_NAMESPACE, expected
        ):
            raise ValueError("risk authorization identity differs")
        return self


class RiskAuthorizationEvent(DomainModel):
    event_id: UUID
    authorization_id: UUID
    event_type: AuthorizationEventType
    reason_code: AuthorizationRevocationReason | None
    authority: NonEmptyStr
    event_at: UtcDateTime
    event_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        authorization_id: UUID,
        event_type: AuthorizationEventType,
        event_at: datetime,
        authority: str,
        reason_code: AuthorizationRevocationReason | None = None,
    ) -> RiskAuthorizationEvent:
        return _finalize(
            cls,
            {
                "authorization_id": authorization_id,
                "event_type": event_type,
                "reason_code": reason_code,
                "authority": authority,
                "event_at": event_at,
            },
            "event",
            AUTHORIZATION_EVENT_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_event(self) -> Self:
        reason_required = self.event_type in {
            AuthorizationEventType.REVOKED,
            AuthorizationEventType.EXPIRED,
        }
        if reason_required != (self.reason_code is not None):
            raise ValueError("authorization event reason semantics differ")
        if self.event_type is AuthorizationEventType.EXPIRED and (
            self.reason_code is not AuthorizationRevocationReason.AUTHORIZATION_EXPIRED
        ):
            raise ValueError("expiry event requires AUTHORIZATION_EXPIRED")
        expected = _hash(self, {"event_id", "event_hash"})
        if self.event_hash != expected or self.event_id != uuid5(
            AUTHORIZATION_EVENT_NAMESPACE, expected
        ):
            raise ValueError("risk authorization event identity differs")
        return self


class RiskAuthorizationState(DomainModel):
    authorization_id: UUID
    status: RiskAuthorizationStatus
    consumption_state: AuthorizationConsumptionState
    revocation_event_hash: Sha256Hex | None = None
    consumption_event_hash: Sha256Hex | None = None


class RiskAuthorizationBundle(DomainModel):
    evaluation: VersionedRiskEvaluation
    audit_record: VersionedRiskAuditRecord
    authorization: RiskAuthorizationRecord

    @model_validator(mode="after")
    def validate_bundle(self) -> Self:
        if (
            self.audit_record.evaluation_id != self.evaluation.evaluation_id
            or self.audit_record.evaluation_hash != self.evaluation.evaluation_hash
            or self.authorization.evaluation_id != self.evaluation.evaluation_id
            or self.authorization.evaluation_hash != self.evaluation.evaluation_hash
            or self.authorization.audit_id != self.audit_record.audit_id
            or self.authorization.audit_hash != self.audit_record.audit_hash
            or self.authorization.order_intent_id != self.evaluation.order_intent_id
        ):
            raise ValueError("risk authorization bundle identities differ")
        return self


class RecoveredRiskAuthorizationBundle(DomainModel):
    bundle: RiskAuthorizationBundle
    events: tuple[RiskAuthorizationEvent, ...]
    state: RiskAuthorizationState


class EligibilityCheck(DomainModel):
    status: ExecutionEligibilityStatus
    authorization_id: UUID
    machine_safe_reason: NonEmptyStr


class RiskAuthorizationBundleRepository(Protocol):
    async def persist_bundle(
        self, bundle: RiskAuthorizationBundle
    ) -> RecoveredRiskAuthorizationBundle: ...

    async def get_by_authorization_id(
        self, authorization_id: UUID, *, current_time: datetime
    ) -> RecoveredRiskAuthorizationBundle | None: ...

    async def get_by_evaluation_id(
        self, evaluation_id: UUID, *, current_time: datetime
    ) -> RecoveredRiskAuthorizationBundle | None: ...

    async def list_by_order_intent_id(
        self, order_intent_id: UUID, *, current_time: datetime
    ) -> tuple[RecoveredRiskAuthorizationBundle, ...]: ...

    async def list_by_correlation_id(
        self, correlation_id: UUID, *, current_time: datetime
    ) -> tuple[RecoveredRiskAuthorizationBundle, ...]: ...

    async def list_active_eligible(
        self, *, current_time: datetime
    ) -> tuple[RecoveredRiskAuthorizationBundle, ...]: ...

    async def list_by_decision_status(
        self,
        *,
        decision_type: str,
        authorization_status: RiskAuthorizationStatus,
        current_time: datetime,
    ) -> tuple[RecoveredRiskAuthorizationBundle, ...]: ...

    async def consume(
        self, authorization_id: UUID, *, consumed_at: datetime, authority: str
    ) -> ConsumptionAttemptStatus: ...

    async def revoke(
        self,
        authorization_id: UUID,
        *,
        reason: AuthorizationRevocationReason,
        revoked_at: datetime,
        authority: str,
    ) -> RiskAuthorizationEvent: ...


def create_risk_authorization(
    *,
    context: IntegratedRiskContext,
    effective_policy: EffectiveRiskPolicy,
    evaluation: VersionedRiskEvaluation,
    audit_record: VersionedRiskAuditRecord,
    authorization_policy: RiskAuthorizationPolicy,
) -> RiskAuthorizationRecord:
    if evaluation.original_context_hash != context.context_hash:
        raise ValueError("authorization context differs from evaluation")
    if evaluation.effective_policy_hash != effective_policy.effective_policy_hash:
        raise ValueError("authorization effective policy differs")
    if audit_record.evaluation_hash != evaluation.evaluation_hash:
        raise ValueError("authorization audit differs from evaluation")
    decision = evaluation.final_decision
    effective_intent = _effective_intent(context.order_intent, decision)
    executable = decision.decision in {
        RiskDecisionType.PASS,
        RiskDecisionType.MODIFY,
    }
    if decision.decision is RiskDecisionType.MODIFY:
        if (
            evaluation.applied_modification is None
            or evaluation.revalidation_core_evaluation is None
            or evaluation.revalidation_core_evaluation.final_decision.decision
            is not RiskDecisionType.PASS
            or any(
                item.outcome is not RiskDecisionType.PASS
                for item in evaluation.revalidation_limit_results
            )
        ):
            raise ValueError("MODIFY authorization lacks successful revalidation")
    valid_until = None
    if authorization_policy.expiry_behavior is AuthorizationExpiryBehavior.FIXED_TTL:
        valid_until = evaluation.evaluation_timestamp + timedelta(
            seconds=cast(int, authorization_policy.ttl_seconds)
        )
    return _finalize(
        RiskAuthorizationRecord,
        {
            "evaluation_id": evaluation.evaluation_id,
            "evaluation_hash": evaluation.evaluation_hash,
            "audit_id": audit_record.audit_id,
            "audit_hash": audit_record.audit_hash,
            "order_intent_id": context.order_intent.order_intent_id,
            "correlation_id": context.traceability.correlation_id,
            "normalized_intent_hash": context.normalized_intent_hash,
            "original_intent_hash": _semantic_intent_hash(context.order_intent),
            "effective_intent": effective_intent,
            "effective_intent_hash": _semantic_intent_hash(effective_intent),
            "policy_id": context.policy.policy_id,
            "policy_version": context.policy.version,
            "policy_hash": context.policy.policy_hash,
            "effective_policy_hash": effective_policy.effective_policy_hash,
            "limit_set_hash": effective_policy.limit_set.limit_set_hash,
            "accounting_state_hash": context.accounting_state_hash,
            "portfolio_valuation_hash": context.portfolio_valuation_hash,
            "market_context_hash": context.market_context_hash,
            "operational_state_hash": context.operational_state.operational_state_hash,
            "decision_type": decision.decision,
            "authorization_status": (
                RiskAuthorizationStatus.AUTHORIZED
                if executable
                else RiskAuthorizationStatus.NOT_AUTHORIZED
            ),
            "issued_at": evaluation.evaluation_timestamp,
            "valid_until": valid_until,
            "initial_consumption_state": (
                AuthorizationConsumptionState.AVAILABLE
                if executable
                else AuthorizationConsumptionState.NOT_APPLICABLE
            ),
            "modification_provenance": evaluation.applied_modification,
            "downstream_eligibility": executable,
            "authorization_policy_id": (authorization_policy.authorization_policy_id),
            "authorization_policy_hash": (
                authorization_policy.authorization_policy_hash
            ),
            "issuance_authority": "SYNTHETIC_TEST_ONLY",
        },
        "authorization",
        AUTHORIZATION_NAMESPACE,
    )


def derive_authorization_state(
    authorization: RiskAuthorizationRecord,
    events: tuple[RiskAuthorizationEvent, ...],
    *,
    current_time: datetime,
) -> RiskAuthorizationState:
    if any(item.authorization_id != authorization.authorization_id for item in events):
        raise ValueError("authorization event belongs to another authorization")
    ordered = tuple(sorted(events, key=lambda item: (item.event_at, item.event_hash)))
    consumed = tuple(
        item for item in ordered if item.event_type is AuthorizationEventType.CONSUMED
    )
    revoked = tuple(
        item for item in ordered if item.event_type is AuthorizationEventType.REVOKED
    )
    expired = tuple(
        item for item in ordered if item.event_type is AuthorizationEventType.EXPIRED
    )
    if len(consumed) > 1 or len(revoked) > 1 or len(expired) > 1:
        raise ValueError("authorization history contains duplicate terminal events")
    if consumed and (revoked or expired):
        raise ValueError("consumed authorization cannot transition again")
    if authorization.authorization_status is RiskAuthorizationStatus.NOT_AUTHORIZED:
        if ordered:
            raise ValueError("NOT_AUTHORIZED record cannot transition")
        return RiskAuthorizationState(
            authorization_id=authorization.authorization_id,
            status=RiskAuthorizationStatus.NOT_AUTHORIZED,
            consumption_state=AuthorizationConsumptionState.NOT_APPLICABLE,
        )
    if revoked:
        return RiskAuthorizationState(
            authorization_id=authorization.authorization_id,
            status=RiskAuthorizationStatus.REVOKED,
            consumption_state=AuthorizationConsumptionState.AVAILABLE,
            revocation_event_hash=revoked[0].event_hash,
        )
    if expired or (
        authorization.valid_until is not None
        and current_time >= authorization.valid_until
    ):
        return RiskAuthorizationState(
            authorization_id=authorization.authorization_id,
            status=RiskAuthorizationStatus.EXPIRED,
            consumption_state=AuthorizationConsumptionState.AVAILABLE,
            revocation_event_hash=(expired[0].event_hash if expired else None),
        )
    return RiskAuthorizationState(
        authorization_id=authorization.authorization_id,
        status=RiskAuthorizationStatus.AUTHORIZED,
        consumption_state=(
            AuthorizationConsumptionState.CONSUMED
            if consumed
            else AuthorizationConsumptionState.AVAILABLE
        ),
        consumption_event_hash=consumed[0].event_hash if consumed else None,
    )


def check_execution_eligibility(
    authorization: RiskAuthorizationRecord,
    state: RiskAuthorizationState,
    current_authority: ExecutionAuthorityIdentity,
    *,
    current_time: datetime,
) -> EligibilityCheck:
    if authorization.authorization_status is RiskAuthorizationStatus.NOT_AUTHORIZED:
        return _eligibility(
            authorization,
            ExecutionEligibilityStatus.NOT_AUTHORIZED,
            "Risk decision did not authorize future execution handoff.",
        )
    if state.status is RiskAuthorizationStatus.REVOKED:
        return _eligibility(
            authorization,
            ExecutionEligibilityStatus.REVOKED,
            "Authorization has an immutable revocation event.",
        )
    if state.status is RiskAuthorizationStatus.EXPIRED or (
        authorization.valid_until is not None
        and current_time >= authorization.valid_until
    ):
        return _eligibility(
            authorization,
            ExecutionEligibilityStatus.EXPIRED,
            "Authorization validity period has ended.",
        )
    if state.consumption_state is AuthorizationConsumptionState.CONSUMED:
        return _eligibility(
            authorization,
            ExecutionEligibilityStatus.ALREADY_CONSUMED,
            "Authorization has already been consumed.",
        )
    expected = authorization.authority_identity
    if (
        current_authority.order_intent_id != expected.order_intent_id
        or current_authority.effective_intent_hash != expected.effective_intent_hash
    ):
        return _eligibility(
            authorization,
            ExecutionEligibilityStatus.AUTHORITY_MISMATCH,
            "Current intent identity differs from authorized effective intent.",
        )
    if current_authority != expected:
        return _eligibility(
            authorization,
            ExecutionEligibilityStatus.REEVALUATION_REQUIRED,
            "One or more bound risk authorities changed.",
        )
    return _eligibility(
        authorization,
        ExecutionEligibilityStatus.ELIGIBLE,
        "Machine risk authority matches and remains available.",
    )


def _effective_intent(original: OrderIntent, decision: object) -> OrderIntent:
    from quantos.core.models import RiskDecision

    typed = cast(RiskDecision, decision)
    if typed.decision is not RiskDecisionType.MODIFY:
        return original
    values = original.model_dump()
    for source, target in (
        (typed.modified_quantity, "quantity"),
        (typed.modified_target_quantity, "target_quantity"),
        (typed.modified_target_percent, "target_percent"),
        (typed.modified_limit_price, "limit_price"),
    ):
        if source is not None:
            values[target] = source
    return OrderIntent.model_validate(values)


def _semantic_intent_hash(intent: OrderIntent) -> str:
    return deterministic_hash(intent.model_dump(mode="json"))


def _eligibility(
    authorization: RiskAuthorizationRecord,
    status: ExecutionEligibilityStatus,
    reason: str,
) -> EligibilityCheck:
    return EligibilityCheck(
        status=status,
        authorization_id=authorization.authorization_id,
        machine_safe_reason=reason,
    )


def _hash(value: DomainModel, exclude: set[str]) -> str:
    return deterministic_hash(value.model_dump(mode="json", exclude=exclude))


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
