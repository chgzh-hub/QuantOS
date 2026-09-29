"""Application service for the durable M3-06 risk authorization ledger."""

from datetime import datetime
from uuid import UUID

from quantos.risk.authorization import (
    AuthorizationRevocationReason,
    ConsumptionAttemptStatus,
    EligibilityCheck,
    ExecutionAuthorityIdentity,
    RecoveredRiskAuthorizationBundle,
    RiskAuthorizationBundle,
    RiskAuthorizationBundleRepository,
    RiskAuthorizationEvent,
    RiskAuthorizationPolicy,
    check_execution_eligibility,
    create_risk_authorization,
)
from quantos.risk.integration import IntegratedRiskContext
from quantos.risk.limit_engine import (
    VersionedRiskAuditRecord,
    VersionedRiskEvaluation,
)
from quantos.risk.limit_models import EffectiveRiskPolicy


class RiskAuthorizationService:
    """Persist and query machine-risk eligibility without creating an Order."""

    def __init__(self, repository: RiskAuthorizationBundleRepository) -> None:
        self._repository = repository

    async def persist_authorization_bundle(
        self,
        *,
        context: IntegratedRiskContext,
        effective_policy: EffectiveRiskPolicy,
        evaluation: VersionedRiskEvaluation,
        audit_record: VersionedRiskAuditRecord,
        authorization_policy: RiskAuthorizationPolicy,
    ) -> RecoveredRiskAuthorizationBundle:
        authorization = create_risk_authorization(
            context=context,
            effective_policy=effective_policy,
            evaluation=evaluation,
            audit_record=audit_record,
            authorization_policy=authorization_policy,
        )
        return await self._repository.persist_bundle(
            RiskAuthorizationBundle(
                evaluation=evaluation,
                audit_record=audit_record,
                authorization=authorization,
            )
        )

    async def get_by_authorization_id(
        self, authorization_id: UUID, *, current_time: datetime
    ) -> RecoveredRiskAuthorizationBundle | None:
        return await self._repository.get_by_authorization_id(
            authorization_id, current_time=current_time
        )

    async def get_by_evaluation_id(
        self, evaluation_id: UUID, *, current_time: datetime
    ) -> RecoveredRiskAuthorizationBundle | None:
        return await self._repository.get_by_evaluation_id(
            evaluation_id, current_time=current_time
        )

    async def explain_by_authorization_id(
        self, authorization_id: UUID, *, current_time: datetime
    ) -> RecoveredRiskAuthorizationBundle | None:
        """Return persisted facts; never rerun RiskEngine to explain history."""
        return await self.get_by_authorization_id(
            authorization_id, current_time=current_time
        )

    async def check_execution_eligibility(
        self,
        authorization_id: UUID,
        current_authority: ExecutionAuthorityIdentity,
        *,
        current_time: datetime,
    ) -> EligibilityCheck | None:
        recovered = await self.get_by_authorization_id(
            authorization_id, current_time=current_time
        )
        if recovered is None:
            return None
        return check_execution_eligibility(
            recovered.bundle.authorization,
            recovered.state,
            current_authority,
            current_time=current_time,
        )

    async def consume(
        self, authorization_id: UUID, *, consumed_at: datetime, authority: str
    ) -> ConsumptionAttemptStatus:
        return await self._repository.consume(
            authorization_id, consumed_at=consumed_at, authority=authority
        )

    async def revoke(
        self,
        authorization_id: UUID,
        *,
        reason: AuthorizationRevocationReason,
        revoked_at: datetime,
        authority: str,
    ) -> RiskAuthorizationEvent:
        return await self._repository.revoke(
            authorization_id,
            reason=reason,
            revoked_at=revoked_at,
            authority=authority,
        )
