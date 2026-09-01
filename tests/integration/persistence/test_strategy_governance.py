"""Real PostgreSQL tests for strategy metadata and human approval governance."""

import asyncio
from uuid import UUID, uuid4

import pytest

from quantos.config import Settings
from quantos.core.enums import (
    AssetType,
    AuditAction,
    AuditEntityType,
    StrategyApprovalAction,
    StrategyStatus,
    Timeframe,
)
from quantos.core.models import (
    AuditRecord,
    FrequencySpec,
    Strategy,
    StrategyApprovalRecord,
    StrategySpecification,
    StrategyVersion,
    UniverseSpec,
    is_live_eligible,
)
from quantos.core.strategy_exceptions import (
    HumanApprovalRequiredError,
    ImmutableStrategyVersionError,
    InvalidStrategyTransitionError,
)
from quantos.core.time import utc_now
from quantos.db import create_database_resources
from quantos.persistence import (
    DuplicateStrategyCodeError,
    DuplicateStrategySpecificationError,
    DuplicateStrategyVersionError,
    RepositoryError,
)
from quantos.persistence.repositories import (
    SQLAlchemyAuditRepository,
    SQLAlchemyStrategyApprovalRepository,
    SQLAlchemyStrategyRepository,
    SQLAlchemyStrategySpecificationRepository,
    SQLAlchemyStrategyVersionRepository,
    StrategyApprovalRepository,
    StrategySpecificationRepository,
    StrategyVersionRepository,
)
from quantos.persistence.uow import SQLAlchemyStrategyGovernanceUnitOfWork
from quantos.services import StrategyApprovalService, StrategyVersionService

GIT_SHA = "c" * 40
CODE_SOURCE = "# Demonstration metadata only; no strategy logic."


def make_specification(strategy_id: UUID, version: str) -> StrategySpecification:
    return StrategySpecification(
        strategy_id=strategy_id,
        version=version,
        hypothesis="Demonstration only; no trading logic.",
        universe=UniverseSpec(asset_types=(AssetType.ETF,), symbols=("DEMO",)),
        frequency=FrequencySpec(bar=Timeframe.ONE_DAY),
    )


async def prepare_paper_version(
    version_service: StrategyVersionService,
) -> tuple[Strategy, StrategyVersion, StrategySpecification]:
    strategy = await version_service.create_strategy(
        f"strategy_{uuid4().hex}", "Integration Strategy"
    )
    version = await version_service.create_version(
        strategy.strategy_id,
        "1.0.0",
        code_source=CODE_SOURCE,
        git_commit=GIT_SHA,
    )
    specification = make_specification(strategy.strategy_id, version.version)
    version = await version_service.save_specification(
        version.strategy_version_id, specification
    )
    version = await version_service.transition(
        version.strategy_version_id, StrategyStatus.TESTING
    )
    version = await version_service.transition(
        version.strategy_version_id, StrategyStatus.BACKTESTED
    )
    version = await version_service.transition(
        version.strategy_version_id, StrategyStatus.PAPER
    )
    return strategy, version, specification


def test_strategy_repositories_round_trip_and_duplicate_protection(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        strategies = SQLAlchemyStrategyRepository(resources.session_factory)
        versions = SQLAlchemyStrategyVersionRepository(resources.session_factory)
        specifications = SQLAlchemyStrategySpecificationRepository(
            resources.session_factory
        )
        approvals = SQLAlchemyStrategyApprovalRepository(resources.session_factory)
        unit_of_work = SQLAlchemyStrategyGovernanceUnitOfWork(
            resources.session_factory
        )
        service = StrategyVersionService(strategies, versions, unit_of_work)
        code = f"strategy_{uuid4().hex}"
        try:
            strategy = await service.create_strategy(
                code, "Repository Strategy", "No execution behavior."
            )
            version = await service.create_version(
                strategy.strategy_id,
                "1.0.0",
                code_source=CODE_SOURCE,
                git_commit=GIT_SHA,
            )
            specification = make_specification(strategy.strategy_id, version.version)
            stored_version = await service.save_specification(
                version.strategy_version_id, specification
            )

            assert await strategies.get_by_id(strategy.strategy_id) == strategy
            assert await strategies.get_by_code(code) == strategy
            assert strategy in await strategies.list()
            assert (
                await versions.get_by_id(version.strategy_version_id)
                == stored_version
            )
            assert (
                await versions.get_by_strategy_and_version(
                    strategy.strategy_id, "1.0.0"
                )
                == stored_version
            )
            assert stored_version in await versions.list_by_strategy(
                strategy.strategy_id
            )
            assert (
                await specifications.get_by_strategy_version(
                    version.strategy_version_id
                )
                == specification
            )
            assert await approvals.latest(version.strategy_version_id) is None

            with pytest.raises(DuplicateStrategyCodeError):
                await service.create_strategy(code, "Duplicate")
            with pytest.raises(DuplicateStrategyVersionError):
                await service.create_version(strategy.strategy_id, "1.0.0")
            with pytest.raises(DuplicateStrategySpecificationError):
                await service.save_specification(
                    version.strategy_version_id, specification
                )

            assert not hasattr(StrategyVersionRepository, "update")
            assert not hasattr(StrategyVersionRepository, "delete")
            assert not hasattr(StrategySpecificationRepository, "update")
            assert not hasattr(StrategySpecificationRepository, "delete")
            assert not hasattr(StrategyApprovalRepository, "update")
            assert not hasattr(StrategyApprovalRepository, "delete")
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_lifecycle_human_gate_approval_audit_and_live_eligibility(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        strategies = SQLAlchemyStrategyRepository(resources.session_factory)
        versions = SQLAlchemyStrategyVersionRepository(resources.session_factory)
        approvals = SQLAlchemyStrategyApprovalRepository(resources.session_factory)
        audits = SQLAlchemyAuditRepository(resources.session_factory)
        unit_of_work = SQLAlchemyStrategyGovernanceUnitOfWork(
            resources.session_factory
        )
        version_service = StrategyVersionService(strategies, versions, unit_of_work)
        approval_service = StrategyApprovalService(versions, unit_of_work)
        try:
            _, paper, specification = await prepare_paper_version(version_service)
            assert paper.status is StrategyStatus.PAPER

            for forbidden_actor in (
                "codex",
                "Codex",
                "CODEX",
                "ai",
                "AI",
                "system",
                "automation",
            ):
                with pytest.raises(HumanApprovalRequiredError):
                    await approval_service.approve(
                        paper.strategy_version_id,
                        forbidden_actor,
                        "Automated approval is forbidden.",
                    )

            approved = await approval_service.approve(
                paper.strategy_version_id,
                "human:reviewer-one",
                "Manual paper-stage review completed.",
            )
            assert approved.status is StrategyStatus.APPROVED
            assert approved.approved_by == "human:reviewer-one"
            assert approved.approved_at is not None
            assert is_live_eligible(approved).eligible is True

            with pytest.raises(ImmutableStrategyVersionError):
                await version_service.save_specification(
                    approved.strategy_version_id, specification
                )
            with pytest.raises(ImmutableStrategyVersionError):
                await version_service.set_code_provenance(
                    approved.strategy_version_id, "changed", "d" * 40
                )
            with pytest.raises(ImmutableStrategyVersionError):
                await unit_of_work.set_provenance(
                    approved.strategy_version_id,
                    StrategyStatus.APPROVED,
                    "e" * 64,
                    "f" * 40,
                )
            assert await versions.get_by_id(approved.strategy_version_id) == approved

            paused = await approval_service.pause(
                approved.strategy_version_id,
                "human:operator",
                "Manual safety pause.",
            )
            assert paused.status is StrategyStatus.PAUSED
            assert paused.approved_by == "human:reviewer-one"

            with pytest.raises(HumanApprovalRequiredError):
                await approval_service.resume(
                    paused.strategy_version_id,
                    "system",
                    "System cannot resume approval.",
                )
            resumed = await approval_service.resume(
                paused.strategy_version_id,
                "human:reviewer-two",
                "Fresh manual approval after pause.",
            )
            assert resumed.status is StrategyStatus.APPROVED
            assert resumed.approved_by == "human:reviewer-two"

            revoked = await approval_service.revoke(
                resumed.strategy_version_id,
                "human:reviewer-two",
                "Approval withdrawn.",
            )
            assert revoked.status is StrategyStatus.PAPER
            assert revoked.approved_by == "human:reviewer-two"

            archived = await approval_service.archive(
                revoked.strategy_version_id,
                "human:operator",
                "Lifecycle ended.",
            )
            assert archived.status is StrategyStatus.ARCHIVED
            with pytest.raises(InvalidStrategyTransitionError):
                await approval_service.approve(
                    archived.strategy_version_id,
                    "human:reviewer",
                    "Archived versions cannot return.",
                )

            records = await approvals.list_by_strategy_version(
                paper.strategy_version_id
            )
            assert [record.action for record in records] == [
                StrategyApprovalAction.APPROVE,
                StrategyApprovalAction.PAUSE,
                StrategyApprovalAction.RESUME,
                StrategyApprovalAction.REVOKE,
                StrategyApprovalAction.ARCHIVE,
            ]
            assert await approvals.latest(paper.strategy_version_id) == records[-1]
            for record in records:
                correlated_audits = await audits.list_by_correlation_id(
                    record.correlation_id
                )
                assert len(correlated_audits) == 1
                assert correlated_audits[0].correlation_id == record.correlation_id

            _, rejected_paper, _ = await prepare_paper_version(version_service)
            rejected = await approval_service.reject(
                rejected_paper.strategy_version_id,
                "human:reviewer",
                "Manual rejection.",
            )
            assert rejected.status is StrategyStatus.BACKTESTED
            rejection_record = await approvals.latest(
                rejected_paper.strategy_version_id
            )
            assert rejection_record is not None
            assert rejection_record.action is StrategyApprovalAction.REJECT
            assert len(
                await audits.list_by_correlation_id(rejection_record.correlation_id)
            ) == 1
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_approval_is_forbidden_before_paper_and_after_archive(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        strategies = SQLAlchemyStrategyRepository(resources.session_factory)
        versions = SQLAlchemyStrategyVersionRepository(resources.session_factory)
        unit_of_work = SQLAlchemyStrategyGovernanceUnitOfWork(
            resources.session_factory
        )
        version_service = StrategyVersionService(strategies, versions, unit_of_work)
        approval_service = StrategyApprovalService(versions, unit_of_work)
        try:
            strategy = await version_service.create_strategy(
                f"strategy_{uuid4().hex}", "Transition Strategy"
            )
            draft = await version_service.create_version(
                strategy.strategy_id,
                "1.0.0",
                code_source=CODE_SOURCE,
                git_commit=GIT_SHA,
            )
            draft = await version_service.save_specification(
                draft.strategy_version_id,
                make_specification(strategy.strategy_id, draft.version),
            )
            with pytest.raises(InvalidStrategyTransitionError):
                await approval_service.approve(
                    draft.strategy_version_id, "human:reviewer", "Too early."
                )

            testing = await version_service.transition(
                draft.strategy_version_id, StrategyStatus.TESTING
            )
            with pytest.raises(InvalidStrategyTransitionError):
                await approval_service.approve(
                    testing.strategy_version_id, "human:reviewer", "Too early."
                )

            backtested = await version_service.transition(
                testing.strategy_version_id, StrategyStatus.BACKTESTED
            )
            with pytest.raises(InvalidStrategyTransitionError):
                await approval_service.approve(
                    backtested.strategy_version_id, "human:reviewer", "Too early."
                )

            archived = await approval_service.archive(
                backtested.strategy_version_id,
                "human:operator",
                "Archive the test version.",
            )
            with pytest.raises(InvalidStrategyTransitionError):
                await approval_service.approve(
                    archived.strategy_version_id,
                    "human:reviewer",
                    "Archived cannot approve.",
                )
            with pytest.raises(InvalidStrategyTransitionError):
                await version_service.transition(
                    archived.strategy_version_id, StrategyStatus.TESTING
                )
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_approval_transaction_rolls_back_state_and_record_when_audit_fails(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        strategies = SQLAlchemyStrategyRepository(resources.session_factory)
        versions = SQLAlchemyStrategyVersionRepository(resources.session_factory)
        approvals = SQLAlchemyStrategyApprovalRepository(resources.session_factory)
        audits = SQLAlchemyAuditRepository(resources.session_factory)
        unit_of_work = SQLAlchemyStrategyGovernanceUnitOfWork(
            resources.session_factory
        )
        version_service = StrategyVersionService(strategies, versions, unit_of_work)
        try:
            _, paper, _ = await prepare_paper_version(version_service)
            correlation_id = uuid4()
            duplicate_audit_id = uuid4()
            existing_audit = AuditRecord(
                audit_id=duplicate_audit_id,
                correlation_id=correlation_id,
                entity_type=AuditEntityType.STRATEGY_VERSION,
                entity_id=str(paper.strategy_version_id),
                action=AuditAction.STATE_CHANGE,
                source="rollback-test",
                message="Existing record used to trigger a duplicate key.",
            )
            await audits.append(existing_audit)
            timestamp = utc_now()
            approval_record = StrategyApprovalRecord(
                strategy_version_id=paper.strategy_version_id,
                action=StrategyApprovalAction.APPROVE,
                actor="human:reviewer",
                timestamp=timestamp,
                reason="This transaction must roll back.",
                correlation_id=correlation_id,
            )
            conflicting_audit = existing_audit.model_copy(
                update={
                    "timestamp": timestamp,
                    "message": "Duplicate primary key forces rollback.",
                }
            )

            with pytest.raises(RepositoryError):
                await unit_of_work.transition(
                    paper.strategy_version_id,
                    StrategyStatus.PAPER,
                    StrategyStatus.APPROVED,
                    conflicting_audit,
                    approval_record,
                    approved_at=timestamp,
                    approved_by="human:reviewer",
                )

            restored = await versions.get_by_id(paper.strategy_version_id)
            assert restored is not None
            assert restored.status is StrategyStatus.PAPER
            assert restored.approved_at is None
            assert restored.approved_by is None
            assert await approvals.list_by_strategy_version(
                paper.strategy_version_id
            ) == []
            assert await audits.list_by_correlation_id(correlation_id) == [
                existing_audit
            ]
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())
