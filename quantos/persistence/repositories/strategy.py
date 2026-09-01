"""PostgreSQL repositories for strategy governance facts."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from quantos.core.models import (
    Strategy,
    StrategyApprovalRecord,
    StrategySpecification,
    StrategyVersion,
)
from quantos.db.session import session_scope
from quantos.persistence.exceptions import (
    DuplicateEntityError,
    DuplicateStrategyCodeError,
    DuplicateStrategySpecificationError,
    DuplicateStrategyVersionError,
    PersistenceError,
    RepositoryError,
)
from quantos.persistence.mappers import (
    strategy_approval_record_to_domain,
    strategy_approval_record_to_orm,
    strategy_specification_to_domain,
    strategy_specification_to_orm,
    strategy_to_domain,
    strategy_to_orm,
    strategy_version_to_domain,
    strategy_version_to_orm,
)
from quantos.persistence.models import (
    StrategyApprovalRecordORM,
    StrategyORM,
    StrategySpecificationORM,
    StrategyVersionORM,
)
from quantos.persistence.repositories.interfaces import (
    StrategyApprovalRepository,
    StrategyRepository,
    StrategySpecificationRepository,
    StrategyVersionRepository,
)


class _StrategySQLAlchemyRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    @asynccontextmanager
    async def _session(
        self,
        duplicate_error: type[PersistenceError] = DuplicateEntityError,
    ) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self._session_factory) as session:
                yield session
        except IntegrityError as error:
            if getattr(error.orig, "sqlstate", None) == "23505":
                raise duplicate_error("The governed identity already exists.") from None
            raise RepositoryError(
                "The database rejected the governed entity."
            ) from None
        except SQLAlchemyError:
            raise RepositoryError("The strategy database operation failed.") from None


class SQLAlchemyStrategyRepository(
    _StrategySQLAlchemyRepository, StrategyRepository
):
    async def add(self, entity: Strategy) -> Strategy:
        async with self._session(DuplicateStrategyCodeError) as session:
            session.add(strategy_to_orm(entity))
            await session.flush()
        return entity

    async def get_by_id(self, strategy_id: UUID) -> Strategy | None:
        async with self._session() as session:
            row = await session.get(StrategyORM, strategy_id)
            return None if row is None else strategy_to_domain(row)

    async def get_by_code(self, strategy_code: str) -> Strategy | None:
        statement = select(StrategyORM).where(
            StrategyORM.strategy_code == strategy_code
        )
        async with self._session() as session:
            row = (await session.execute(statement)).scalar_one_or_none()
            return None if row is None else strategy_to_domain(row)

    async def list(self) -> list[Strategy]:
        statement = select(StrategyORM).order_by(
            StrategyORM.created_at, StrategyORM.strategy_id
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [strategy_to_domain(row) for row in rows]


class SQLAlchemyStrategyVersionRepository(
    _StrategySQLAlchemyRepository, StrategyVersionRepository
):
    async def add(self, entity: StrategyVersion) -> StrategyVersion:
        async with self._session(DuplicateStrategyVersionError) as session:
            session.add(strategy_version_to_orm(entity))
            await session.flush()
        return entity

    async def get_by_id(
        self, strategy_version_id: UUID
    ) -> StrategyVersion | None:
        async with self._session() as session:
            row = await session.get(StrategyVersionORM, strategy_version_id)
            return None if row is None else strategy_version_to_domain(row)

    async def get_by_strategy_and_version(
        self, strategy_id: UUID, version: str
    ) -> StrategyVersion | None:
        statement = select(StrategyVersionORM).where(
            StrategyVersionORM.strategy_id == strategy_id,
            StrategyVersionORM.version == version,
        )
        async with self._session() as session:
            row = (await session.execute(statement)).scalar_one_or_none()
            return None if row is None else strategy_version_to_domain(row)

    async def list_by_strategy(self, strategy_id: UUID) -> list[StrategyVersion]:
        statement = (
            select(StrategyVersionORM)
            .where(StrategyVersionORM.strategy_id == strategy_id)
            .order_by(StrategyVersionORM.created_at, StrategyVersionORM.version)
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [strategy_version_to_domain(row) for row in rows]


class SQLAlchemyStrategySpecificationRepository(
    _StrategySQLAlchemyRepository, StrategySpecificationRepository
):
    async def add(
        self,
        strategy_version_id: UUID,
        entity: StrategySpecification,
        specification_hash: str,
    ) -> StrategySpecification:
        async with self._session(DuplicateStrategySpecificationError) as session:
            session.add(
                strategy_specification_to_orm(
                    entity, strategy_version_id, specification_hash
                )
            )
            await session.flush()
        return entity

    async def get_by_strategy_version(
        self, strategy_version_id: UUID
    ) -> StrategySpecification | None:
        statement = select(StrategySpecificationORM).where(
            StrategySpecificationORM.strategy_version_id == strategy_version_id
        )
        async with self._session() as session:
            row = (await session.execute(statement)).scalar_one_or_none()
            return None if row is None else strategy_specification_to_domain(row)


class SQLAlchemyStrategyApprovalRepository(
    _StrategySQLAlchemyRepository, StrategyApprovalRepository
):
    async def append(
        self, entity: StrategyApprovalRecord
    ) -> StrategyApprovalRecord:
        async with self._session() as session:
            session.add(strategy_approval_record_to_orm(entity))
            await session.flush()
        return entity

    async def list_by_strategy_version(
        self, strategy_version_id: UUID
    ) -> list[StrategyApprovalRecord]:
        statement = (
            select(StrategyApprovalRecordORM)
            .where(
                StrategyApprovalRecordORM.strategy_version_id
                == strategy_version_id
            )
            .order_by(
                StrategyApprovalRecordORM.timestamp,
                StrategyApprovalRecordORM.approval_id,
            )
        )
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            return [strategy_approval_record_to_domain(row) for row in rows]

    async def latest(
        self, strategy_version_id: UUID
    ) -> StrategyApprovalRecord | None:
        statement = (
            select(StrategyApprovalRecordORM)
            .where(
                StrategyApprovalRecordORM.strategy_version_id
                == strategy_version_id
            )
            .order_by(
                StrategyApprovalRecordORM.timestamp.desc(),
                StrategyApprovalRecordORM.approval_id.desc(),
            )
            .limit(1)
        )
        async with self._session() as session:
            row = (await session.execute(statement)).scalar_one_or_none()
            return None if row is None else strategy_approval_record_to_domain(row)
