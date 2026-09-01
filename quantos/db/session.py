"""Asynchronous SQLAlchemy engine and session construction."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from quantos.config import Settings


@dataclass(frozen=True, slots=True)
class DatabaseResources:
    """Database resources owned by one application lifecycle."""

    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]


def create_database_resources(settings: Settings) -> DatabaseResources:
    """Construct database resources without opening a network connection."""
    from quantos.persistence.models import register_models

    register_models()
    engine = create_async_engine(
        settings.database_url,
        pool_pre_ping=True,
    )
    session_factory = async_sessionmaker(
        bind=engine,
        expire_on_commit=False,
    )
    return DatabaseResources(engine=engine, session_factory=session_factory)


@asynccontextmanager
async def session_scope(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """Provide a transactional async session with rollback on failure."""
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
