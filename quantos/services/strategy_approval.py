"""Human-only strategy approval and append-only governance actions."""

from uuid import UUID

from quantos.core.correlation import new_correlation_id
from quantos.core.enums import (
    AuditAction,
    AuditEntityType,
    StrategyApprovalAction,
    StrategyStatus,
)
from quantos.core.models import AuditRecord, StrategyApprovalRecord, StrategyVersion
from quantos.core.strategy_exceptions import (
    HumanApprovalRequiredError,
    InvalidStrategyTransitionError,
    StrategyVersionNotFoundError,
)
from quantos.core.time import utc_now
from quantos.persistence.repositories import StrategyVersionRepository
from quantos.persistence.uow import StrategyGovernanceUnitOfWork
from quantos.services.strategy_version import require_complete_provenance

FORBIDDEN_APPROVERS = frozenset({"codex", "ai", "system", "automation"})


class StrategyApprovalService:
    """Apply explicit governance actions with one atomic database transaction."""

    def __init__(
        self,
        versions: StrategyVersionRepository,
        unit_of_work: StrategyGovernanceUnitOfWork,
    ) -> None:
        self._versions = versions
        self._unit_of_work = unit_of_work

    async def approve(
        self, strategy_version_id: UUID, actor: str, reason: str
    ) -> StrategyVersion:
        return await self._govern(
            strategy_version_id, StrategyApprovalAction.APPROVE, actor, reason
        )

    async def reject(
        self, strategy_version_id: UUID, actor: str, reason: str
    ) -> StrategyVersion:
        return await self._govern(
            strategy_version_id, StrategyApprovalAction.REJECT, actor, reason
        )

    async def revoke(
        self, strategy_version_id: UUID, actor: str, reason: str
    ) -> StrategyVersion:
        return await self._govern(
            strategy_version_id, StrategyApprovalAction.REVOKE, actor, reason
        )

    async def pause(
        self, strategy_version_id: UUID, actor: str, reason: str
    ) -> StrategyVersion:
        return await self._govern(
            strategy_version_id, StrategyApprovalAction.PAUSE, actor, reason
        )

    async def resume(
        self, strategy_version_id: UUID, actor: str, reason: str
    ) -> StrategyVersion:
        return await self._govern(
            strategy_version_id, StrategyApprovalAction.RESUME, actor, reason
        )

    async def archive(
        self, strategy_version_id: UUID, actor: str, reason: str
    ) -> StrategyVersion:
        return await self._govern(
            strategy_version_id, StrategyApprovalAction.ARCHIVE, actor, reason
        )

    async def _govern(
        self,
        strategy_version_id: UUID,
        action: StrategyApprovalAction,
        actor: str,
        reason: str,
    ) -> StrategyVersion:
        cleaned_actor = actor.strip()
        if not cleaned_actor:
            raise HumanApprovalRequiredError("A governance actor is required.")
        if action in {
            StrategyApprovalAction.APPROVE,
            StrategyApprovalAction.RESUME,
        } and cleaned_actor.casefold() in FORBIDDEN_APPROVERS:
            raise HumanApprovalRequiredError(
                "A human actor is required for strategy approval."
            )

        version = await self._versions.get_by_id(strategy_version_id)
        if version is None:
            raise StrategyVersionNotFoundError("Strategy version was not found.")
        new_status = self._target_status(version.status, action)
        if new_status is StrategyStatus.APPROVED:
            require_complete_provenance(version)

        correlation_id = new_correlation_id()
        timestamp = utc_now()
        approval_record = StrategyApprovalRecord(
            strategy_version_id=strategy_version_id,
            action=action,
            actor=cleaned_actor,
            timestamp=timestamp,
            reason=reason,
            correlation_id=correlation_id,
        )
        audit_record = AuditRecord(
            correlation_id=correlation_id,
            entity_type=AuditEntityType.STRATEGY_VERSION,
            entity_id=str(strategy_version_id),
            action=AuditAction.STATE_CHANGE,
            timestamp=timestamp,
            source="strategy-approval-service",
            message="Strategy governance action recorded.",
            metadata={
                "approval_action": action.value,
                "actor": cleaned_actor,
                "from_status": version.status.value,
                "to_status": new_status.value,
            },
        )
        entering_approved = new_status is StrategyStatus.APPROVED
        return await self._unit_of_work.transition(
            strategy_version_id,
            version.status,
            new_status,
            audit_record,
            approval_record,
            approved_at=timestamp if entering_approved else None,
            approved_by=cleaned_actor if entering_approved else None,
        )

    @staticmethod
    def _target_status(
        status: StrategyStatus, action: StrategyApprovalAction
    ) -> StrategyStatus:
        rules: dict[
            StrategyApprovalAction, tuple[frozenset[StrategyStatus], StrategyStatus]
        ] = {
            StrategyApprovalAction.APPROVE: (
                frozenset({StrategyStatus.PAPER}),
                StrategyStatus.APPROVED,
            ),
            StrategyApprovalAction.REJECT: (
                frozenset({StrategyStatus.PAPER}),
                StrategyStatus.BACKTESTED,
            ),
            StrategyApprovalAction.REVOKE: (
                frozenset({StrategyStatus.APPROVED}),
                StrategyStatus.PAPER,
            ),
            StrategyApprovalAction.PAUSE: (
                frozenset({StrategyStatus.APPROVED}),
                StrategyStatus.PAUSED,
            ),
            StrategyApprovalAction.RESUME: (
                frozenset({StrategyStatus.PAUSED}),
                StrategyStatus.APPROVED,
            ),
        }
        if action is StrategyApprovalAction.ARCHIVE:
            if status is StrategyStatus.ARCHIVED:
                raise InvalidStrategyTransitionError(
                    "An archived strategy version cannot transition again."
                )
            return StrategyStatus.ARCHIVED
        allowed, target = rules[action]
        if status not in allowed:
            raise InvalidStrategyTransitionError(
                f"Action {action.value} is not allowed from {status.value}."
            )
        return target
