"""Immutable M3-to-M4 authorization handoff contracts; no execution behavior."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.models import OrderIntent
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.recovery.models import (
    RecoveryMode,
    RecoveryReadiness,
    RecoveryReadinessStatus,
)
from quantos.risk.authorization import (
    AuthorizationConsumptionState,
    ExecutionAuthorityIdentity,
    ExecutionEligibilityStatus,
    RecoveredRiskAuthorizationBundle,
    RiskAuthorizationStatus,
    check_execution_eligibility,
)
from quantos.risk.models import RiskModificationProposal

ENVELOPE_NAMESPACE = UUID("0d033fbd-1853-583d-9462-87c8fdb40de5")


class ExecutionEnvironment(StrEnum):
    """Required future modes; M3-08 grants none of them."""

    DISABLED = "disabled"
    SIMULATION = "simulation"
    PAPER = "paper"
    LIVE = "live"


class ExecutionHandoffStatus(StrEnum):
    ELIGIBLE_FOR_FUTURE_HANDOFF = "eligible_for_future_handoff"
    NOT_AUTHORIZED = "not_authorized"
    ALREADY_CONSUMED = "already_consumed"
    REVOKED = "revoked"
    EXPIRED = "expired"
    AUTHORITY_MISMATCH = "authority_mismatch"
    LEDGER_UNAVAILABLE = "ledger_unavailable"
    RECOVERY_NOT_READY = "recovery_not_ready"


class ExecutionHandoffError(RuntimeError):
    """A machine-safe rejection at the frozen execution handoff boundary."""

    def __init__(self, status: ExecutionHandoffStatus) -> None:
        self.status = status
        super().__init__(f"execution authorization handoff rejected: {status.value}")


class ExecutionAuthorizationEnvelope(DomainModel):
    """The only legal future ExecutionEngine upstream authority representation."""

    envelope_id: UUID
    authorization_id: UUID
    order_intent_id: UUID
    original_intent_hash: Sha256Hex
    effective_intent_hash: Sha256Hex
    effective_intent: OrderIntent
    modification_provenance: RiskModificationProposal | None
    risk_evaluation_hash: Sha256Hex
    risk_audit_hash: Sha256Hex
    effective_policy_hash: Sha256Hex
    accounting_state_hash: Sha256Hex
    valuation_hash: Sha256Hex
    market_context_hash: Sha256Hex
    operational_state_hash: Sha256Hex
    authorization_policy_hash: Sha256Hex
    authorization_hash: Sha256Hex
    current_authority: ExecutionAuthorityIdentity
    authorization_status: Literal[RiskAuthorizationStatus.AUTHORIZED]
    consumption_state: Literal[AuthorizationConsumptionState.AVAILABLE]
    issued_at: datetime
    valid_until: datetime | None
    handoff_status: Literal[
        ExecutionHandoffStatus.ELIGIBLE_FOR_FUTURE_HANDOFF
    ]
    execution_environment: Literal[ExecutionEnvironment.DISABLED]
    execution_permitted: Literal[False]
    single_use_consumption_required: Literal[True]
    current_authority_recheck_required: Literal[True]
    envelope_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        recovered: RecoveredRiskAuthorizationBundle,
        current_authority: ExecutionAuthorityIdentity,
        recovery_readiness: RecoveryReadiness,
        current_time: datetime,
        durable_ledger_available: bool = True,
    ) -> ExecutionAuthorizationEnvelope:
        if not durable_ledger_available:
            raise ExecutionHandoffError(ExecutionHandoffStatus.LEDGER_UNAVAILABLE)
        if (
            recovery_readiness.readiness is not RecoveryReadinessStatus.READY
            or recovery_readiness.mode is not RecoveryMode.NORMAL
            or not recovery_readiness.portfolio_recovered
            or not recovery_readiness.risk_ledger_recovered
        ):
            raise ExecutionHandoffError(ExecutionHandoffStatus.RECOVERY_NOT_READY)
        authorization = recovered.bundle.authorization
        eligibility = check_execution_eligibility(
            authorization,
            recovered.state,
            current_authority,
            current_time=current_time,
        )
        if eligibility.status is not ExecutionEligibilityStatus.ELIGIBLE:
            raise ExecutionHandoffError(_handoff_status(eligibility.status))
        values: dict[str, object] = {
            "authorization_id": authorization.authorization_id,
            "order_intent_id": authorization.order_intent_id,
            "original_intent_hash": authorization.original_intent_hash,
            "effective_intent_hash": authorization.effective_intent_hash,
            "effective_intent": authorization.effective_intent,
            "modification_provenance": authorization.modification_provenance,
            "risk_evaluation_hash": authorization.evaluation_hash,
            "risk_audit_hash": authorization.audit_hash,
            "effective_policy_hash": authorization.effective_policy_hash,
            "accounting_state_hash": authorization.accounting_state_hash,
            "valuation_hash": authorization.portfolio_valuation_hash,
            "market_context_hash": authorization.market_context_hash,
            "operational_state_hash": authorization.operational_state_hash,
            "authorization_policy_hash": authorization.authorization_policy_hash,
            "authorization_hash": authorization.authorization_hash,
            "current_authority": current_authority,
            "authorization_status": authorization.authorization_status,
            "consumption_state": recovered.state.consumption_state,
            "issued_at": authorization.issued_at,
            "valid_until": authorization.valid_until,
            "handoff_status": ExecutionHandoffStatus.ELIGIBLE_FOR_FUTURE_HANDOFF,
            "execution_environment": ExecutionEnvironment.DISABLED,
            "execution_permitted": False,
            "single_use_consumption_required": True,
            "current_authority_recheck_required": True,
        }
        provisional_values: dict[str, Any] = {
            **values,
            "envelope_id": UUID(int=0),
            "envelope_hash": "0" * 64,
        }
        provisional = cls.model_construct(**provisional_values)
        envelope_hash = _envelope_hash(provisional)
        return cls.model_validate(
            {
                **values,
                "envelope_id": uuid5(ENVELOPE_NAMESPACE, envelope_hash),
                "envelope_hash": envelope_hash,
            }
        )

    @model_validator(mode="after")
    def validate_envelope(self) -> Self:
        if (
            self.effective_intent.order_intent_id != self.order_intent_id
            or self.current_authority.order_intent_id != self.order_intent_id
            or self.current_authority.effective_intent_hash
            != self.effective_intent_hash
            or self.current_authority.accounting_state_hash
            != self.accounting_state_hash
            or self.current_authority.portfolio_valuation_hash != self.valuation_hash
            or self.current_authority.effective_policy_hash
            != self.effective_policy_hash
            or self.current_authority.operational_state_hash
            != self.operational_state_hash
        ):
            raise ValueError("execution envelope authority binding differs")
        expected = _envelope_hash(self)
        if self.envelope_hash != expected or self.envelope_id != uuid5(
            ENVELOPE_NAMESPACE, expected
        ):
            raise ValueError("execution envelope identity differs")
        return self


def _handoff_status(status: ExecutionEligibilityStatus) -> ExecutionHandoffStatus:
    mapping = {
        ExecutionEligibilityStatus.NOT_AUTHORIZED: (
            ExecutionHandoffStatus.NOT_AUTHORIZED
        ),
        ExecutionEligibilityStatus.ALREADY_CONSUMED: (
            ExecutionHandoffStatus.ALREADY_CONSUMED
        ),
        ExecutionEligibilityStatus.REVOKED: ExecutionHandoffStatus.REVOKED,
        ExecutionEligibilityStatus.EXPIRED: ExecutionHandoffStatus.EXPIRED,
        ExecutionEligibilityStatus.AUTHORITY_MISMATCH: (
            ExecutionHandoffStatus.AUTHORITY_MISMATCH
        ),
        ExecutionEligibilityStatus.REEVALUATION_REQUIRED: (
            ExecutionHandoffStatus.AUTHORITY_MISMATCH
        ),
    }
    return mapping[status]


def _envelope_hash(value: ExecutionAuthorizationEnvelope) -> str:
    return portfolio_semantic_hash(
        cast(
            DomainModel, value
        ).model_dump(mode="json", exclude={"envelope_id", "envelope_hash"})
    )
