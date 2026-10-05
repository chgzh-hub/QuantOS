"""Fail-closed orchestration for M6 Paper activation prerequisites."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from quantos.governance.paper_activation import (
    ActivationAuthorityState,
    GovernanceEventType,
    GovernanceLifecycle,
    KillSwitchActivationFact,
    KillSwitchAuthorizationRevocationPolicy,
    PaperActivationAuthorityRecord,
    PaperGovernanceApprovalEvent,
    PaperGovernanceApprovalRecord,
    RiskAuthorizationRevocationAuditRecord,
)
from quantos.persistence.exceptions import IllegalAuthorizationTransitionError
from quantos.risk.authorization import (
    AuthorizationRevocationReason,
    RiskAuthorizationBundleRepository,
)
from quantos.risk.enums import KillSwitch


class PaperActivationGovernanceError(RuntimeError):
    """Safe governance boundary error."""


class PaperActivationNotAllowedError(PaperActivationGovernanceError):
    """Raised whenever M6-01 is asked to create ACTIVE authority."""


class HumanApprovalRequiredError(PaperActivationGovernanceError):
    """Raised when no explicit human command authorizes a transition."""


class GovernanceTransitionError(PaperActivationGovernanceError):
    """Raised for a forbidden approval lifecycle transition."""


class RevocationAuditRepository(Protocol):
    async def save_revocation_audit(
        self, audit: RiskAuthorizationRevocationAuditRecord
    ) -> RiskAuthorizationRevocationAuditRecord: ...


class GovernanceRepository(Protocol):
    async def create_approval(
        self, approval: PaperGovernanceApprovalRecord
    ) -> PaperGovernanceApprovalRecord: ...

    async def get_approval(
        self, approval_id: UUID
    ) -> PaperGovernanceApprovalRecord | None: ...

    async def append_approval_event(
        self, event: PaperGovernanceApprovalEvent
    ) -> PaperGovernanceApprovalEvent: ...

    async def list_approval_events(
        self, approval_id: UUID
    ) -> tuple[PaperGovernanceApprovalEvent, ...]: ...

    async def save_activation_authority(
        self, authority: PaperActivationAuthorityRecord
    ) -> PaperActivationAuthorityRecord: ...


@dataclass(frozen=True, slots=True)
class RevocationOrchestrationResult:
    mode: KillSwitch
    revoked_authorization_ids: tuple[UUID, ...]
    cancellation_required: bool
    close_positions_supported: bool
    historical_execution_unchanged: bool = True


@dataclass(frozen=True, slots=True)
class ApprovalAuthorityBindings:
    account_hash: str
    venue_hash: str
    execution_policy_hash: str
    model_set_hash: str
    market_authority_hash: str
    runtime_policy_hash: str
    instrument_scope_hash: str

    @classmethod
    def from_approval(
        cls, approval: PaperGovernanceApprovalRecord
    ) -> "ApprovalAuthorityBindings":
        return cls(
            account_hash=approval.account_hash,
            venue_hash=approval.venue_hash,
            execution_policy_hash=approval.execution_policy_hash,
            model_set_hash=approval.model_set_hash,
            market_authority_hash=approval.market_authority_hash,
            runtime_policy_hash=approval.runtime_policy_hash,
            instrument_scope_hash=approval.instrument_scope_hash,
        )


@dataclass(frozen=True, slots=True)
class ExplicitHumanGovernanceCommand:
    approval_id: UUID
    event_type: GovernanceEventType
    actor_ref: str
    reason: str
    effective_at: datetime
    bindings: ApprovalAuthorityBindings | None = None
    authority: Literal["EXPLICIT_HUMAN_COMMAND"] = "EXPLICIT_HUMAN_COMMAND"

    def __post_init__(self) -> None:
        if not self.actor_ref.strip() or not self.reason.strip():
            raise HumanApprovalRequiredError(
                "Explicit human actor and reason are required."
            )
        if self.effective_at.tzinfo is None:
            raise HumanApprovalRequiredError(
                "Human governance command time must be timezone-aware."
            )


class KillSwitchAuthorizationRevocationService:
    """Connect operational switch facts to the existing revoke ledger."""

    def __init__(
        self,
        authorizations: RiskAuthorizationBundleRepository,
        audits: RevocationAuditRepository,
        policy: KillSwitchAuthorizationRevocationPolicy,
    ) -> None:
        self._authorizations = authorizations
        self._audits = audits
        self._policy = policy

    async def apply(
        self, fact: KillSwitchActivationFact
    ) -> RevocationOrchestrationResult:
        if fact.mode is KillSwitch.CANCEL_OPEN_ORDERS:
            return RevocationOrchestrationResult(
                mode=fact.mode,
                revoked_authorization_ids=(),
                cancellation_required=True,
                close_positions_supported=False,
            )
        if fact.mode is KillSwitch.CLOSE_POSITIONS:
            raise PaperActivationGovernanceError(
                "CLOSE_POSITIONS automation is not implemented; cancellation is "
                "not liquidation."
            )
        if fact.mode not in self._policy.applicable_modes:
            raise PaperActivationGovernanceError(
                "Kill-switch mode is outside the revocation policy."
            )
        candidates = await self._authorizations.list_active_eligible(
            current_time=fact.effective_at
        )
        revoked: list[UUID] = []
        for recovered in candidates:
            authorization_id = recovered.bundle.authorization.authorization_id
            try:
                await self._authorizations.revoke(
                    authorization_id,
                    reason=AuthorizationRevocationReason.OPERATIONAL_STATE_CHANGED,
                    revoked_at=fact.effective_at,
                    authority=f"M6_KILL_SWITCH:{fact.switch_event_id}",
                )
            except IllegalAuthorizationTransitionError:
                # A concurrent consume that committed first is a legal historical fact.
                continue
            audit = RiskAuthorizationRevocationAuditRecord.create(
                authorization_id=authorization_id,
                fact=fact,
                policy=self._policy,
                created_at=fact.effective_at,
            )
            await self._audits.save_revocation_audit(audit)
            revoked.append(authorization_id)
        return RevocationOrchestrationResult(
            mode=fact.mode,
            revoked_authorization_ids=tuple(revoked),
            cancellation_required=False,
            close_positions_supported=False,
        )


_TRANSITIONS: dict[GovernanceLifecycle, frozenset[GovernanceLifecycle]] = {
    GovernanceLifecycle.DRAFT: frozenset(
        {GovernanceLifecycle.APPROVED, GovernanceLifecycle.REVOKED}
    ),
    GovernanceLifecycle.APPROVED: frozenset(
        {
            GovernanceLifecycle.SUSPENDED,
            GovernanceLifecycle.REVOKED,
            GovernanceLifecycle.EXPIRED,
        }
    ),
    GovernanceLifecycle.SUSPENDED: frozenset(
        {
            GovernanceLifecycle.APPROVED,
            GovernanceLifecycle.REVOKED,
            GovernanceLifecycle.EXPIRED,
        }
    ),
    GovernanceLifecycle.REVOKED: frozenset(),
    GovernanceLifecycle.EXPIRED: frozenset(),
}


class PaperGovernanceApprovalService:
    """Human-command-only append-only approval state machine."""

    def __init__(self, repository: GovernanceRepository) -> None:
        self._repository = repository

    async def create_draft(
        self, approval: PaperGovernanceApprovalRecord
    ) -> PaperGovernanceApprovalRecord:
        if approval.status is not GovernanceLifecycle.DRAFT:
            raise GovernanceTransitionError("Only a DRAFT may be created.")
        stored = await self._repository.create_approval(approval)
        created = PaperGovernanceApprovalEvent.create(
            approval_id=approval.approval_id,
            sequence=1,
            event_type=GovernanceEventType.CREATED,
            event_at=approval.created_at,
            actor_ref=approval.approver_ref,
            reason="immutable governance draft created",
            authority="SYNTHETIC_TEST_ONLY",
        )
        await self._repository.append_approval_event(created)
        return stored

    async def transition(
        self, command: ExplicitHumanGovernanceCommand
    ) -> PaperGovernanceApprovalEvent:
        approval = await self._repository.get_approval(command.approval_id)
        if approval is None:
            raise GovernanceTransitionError("Approval does not exist.")
        events = await self._repository.list_approval_events(command.approval_id)
        if command.event_type is GovernanceEventType.APPROVED and (
            command.bindings != ApprovalAuthorityBindings.from_approval(approval)
        ):
            raise GovernanceTransitionError(
                "Approval authority bindings are absent or differ."
            )
        current = self.current_state(approval, events)
        target = GovernanceLifecycle(command.event_type.value)
        if target not in _TRANSITIONS[current]:
            if events and events[-1].event_type is command.event_type:
                candidate = PaperGovernanceApprovalEvent.create(
                    approval_id=command.approval_id,
                    sequence=events[-1].sequence,
                    event_type=command.event_type,
                    event_at=command.effective_at,
                    actor_ref=command.actor_ref,
                    reason=command.reason,
                    authority=command.authority,
                )
                if candidate == events[-1]:
                    return events[-1]
            raise GovernanceTransitionError(
                f"Governance transition {current.value}->{target.value} is forbidden."
            )
        event = PaperGovernanceApprovalEvent.create(
            approval_id=command.approval_id,
            sequence=len(events) + 1,
            event_type=command.event_type,
            event_at=command.effective_at,
            actor_ref=command.actor_ref,
            reason=command.reason,
            authority=command.authority,
        )
        return await self._repository.append_approval_event(event)

    @staticmethod
    def current_state(
        approval: PaperGovernanceApprovalRecord,
        events: tuple[PaperGovernanceApprovalEvent, ...],
    ) -> GovernanceLifecycle:
        state = approval.status
        for event in events:
            if event.event_type is GovernanceEventType.CREATED:
                continue
            state = GovernanceLifecycle(event.event_type.value)
        return state


class PaperActivationAuthorityService:
    """Prepare non-active activation authority and validate immutable bindings."""

    def __init__(self, repository: GovernanceRepository) -> None:
        self._repository = repository

    async def create_draft(
        self, authority: PaperActivationAuthorityRecord
    ) -> PaperActivationAuthorityRecord:
        if authority.state is ActivationAuthorityState.ACTIVE:
            raise PaperActivationNotAllowedError(
                "PAPER_ACTIVATION_NOT_ALLOWED_IN_PREREQUISITE_MILESTONE"
            )
        return await self._repository.save_activation_authority(authority)

    async def create_active(self, *_: object, **__: object) -> None:
        raise PaperActivationNotAllowedError(
            "PAPER_ACTIVATION_NOT_ALLOWED_IN_PREREQUISITE_MILESTONE"
        )

    @staticmethod
    def is_eligible(
        authority: PaperActivationAuthorityRecord,
        approval: PaperGovernanceApprovalRecord,
        approval_state: GovernanceLifecycle,
        *,
        at: datetime,
    ) -> bool:
        return all(
            (
                approval_state is GovernanceLifecycle.APPROVED,
                authority.state is ActivationAuthorityState.READY_FOR_REVIEW,
                authority.authority_matches(approval),
                at >= authority.effective_from,
                authority.expires_at is None or at < authority.expires_at,
                at >= approval.effective_from,
                approval.expires_at is None or at < approval.expires_at,
            )
        )
