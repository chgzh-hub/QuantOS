"""M6-01 Paper activation prerequisite and governance tests."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ParamSpec
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.governance.paper_activation import (
    ActivationAuthorityState,
    FeedReadinessStatus,
    GovernanceEventType,
    GovernanceLifecycle,
    InstrumentScopeStatus,
    KillSwitchActivationFact,
    KillSwitchAuthorizationRevocationPolicy,
    OperationalPaperMarketDataAuthority,
    PaperActivationAuthorityRecord,
    PaperActivationDryRunV2,
    PaperActivationInstrumentScope,
    PaperClosePositionsCapabilityDecision,
    PaperGovernanceApprovalEvent,
    PaperGovernanceApprovalRecord,
    PaperMarketFeedReadiness,
)
from quantos.governance.paper_activation_artifacts import (
    M5_CLOSURE_HASH,
    M6FailureInjection,
    M6PaperActivationArtifactStore,
    PaperActivationPreflightV2,
    create_m6_paper_activation_artifacts,
)
from quantos.governance.paper_activation_failure_injection import (
    InjectedPaperActivationFault,
    PaperActivationFailureInjector,
    required_paper_activation_faults,
)
from quantos.governance.paper_activation_service import (
    ApprovalAuthorityBindings,
    ExplicitHumanGovernanceCommand,
    GovernanceTransitionError,
    KillSwitchAuthorizationRevocationService,
    PaperActivationAuthorityService,
    PaperActivationGovernanceError,
    PaperActivationNotAllowedError,
    PaperGovernanceApprovalService,
)
from quantos.risk.authorization import (
    AuthorizationConsumptionState,
    ConsumptionAttemptStatus,
    RiskAuthorizationStatus,
)
from quantos.risk.enums import KillSwitch

P = ParamSpec("P")


def _sync_test(
    function: Callable[P, Coroutine[Any, Any, None]],
) -> Callable[P, None]:
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> None:
        asyncio.run(function(*args, **kwargs))

    return wrapper


NOW = datetime(2026, 10, 5, 2, 0, tzinfo=UTC)
HASH_A = "a" * 64
HASH_B = "b" * 64
HASH_C = "c" * 64
HASH_D = "d" * 64
HASH_E = "e" * 64
HASH_F = "f" * 64
HASH_1 = "1" * 64


def _approval() -> PaperGovernanceApprovalRecord:
    return PaperGovernanceApprovalRecord.create_draft(
        governance_version="1.0.0",
        account_hash=HASH_A,
        venue_hash=HASH_B,
        execution_policy_hash=HASH_C,
        model_set_hash=HASH_D,
        market_authority_hash=HASH_E,
        runtime_policy_hash=HASH_F,
        instrument_scope_hash=HASH_1,
        effective_from=NOW,
        expires_at=NOW + timedelta(days=1),
        approver_ref="pending-human-approval",
        created_at=NOW,
    )


def _scope() -> PaperActivationInstrumentScope:
    return PaperActivationInstrumentScope.not_configured(
        version="1.0.0",
        venue_identity="INTERNAL_DURABLE_PAPER_VENUE",
        execution_policy_hash=HASH_C,
        model_set_hash=HASH_D,
        market_authority_hash=HASH_E,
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


class MemoryGovernanceRepository:
    def __init__(self) -> None:
        self.approvals: dict[UUID, PaperGovernanceApprovalRecord] = {}
        self.events: dict[UUID, list[PaperGovernanceApprovalEvent]] = {}
        self.authorities: dict[UUID, PaperActivationAuthorityRecord] = {}

    async def create_approval(
        self, value: PaperGovernanceApprovalRecord
    ) -> PaperGovernanceApprovalRecord:
        existing = self.approvals.get(value.approval_id)
        if existing is not None and existing != value:
            raise ValueError("conflict")
        self.approvals[value.approval_id] = value
        return value

    async def get_approval(
        self, approval_id: UUID
    ) -> PaperGovernanceApprovalRecord | None:
        return self.approvals.get(approval_id)

    async def append_approval_event(
        self, value: PaperGovernanceApprovalEvent
    ) -> PaperGovernanceApprovalEvent:
        events = self.events.setdefault(value.approval_id, [])
        if events and events[-1] == value:
            return events[-1]
        if value.sequence != len(events) + 1:
            raise ValueError("sequence conflict")
        events.append(value)
        return value

    async def list_approval_events(
        self, approval_id: UUID
    ) -> tuple[PaperGovernanceApprovalEvent, ...]:
        return tuple(self.events.get(approval_id, []))

    async def save_activation_authority(
        self, value: PaperActivationAuthorityRecord
    ) -> PaperActivationAuthorityRecord:
        self.authorities[value.activation_id] = value
        return value


class MemoryAuthorizationRepository:
    def __init__(self, authorization_id: UUID) -> None:
        self.authorization_id = authorization_id
        self.revoked = False

    async def list_active_eligible(self, *, current_time: datetime) -> tuple[Any, ...]:
        del current_time
        if self.revoked:
            return ()
        candidate = SimpleNamespace(
            bundle=SimpleNamespace(
                authorization=SimpleNamespace(authorization_id=self.authorization_id)
            )
        )
        return (candidate,)

    async def revoke(self, authorization_id: UUID, **_: object) -> object:
        assert authorization_id == self.authorization_id
        self.revoked = True
        return object()


class MemoryAuditRepository:
    def __init__(self) -> None:
        self.values: dict[UUID, object] = {}

    async def save_revocation_audit(self, audit: Any) -> Any:
        self.values[audit.audit_id] = audit
        return audit


def test_policy_is_versioned_deterministic_and_available_only() -> None:
    first = KillSwitchAuthorizationRevocationPolicy.create(
        version="1.0.0", created_at=NOW
    )
    second = KillSwitchAuthorizationRevocationPolicy.create(
        version="1.0.0", created_at=NOW
    )
    assert first == second
    assert first.applicable_modes == (KillSwitch.STOP_NEW_ORDERS,)
    assert first.affected_statuses == (RiskAuthorizationStatus.AUTHORIZED,)
    assert first.affected_consumption_states == (
        AuthorizationConsumptionState.AVAILABLE,
    )


def test_close_positions_is_explicitly_not_implemented() -> None:
    value = PaperClosePositionsCapabilityDecision.create()
    assert not value.implemented
    assert value.minimum_scope_restriction == "AUTOMATED_CLOSE_POSITIONS_EXCLUDED"
    assert "CLOSE_POSITIONS is not CANCEL_OPEN_ORDERS" in value.unsupported_semantics


def test_feed_is_not_configured_and_synthetic_cannot_be_authority() -> None:
    readiness = PaperMarketFeedReadiness.evaluate(authority=None)
    assert readiness.status is FeedReadinessStatus.NOT_CONFIGURED
    with pytest.raises(ValidationError):
        OperationalPaperMarketDataAuthority.model_validate(
            {
                "authority_id": UUID(int=0),
                "version": "1",
                "source_class": "SYNTHETIC_ENGINEERING",
                "environment": "PAPER",
                "instrument_allowlist_hash": HASH_A,
                "schema_contract": ("typed",),
                "timestamp_policy": "aware",
                "freshness_policy": "bounded",
                "reconnect_policy": "revalidate",
                "outage_policy": "fail closed",
                "source_identity": "synthetic",
                "provenance_hash": HASH_B,
                "authority_hash": HASH_C,
            }
        )


def test_instrument_scope_does_not_auto_populate_research_symbols() -> None:
    scope = _scope()
    assert scope.instruments == ()
    assert scope.exchanges == ()
    assert scope.status is InstrumentScopeStatus.INSTRUMENT_ALLOWLIST_NOT_CONFIGURED
    assert scope.allowed_order_types == ("MARKET", "LIMIT")
    assert scope.allowed_tif == ("DAY",)


def test_dry_run_always_denies_actual_activation_with_specific_blockers() -> None:
    result = PaperActivationDryRunV2.evaluate(
        technical_ready=True,
        approval=None,
        scope=_scope(),
        feed=PaperMarketFeedReadiness.evaluate(authority=None),
        kill_switch_ready=True,
        blockers=(
            "PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL",
            "INSTRUMENT_ALLOWLIST_NOT_CONFIGURED",
            "HUMAN_GOVERNANCE_APPROVAL_ABSENT",
        ),
    )
    assert not result.actual_activation_allowed
    assert not result.paper_enabled
    assert not result.live_enabled
    assert result.blocker_codes[0] == "PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL"


_sync_test


@_sync_test
async def test_governance_requires_explicit_human_command_and_is_append_only() -> None:
    repository = MemoryGovernanceRepository()
    service = PaperGovernanceApprovalService(repository)
    approval = _approval()
    await service.create_draft(approval)
    command = ExplicitHumanGovernanceCommand(
        approval_id=approval.approval_id,
        event_type=GovernanceEventType.APPROVED,
        actor_ref="human-change-ticket-42",
        reason="explicit test-only approval shape",
        effective_at=NOW + timedelta(seconds=1),
        bindings=ApprovalAuthorityBindings.from_approval(approval),
    )
    event = await service.transition(command)
    assert event.authority == "EXPLICIT_HUMAN_COMMAND"
    events = await repository.list_approval_events(approval.approval_id)
    assert service.current_state(approval, events) is GovernanceLifecycle.APPROVED
    assert await service.transition(command) == event


_sync_test


@_sync_test
async def test_terminal_governance_transition_fails_closed() -> None:
    repository = MemoryGovernanceRepository()
    service = PaperGovernanceApprovalService(repository)
    approval = _approval()
    await service.create_draft(approval)
    revoke = ExplicitHumanGovernanceCommand(
        approval_id=approval.approval_id,
        event_type=GovernanceEventType.REVOKED,
        actor_ref="human-ref",
        reason="revoke",
        effective_at=NOW + timedelta(seconds=1),
    )
    await service.transition(revoke)
    with pytest.raises(GovernanceTransitionError):
        await service.transition(
            ExplicitHumanGovernanceCommand(
                approval_id=approval.approval_id,
                event_type=GovernanceEventType.APPROVED,
                actor_ref="human-ref",
                reason="forbidden resume",
                effective_at=NOW + timedelta(seconds=2),
            )
        )


_sync_test


@_sync_test
async def test_stop_new_orders_reuses_existing_revoke_and_writes_audit() -> None:
    authorization_id = UUID("782a392a-a0bd-5cde-9f09-698735eb7902")
    authorizations = MemoryAuthorizationRepository(authorization_id)
    audits = MemoryAuditRepository()
    policy = KillSwitchAuthorizationRevocationPolicy.create(
        version="1.0.0", created_at=NOW
    )
    service = KillSwitchAuthorizationRevocationService(
        authorizations,  # type: ignore[arg-type]
        audits,
        policy,
    )
    fact = KillSwitchActivationFact.create(
        mode=KillSwitch.STOP_NEW_ORDERS,
        correlation_id=UUID("f884904f-cc6c-581c-9218-82082429e561"),
        effective_at=NOW,
        authority="operational-kill-switch",
    )
    result = await service.apply(fact)
    assert result.revoked_authorization_ids == (authorization_id,)
    assert len(audits.values) == 1
    assert (await service.apply(fact)).revoked_authorization_ids == ()


_sync_test


@_sync_test
async def test_cancel_routes_to_formal_path_and_close_positions_is_unsupported() -> (
    None
):
    service = KillSwitchAuthorizationRevocationService(
        MemoryAuthorizationRepository(UUID(int=1)),  # type: ignore[arg-type]
        MemoryAuditRepository(),
        KillSwitchAuthorizationRevocationPolicy.create(version="1.0.0", created_at=NOW),
    )
    cancel = KillSwitchActivationFact.create(
        mode=KillSwitch.CANCEL_OPEN_ORDERS,
        correlation_id=UUID(int=2),
        effective_at=NOW,
        authority="operator",
    )
    assert (await service.apply(cancel)).cancellation_required
    close = KillSwitchActivationFact.create(
        mode=KillSwitch.CLOSE_POSITIONS,
        correlation_id=UUID(int=3),
        effective_at=NOW,
        authority="operator",
    )
    with pytest.raises(PaperActivationGovernanceError):
        await service.apply(close)


_sync_test


@_sync_test
async def test_active_authority_is_hard_blocked_and_binding_change_denies() -> None:
    approval = _approval()
    authority = _authority(approval)
    repository = MemoryGovernanceRepository()
    service = PaperActivationAuthorityService(repository)
    assert await service.create_draft(authority) == authority
    with pytest.raises(PaperActivationNotAllowedError):
        await service.create_active()
    assert service.is_eligible(
        authority,
        approval,
        GovernanceLifecycle.APPROVED,
        at=NOW + timedelta(minutes=1),
    )
    changed = approval.model_copy(update={"venue_hash": HASH_A})
    assert not service.is_eligible(
        authority,
        changed,
        GovernanceLifecycle.APPROVED,
        at=NOW + timedelta(minutes=1),
    )


def test_domain_constructor_rejects_active_even_without_service() -> None:
    approval = _approval()
    values = _authority(approval).model_dump(mode="python")
    values.pop("activation_id")
    values.pop("activation_hash")
    values["state"] = ActivationAuthorityState.ACTIVE
    with pytest.raises(ValueError, match="prohibits ACTIVE"):
        PaperActivationAuthorityRecord.create_draft(**values)


def test_preflight_returns_structured_missing_authorities() -> None:
    result = PaperActivationPreflightV2.evaluate(
        database_ready=True,
        migrations_ready=True,
        operational_feed_ready=False,
        instrument_scope_ready=False,
        governance_approval_present=False,
        activation_authority_present=False,
    )
    assert len(result.checks) == 21
    assert set(result.blocker_codes) == {
        "OPERATIONAL_MARKET_FEED",
        "INSTRUMENT_ALLOWLIST",
        "HUMAN_GOVERNANCE_APPROVAL",
        "PAPER_ACTIVATION_AUTHORITY",
    }
    assert not result.actual_activation_allowed


def test_four_artifacts_bind_m5_and_freeze_56_scenarios() -> None:
    architecture, decision, evaluation, registry = (
        create_m6_paper_activation_artifacts()
    )
    assert architecture.m5_closure_hash == M5_CLOSURE_HASH
    assert decision.architecture_hash == architecture.architecture_hash
    assert evaluation.decision_hash == decision.decision_hash
    assert len(evaluation.scenarios) == 56
    assert evaluation.failure_injections == tuple(M6FailureInjection)
    assert registry.m5_closure_hash == M5_CLOSURE_HASH
    assert registry.remaining_activation_blockers == (
        "PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL",
        "INSTRUMENT_ALLOWLIST_NOT_CONFIGURED",
        "HUMAN_GOVERNANCE_APPROVAL_ABSENT",
        "PAPER_ACTIVATION_AUTHORITY_ABSENT",
        "PAPER_ENVIRONMENT_DISABLED",
    )
    assert not registry.paper_activation_authorized


def test_artifacts_reload_and_tamper_fails_closed(tmp_path: Path) -> None:
    artifacts = create_m6_paper_activation_artifacts()
    store = M6PaperActivationArtifactStore(tmp_path)
    store.write_all(artifacts)
    assert store.load_all() == artifacts
    payload = (
        store.paths()[0]
        .read_text()
        .replace("INTERNAL_DURABLE_PAPER_VENUE", "UNAUTHORIZED_VENUE")
    )
    store.paths()[0].write_text(payload)
    with pytest.raises(ValidationError):
        store.load_all()


def test_zero_side_effect_gate_is_all_zero() -> None:
    evaluation = create_m6_paper_activation_artifacts()[2]
    assert set(evaluation.zero_side_effects.model_dump().values()) == {0}
    assert evaluation.state == (
        "M6_PAPER_ACTIVATION_PREREQUISITES_PARTIALLY_REMEDIATED"
    )
    assert evaluation.handoff == ("READY_FOR_NEXT_ACTIVATION_PREREQUISITE_MILESTONE")


def test_consumption_status_contract_remains_unchanged() -> None:
    assert ConsumptionAttemptStatus.CONSUMED.value == "consumed"
    assert ConsumptionAttemptStatus.REVOKED.value == "revoked"


def test_all_failure_injection_seams_are_armed_deterministically() -> None:
    faults = required_paper_activation_faults()
    assert len(faults) == 24
    for fault in faults:
        injector = PaperActivationFailureInjector(fault)
        with pytest.raises(InjectedPaperActivationFault) as caught:
            injector.hit(fault)
        assert caught.value.fault is fault

    PaperActivationFailureInjector().hit(M6FailureInjection.ACTIVATION_ATTEMPT_DENIED)
