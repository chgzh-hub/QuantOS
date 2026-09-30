"""PostgreSQL integration tests for the M3-06 authorization ledger."""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from quantos.config import Settings
from quantos.core.enums import RiskDecisionType
from quantos.db import create_database_resources
from quantos.persistence.exceptions import (
    AuthorizationConflictError,
    IllegalAuthorizationTransitionError,
)
from quantos.persistence.models import (
    ExecutionAttemptORM,
    ExecutionAuditRecordORM,
    RiskAuditRecordORM,
    RiskAuthorizationEventORM,
    RiskAuthorizationORM,
    RiskEvaluationORM,
)
from quantos.persistence.repositories.risk_authorization import (
    SQLAlchemyRiskAuthorizationBundleRepository,
)
from quantos.risk.authorization import (
    AuthorizationConsumptionState,
    AuthorizationRevocationReason,
    ConsumptionAttemptStatus,
    RiskAuthorizationBundle,
    RiskAuthorizationStatus,
    create_risk_authorization,
)
from quantos.risk.authorization_synthetic import (
    m3_testing_authorization_policy,
    synthetic_authorization_bundle,
)
from quantos.risk.limit_engine import VersionedRiskAuditRecord, VersionedRiskEngine
from quantos.risk.limit_synthetic import (
    SYNTHETIC_LIMIT_NOW,
    build_synthetic_limit_authority,
    p0_no_exposure_limits,
    synthetic_effective_policy,
    synthetic_limit_set,
)
from quantos.services.risk_authorization import RiskAuthorizationService


async def _clear(session_factory: object) -> None:
    typed_factory = session_factory
    async with typed_factory() as session:  # type: ignore[operator]
        for model in (
            ExecutionAuditRecordORM,
            ExecutionAttemptORM,
            RiskAuthorizationEventORM,
            RiskAuthorizationORM,
            RiskAuditRecordORM,
            RiskEvaluationORM,
        ):
            await session.execute(delete(model))
        await session.commit()


async def _counts(session_factory: object) -> tuple[int, int, int, int]:
    typed_factory = session_factory
    async with typed_factory() as session:  # type: ignore[operator]
        values = []
        for model in (
            RiskEvaluationORM,
            RiskAuditRecordORM,
            RiskAuthorizationORM,
            RiskAuthorizationEventORM,
        ):
            count = await session.scalar(select(func.count()).select_from(model))
            values.append(int(count or 0))
        return values[0], values[1], values[2], values[3]


class _FailBeforeAuthorizationRepository(
    SQLAlchemyRiskAuthorizationBundleRepository
):
    async def _before_authorization_insert(
        self, session: AsyncSession, bundle: RiskAuthorizationBundle
    ) -> None:
        raise RuntimeError("synthetic pre-commit crash")


def _conflicting_pass_bundles() -> tuple[
    RiskAuthorizationBundle, RiskAuthorizationBundle
]:
    authority = build_synthetic_limit_authority(
        "m3-06-policy-conflict", target=Decimal("0.5")
    )
    first_policy = p0_no_exposure_limits()
    second_policy = synthetic_effective_policy(
        synthetic_limit_set((), version="1.1.0", name="P0-ALTERNATE"),
        base_policy=authority.original_context.policy,
    )
    bundles = []
    for policy in (first_policy, second_policy):
        evaluation = VersionedRiskEngine().evaluate(
            authority=authority, policy=policy
        )
        audit = VersionedRiskAuditRecord.create(evaluation)
        bundles.append(
            RiskAuthorizationBundle(
                evaluation=evaluation,
                audit_record=audit,
                authorization=create_risk_authorization(
                    context=authority.original_context,
                    effective_policy=policy,
                    evaluation=evaluation,
                    audit_record=audit,
                    authorization_policy=m3_testing_authorization_policy(),
                ),
            )
        )
    return bundles[0], bundles[1]


@pytest.mark.parametrize("fixture", ["pass", "modify", "reject", "exception"])
def test_persists_and_recovers_all_synthetic_decisions(
    test_database_settings: Settings, fixture: str
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            repository = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            bundle = synthetic_authorization_bundle(fixture)  # type: ignore[arg-type]
            persisted = await repository.persist_bundle(bundle)
            restarted = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            recovered = await restarted.get_by_authorization_id(
                bundle.authorization.authorization_id,
                current_time=SYNTHETIC_LIMIT_NOW,
            )
            assert recovered == persisted
            assert await _counts(resources.session_factory) == (1, 1, 1, 0)
            assert recovered is not None
            if fixture in {"pass", "modify"}:
                assert recovered.state.status is RiskAuthorizationStatus.AUTHORIZED
            else:
                assert recovered.state.status is RiskAuthorizationStatus.NOT_AUTHORIZED
            if fixture == "modify":
                effective = recovered.bundle.authorization.effective_intent
                assert effective.target_percent == Decimal("0.60")
                assert (
                    recovered.bundle.authorization.modification_provenance is not None
                )
            if fixture == "exception":
                payload = json.dumps(
                    recovered.bundle.model_dump(mode="json"), sort_keys=True
                )
                assert "sensitive synthetic detail" not in payload
                assert "LIMIT_RULE_EXCEPTION" in payload
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_exact_retry_and_post_commit_acknowledgement_loss_are_idempotent(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            bundle = synthetic_authorization_bundle("pass")
            first = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            committed = await first.persist_bundle(bundle)
            restarted = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            retry = await restarted.persist_bundle(bundle)
            assert retry == committed
            assert await _counts(resources.session_factory) == (1, 1, 1, 0)
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_pre_commit_failure_rolls_back_all_rows(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            repository = _FailBeforeAuthorizationRepository(resources.session_factory)
            with pytest.raises(RuntimeError, match="pre-commit crash"):
                await repository.persist_bundle(synthetic_authorization_bundle("pass"))
            assert await _counts(resources.session_factory) == (0, 0, 0, 0)
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_different_active_authority_for_same_intent_fails_closed(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            repository = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            first, conflict = _conflicting_pass_bundles()
            await repository.persist_bundle(first)
            with pytest.raises(AuthorizationConflictError):
                await repository.persist_bundle(conflict)
            assert await _counts(resources.session_factory) == (1, 1, 1, 0)
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_query_boundaries_explain_authorized_and_rejected_without_reevaluation(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            repository = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            service = RiskAuthorizationService(repository)
            passed = synthetic_authorization_bundle("pass")
            rejected = synthetic_authorization_bundle("reject")
            await repository.persist_bundle(passed)
            await repository.persist_bundle(rejected)
            by_evaluation = await repository.get_by_evaluation_id(
                passed.evaluation.evaluation_id, current_time=SYNTHETIC_LIMIT_NOW
            )
            by_intent = await repository.list_by_order_intent_id(
                rejected.authorization.order_intent_id,
                current_time=SYNTHETIC_LIMIT_NOW,
            )
            by_correlation = await repository.list_by_correlation_id(
                passed.authorization.correlation_id,
                current_time=SYNTHETIC_LIMIT_NOW,
            )
            active = await repository.list_active_eligible(
                current_time=SYNTHETIC_LIMIT_NOW
            )
            rejected_rows = await repository.list_by_decision_status(
                decision_type=RiskDecisionType.REJECT.value,
                authorization_status=RiskAuthorizationStatus.NOT_AUTHORIZED,
                current_time=SYNTHETIC_LIMIT_NOW,
            )
            explained = await service.explain_by_authorization_id(
                rejected.authorization.authorization_id,
                current_time=SYNTHETIC_LIMIT_NOW,
            )
            assert by_evaluation is not None
            assert by_evaluation.bundle == passed
            assert tuple(item.bundle for item in by_intent) == (rejected,)
            assert tuple(item.bundle for item in by_correlation) == (passed,)
            assert tuple(item.bundle for item in active) == (passed,)
            assert tuple(item.bundle for item in rejected_rows) == (rejected,)
            assert explained is not None
            assert explained.bundle.audit_record.limit_facts
            assert explained.bundle.authorization.authorization_status is (
                RiskAuthorizationStatus.NOT_AUTHORIZED
            )
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_concurrent_consumption_has_exactly_one_winner(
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
                    authority="execution:test-a",
                ),
                repository.consume(
                    bundle.authorization.authorization_id,
                    consumed_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=2),
                    authority="execution:test-b",
                ),
            )
            assert sorted(item.value for item in results) == [
                ConsumptionAttemptStatus.ALREADY_CONSUMED.value,
                ConsumptionAttemptStatus.CONSUMED.value,
            ]
            assert await _counts(resources.session_factory) == (1, 1, 1, 1)
            recovered = await repository.get_by_authorization_id(
                bundle.authorization.authorization_id,
                current_time=SYNTHETIC_LIMIT_NOW + timedelta(seconds=3),
            )
            assert recovered is not None
            assert recovered.state.consumption_state is (
                AuthorizationConsumptionState.CONSUMED
            )
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_revoked_expired_and_illegal_transitions_fail_safe(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            repository = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            available = synthetic_authorization_bundle("pass")
            await repository.persist_bundle(available)
            await repository.revoke(
                available.authorization.authorization_id,
                reason=AuthorizationRevocationReason.POLICY_CHANGED,
                revoked_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
                authority="governance:test",
            )
            assert await repository.consume(
                available.authorization.authorization_id,
                consumed_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=2),
                authority="execution:test",
            ) is ConsumptionAttemptStatus.REVOKED

            await _clear(resources.session_factory)
            expiring = synthetic_authorization_bundle("pass", ttl_seconds=10)
            await repository.persist_bundle(expiring)
            assert await repository.consume(
                expiring.authorization.authorization_id,
                consumed_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=10),
                authority="execution:test",
            ) is ConsumptionAttemptStatus.EXPIRED

            await _clear(resources.session_factory)
            consumed = synthetic_authorization_bundle("pass")
            await repository.persist_bundle(consumed)
            assert await repository.consume(
                consumed.authorization.authorization_id,
                consumed_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=1),
                authority="execution:test",
            ) is ConsumptionAttemptStatus.CONSUMED
            with pytest.raises(IllegalAuthorizationTransitionError):
                await repository.revoke(
                    consumed.authorization.authorization_id,
                    reason=AuthorizationRevocationReason.POLICY_CHANGED,
                    revoked_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=2),
                    authority="governance:test",
                )
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_concurrent_conflicting_authorizations_have_one_winner(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            await _clear(resources.session_factory)
            repository = SQLAlchemyRiskAuthorizationBundleRepository(
                resources.session_factory
            )
            first, conflict = _conflicting_pass_bundles()
            results = await asyncio.gather(
                repository.persist_bundle(first),
                repository.persist_bundle(conflict),
                return_exceptions=True,
            )
            failures = [
                item for item in results if isinstance(item, BaseException)
            ]
            successes = [
                item for item in results if not isinstance(item, BaseException)
            ]
            assert len(successes) == 1
            assert len(failures) == 1
            assert isinstance(failures[0], AuthorizationConflictError)
            assert await _counts(resources.session_factory) == (1, 1, 1, 0)
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())
