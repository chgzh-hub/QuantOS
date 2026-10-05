"""PostgreSQL integration for M6-01 governance and revocation safety."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete

from quantos.config import Settings
from quantos.db import create_database_resources
from quantos.governance.paper_activation import (
    ActivationAuthorityState,
    GovernanceEventType,
    GovernanceLifecycle,
    KillSwitchActivationFact,
    KillSwitchAuthorizationRevocationPolicy,
    PaperActivationAuthorityRecord,
    PaperGovernanceApprovalRecord,
    RiskAuthorizationRevocationAuditRecord,
)
from quantos.governance.paper_activation_service import (
    ApprovalAuthorityBindings,
    ExplicitHumanGovernanceCommand,
    PaperActivationAuthorityService,
    PaperGovernanceApprovalService,
)
from quantos.persistence.exceptions import IllegalAuthorizationTransitionError
from quantos.persistence.models import (
    ExecutionAttemptORM,
    ExecutionAuditRecordORM,
    PaperActivationAuthorityORM,
    PaperGovernanceApprovalEventORM,
    PaperGovernanceApprovalORM,
    RiskAuditRecordORM,
    RiskAuthorizationEventORM,
    RiskAuthorizationORM,
    RiskAuthorizationRevocationAuditORM,
    RiskEvaluationORM,
)
from quantos.persistence.repositories.paper_activation_governance import (
    PaperGovernanceConflictError,
    SQLAlchemyPaperActivationGovernanceRepository,
)
from quantos.persistence.repositories.risk_authorization import (
    SQLAlchemyRiskAuthorizationBundleRepository,
)
from quantos.risk.authorization import (
    AuthorizationConsumptionState,
    AuthorizationRevocationReason,
    ConsumptionAttemptStatus,
    RiskAuthorizationStatus,
)
from quantos.risk.authorization_synthetic import synthetic_authorization_bundle
from quantos.risk.enums import KillSwitch
from quantos.risk.limit_synthetic import SYNTHETIC_LIMIT_NOW

NOW = datetime(2026, 10, 5, 2, 0, tzinfo=UTC)
HASHES = tuple(character * 64 for character in "abcdef1")


async def _clear(session_factory: object) -> None:
    factory = session_factory
    async with factory() as session:  # type: ignore[operator]
        for model in (
            RiskAuthorizationRevocationAuditORM,
            PaperActivationAuthorityORM,
            PaperGovernanceApprovalEventORM,
            PaperGovernanceApprovalORM,
            ExecutionAuditRecordORM,
            ExecutionAttemptORM,
            RiskAuthorizationEventORM,
            RiskAuthorizationORM,
            RiskAuditRecordORM,
            RiskEvaluationORM,
        ):
            await session.execute(delete(model))
        await session.commit()


def _approval() -> PaperGovernanceApprovalRecord:
    return PaperGovernanceApprovalRecord.create_draft(
        governance_version="1.0.0",
        account_hash=HASHES[0],
        venue_hash=HASHES[1],
        execution_policy_hash=HASHES[2],
        model_set_hash=HASHES[3],
        market_authority_hash=HASHES[4],
        runtime_policy_hash=HASHES[5],
        instrument_scope_hash=HASHES[6],
        effective_from=NOW,
        expires_at=NOW + timedelta(days=1),
        approver_ref="pending-human",
        created_at=NOW,
    )


def _authority(
    approval: PaperGovernanceApprovalRecord,
) -> PaperActivationAuthorityRecord:
    return PaperActivationAuthorityRecord.create_draft(
        approval_id=approval.approval_id,
        approval_hash=approval.approval_hash,
        instrument_scope_hash=approval.instrument_scope_hash,
        account_hash=approval.account_hash,
        venue_hash=approval.venue_hash,
        execution_policy_hash=approval.execution_policy_hash,
        model_set_hash=approval.model_set_hash,
        market_authority_hash=approval.market_authority_hash,
        runtime_policy_hash=approval.runtime_policy_hash,
        effective_from=NOW,
        expires_at=NOW + timedelta(days=1),
        state=ActivationAuthorityState.READY_FOR_REVIEW,
        approver_ref="human-ref",
        created_at=NOW,
    )


def _command(
    approval: PaperGovernanceApprovalRecord,
    event_type: GovernanceEventType,
    *,
    offset: int,
) -> ExplicitHumanGovernanceCommand:
    return ExplicitHumanGovernanceCommand(
        approval_id=approval.approval_id,
        event_type=event_type,
        actor_ref=f"human-ticket-{event_type.value.lower()}",
        reason=f"explicit {event_type.value.lower()} command",
        effective_at=NOW + timedelta(seconds=offset),
        bindings=(
            ApprovalAuthorityBindings.from_approval(approval)
            if event_type is GovernanceEventType.APPROVED
            else None
        ),
    )


def test_governance_restart_exact_retry_and_invalidation(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            repository = SQLAlchemyPaperActivationGovernanceRepository(
                resources.session_factory
            )
            service = PaperGovernanceApprovalService(repository)
            approval = _approval()
            assert await service.create_draft(approval) == approval
            assert await service.create_draft(approval) == approval
            approved = await service.transition(
                _command(approval, GovernanceEventType.APPROVED, offset=1)
            )

            restarted = SQLAlchemyPaperActivationGovernanceRepository(
                resources.session_factory
            )
            loaded = await restarted.get_approval(approval.approval_id)
            events = await restarted.list_approval_events(approval.approval_id)
            assert loaded == approval
            assert events[-1] == approved
            assert (
                PaperGovernanceApprovalService.current_state(approval, events)
                is GovernanceLifecycle.APPROVED
            )

            activation = _authority(approval)
            activation_service = PaperActivationAuthorityService(restarted)
            assert await activation_service.create_draft(activation) == activation
            assert (
                await restarted.get_activation_authority(activation.activation_id)
                == activation
            )
            changed = approval.model_copy(update={"runtime_policy_hash": HASHES[0]})
            assert not activation_service.is_eligible(
                activation,
                changed,
                GovernanceLifecycle.APPROVED,
                at=NOW + timedelta(minutes=1),
            )

            await PaperGovernanceApprovalService(restarted).transition(
                _command(approval, GovernanceEventType.REVOKED, offset=2)
            )
            final_events = await restarted.list_approval_events(approval.approval_id)
            assert (
                PaperGovernanceApprovalService.current_state(approval, final_events)
                is GovernanceLifecycle.REVOKED
            )
            assert not activation_service.is_eligible(
                activation,
                approval,
                GovernanceLifecycle.REVOKED,
                at=NOW + timedelta(minutes=1),
            )
        finally:
            await _clear(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("left", "right"),
    [
        (GovernanceEventType.APPROVED, GovernanceEventType.APPROVED),
        (GovernanceEventType.APPROVED, GovernanceEventType.REVOKED),
    ],
)
def test_concurrent_governance_transition_has_one_semantic_winner(
    test_database_settings: Settings,
    left: GovernanceEventType,
    right: GovernanceEventType,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            repository = SQLAlchemyPaperActivationGovernanceRepository(
                resources.session_factory
            )
            approval = _approval()
            await PaperGovernanceApprovalService(repository).create_draft(approval)
            first = PaperGovernanceApprovalService(
                SQLAlchemyPaperActivationGovernanceRepository(resources.session_factory)
            )
            second = PaperGovernanceApprovalService(
                SQLAlchemyPaperActivationGovernanceRepository(resources.session_factory)
            )
            results = await asyncio.gather(
                first.transition(_command(approval, left, offset=1)),
                second.transition(_command(approval, right, offset=2)),
                return_exceptions=True,
            )
            assert sum(not isinstance(item, BaseException) for item in results) == 1
            assert sum(isinstance(item, BaseException) for item in results) == 1
            assert isinstance(
                next(item for item in results if isinstance(item, BaseException)),
                PaperGovernanceConflictError,
            )
            events = await repository.list_approval_events(approval.approval_id)
            assert len(events) == 2
        finally:
            await _clear(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_consume_vs_revoke_race_never_consumes_after_revoke(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            bundle = synthetic_authorization_bundle("pass")
            repository = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            await repository.persist_bundle(bundle)
            results = await asyncio.gather(
                repository.consume(
                    bundle.authorization.authorization_id,
                    consumed_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
                    authority="execution:race",
                ),
                repository.revoke(
                    bundle.authorization.authorization_id,
                    reason=AuthorizationRevocationReason.OPERATIONAL_STATE_CHANGED,
                    revoked_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
                    authority="M6_KILL_SWITCH:race",
                ),
                return_exceptions=True,
            )
            recovered = await repository.get_by_authorization_id(
                bundle.authorization.authorization_id,
                current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=2),
            )
            assert recovered is not None
            if (
                recovered.state.consumption_state
                is AuthorizationConsumptionState.CONSUMED
            ):
                assert results[0] is ConsumptionAttemptStatus.CONSUMED
                assert isinstance(results[1], IllegalAuthorizationTransitionError)
                assert recovered.state.status is RiskAuthorizationStatus.AUTHORIZED
            else:
                assert recovered.state.status is RiskAuthorizationStatus.REVOKED
                assert results[0] is ConsumptionAttemptStatus.REVOKED
                assert not isinstance(results[1], BaseException)
            assert not (
                recovered.state.status is RiskAuthorizationStatus.REVOKED
                and recovered.state.consumption_state
                is AuthorizationConsumptionState.CONSUMED
            )
        finally:
            await _clear(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_revocation_audit_persists_reloads_and_exact_retry_is_idempotent(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            bundle = synthetic_authorization_bundle("pass")
            authorizations = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            governance = SQLAlchemyPaperActivationGovernanceRepository(
                resources.session_factory
            )
            await authorizations.persist_bundle(bundle)
            policy = KillSwitchAuthorizationRevocationPolicy.create(
                version="1.0.0", created_at=NOW
            )
            fact = KillSwitchActivationFact.create(
                mode=KillSwitch.STOP_NEW_ORDERS,
                correlation_id=bundle.authorization.correlation_id,
                effective_at=NOW,
                authority="operational-switch",
            )
            audit = RiskAuthorizationRevocationAuditRecord.create(
                authorization_id=bundle.authorization.authorization_id,
                fact=fact,
                policy=policy,
                created_at=NOW,
            )
            assert await governance.save_revocation_audit(audit) == audit
            assert await governance.save_revocation_audit(audit) == audit
            restarted = SQLAlchemyPaperActivationGovernanceRepository(
                resources.session_factory
            )
            assert await restarted.get_revocation_audit(audit.audit_id) == audit
        finally:
            await _clear(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())
