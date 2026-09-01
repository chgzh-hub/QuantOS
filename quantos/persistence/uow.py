"""Narrow transactional boundary for strategy-governance state changes."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from quantos.core.enums import StrategyStatus
from quantos.core.models import (
    AuditRecord,
    StrategyApprovalRecord,
    StrategySpecification,
    StrategyVersion,
)
from quantos.core.strategy_exceptions import (
    ConcurrentStrategyVersionChangeError,
    ImmutableStrategyVersionError,
    StrategyVersionNotFoundError,
)
from quantos.db.session import session_scope
from quantos.persistence.exceptions import (
    DuplicateStrategySpecificationError,
    PersistenceError,
    RepositoryError,
)
from quantos.persistence.mappers import (
    audit_record_to_orm,
    strategy_approval_record_to_orm,
    strategy_specification_to_orm,
    strategy_version_to_domain,
)
from quantos.persistence.models import StrategyVersionORM


class StrategyGovernanceUnitOfWork(ABC):
    """Expose only approved multi-table governance transactions."""

    @abstractmethod
    async def attach_specification(
        self,
        strategy_version_id: UUID,
        expected_status: StrategyStatus,
        specification: StrategySpecification,
        specification_hash: str,
    ) -> StrategyVersion: ...

    @abstractmethod
    async def set_provenance(
        self,
        strategy_version_id: UUID,
        expected_status: StrategyStatus,
        code_hash: str,
        git_commit: str,
    ) -> StrategyVersion: ...

    @abstractmethod
    async def transition(
        self,
        strategy_version_id: UUID,
        expected_status: StrategyStatus,
        new_status: StrategyStatus,
        audit_record: AuditRecord,
        approval_record: StrategyApprovalRecord | None = None,
        approved_at: datetime | None = None,
        approved_by: str | None = None,
    ) -> StrategyVersion: ...


class SQLAlchemyStrategyGovernanceUnitOfWork(StrategyGovernanceUnitOfWork):
    """Commit governed writes together without exposing AsyncSession."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    @asynccontextmanager
    async def _session(
        self,
        duplicate_error: type[PersistenceError] | None = None,
    ) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self._session_factory) as session:
                yield session
        except IntegrityError as error:
            if (
                getattr(error.orig, "sqlstate", None) == "23505"
                and duplicate_error is not None
            ):
                raise duplicate_error(
                    "The strategy version already has a formal specification."
                ) from None
            raise RepositoryError("The governance transaction was rejected.") from None
        except SQLAlchemyError:
            raise RepositoryError("The governance transaction failed.") from None

    async def _locked_version(
        self,
        session: AsyncSession,
        strategy_version_id: UUID,
        expected_status: StrategyStatus,
    ) -> StrategyVersionORM:
        statement = (
            select(StrategyVersionORM)
            .where(StrategyVersionORM.strategy_version_id == strategy_version_id)
            .with_for_update()
        )
        row = (await session.execute(statement)).scalar_one_or_none()
        if row is None:
            raise StrategyVersionNotFoundError("Strategy version was not found.")
        if row.status != expected_status.value:
            raise ConcurrentStrategyVersionChangeError(
                "Strategy version status changed during governance."
            )
        return row

    async def attach_specification(
        self,
        strategy_version_id: UUID,
        expected_status: StrategyStatus,
        specification: StrategySpecification,
        specification_hash: str,
    ) -> StrategyVersion:
        if expected_status is not StrategyStatus.DRAFT:
            raise ImmutableStrategyVersionError(
                "A formal specification can only be attached in draft status."
            )
        async with self._session(DuplicateStrategySpecificationError) as session:
            row = await self._locked_version(
                session, strategy_version_id, expected_status
            )
            session.add(
                strategy_specification_to_orm(
                    specification, strategy_version_id, specification_hash
                )
            )
            row.spec_hash = specification_hash
            await session.flush()
            return strategy_version_to_domain(row)

    async def set_provenance(
        self,
        strategy_version_id: UUID,
        expected_status: StrategyStatus,
        code_hash: str,
        git_commit: str,
    ) -> StrategyVersion:
        if expected_status is not StrategyStatus.DRAFT:
            raise ImmutableStrategyVersionError(
                "Code provenance can only be changed in draft status."
            )
        async with self._session() as session:
            row = await self._locked_version(
                session, strategy_version_id, expected_status
            )
            row.code_hash = code_hash
            row.git_commit = git_commit
            await session.flush()
            return strategy_version_to_domain(row)

    async def transition(
        self,
        strategy_version_id: UUID,
        expected_status: StrategyStatus,
        new_status: StrategyStatus,
        audit_record: AuditRecord,
        approval_record: StrategyApprovalRecord | None = None,
        approved_at: datetime | None = None,
        approved_by: str | None = None,
    ) -> StrategyVersion:
        async with self._session() as session:
            row = await self._locked_version(
                session, strategy_version_id, expected_status
            )
            row.status = new_status.value
            if approved_at is not None and approved_by is not None:
                row.approved_at = approved_at
                row.approved_by = approved_by
            if approval_record is not None:
                session.add(strategy_approval_record_to_orm(approval_record))
            session.add(audit_record_to_orm(audit_record))
            await session.flush()
            return strategy_version_to_domain(row)
