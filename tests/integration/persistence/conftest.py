"""Isolated temporary PostgreSQL database for repository integration tests."""

import asyncio
import os
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from quantos.config import Settings, load_settings
from quantos.db import Base, create_database_resources


async def _create_database(settings: Settings, database_name: str) -> None:
    admin_engine = create_async_engine(
        settings.database_url.set(database="postgres"),
        isolation_level="AUTOCOMMIT",
    )
    try:
        async with admin_engine.connect() as connection:
            await connection.execute(text(f'CREATE DATABASE "{database_name}"'))
    finally:
        await admin_engine.dispose()


async def _create_tables(settings: Settings) -> None:
    resources = create_database_resources(settings)
    try:
        async with resources.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
    finally:
        await resources.engine.dispose()


async def _drop_database(settings: Settings, database_name: str) -> None:
    admin_engine = create_async_engine(
        settings.database_url.set(database="postgres"),
        isolation_level="AUTOCOMMIT",
    )
    try:
        async with admin_engine.connect() as connection:
            await connection.execute(
                text(f'DROP DATABASE IF EXISTS "{database_name}" WITH (FORCE)')
            )
    finally:
        await admin_engine.dispose()


@pytest.fixture(scope="session")
def test_database_settings() -> Iterator[Settings]:
    """Create and later remove one random database used only by this test run."""
    runtime_db_password = os.environ.get("QUANTOS_DB_PASSWORD")
    example_environment: dict[str, str] = {}
    for line in Path(".env.example").read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key, value = stripped.split("=", maxsplit=1)
            example_environment[key] = value
    with patch.dict(os.environ, example_environment):
        local_settings = load_settings()
    if runtime_db_password:
        local_settings = local_settings.model_copy(
            update={"db_password": SecretStr(runtime_db_password)}
        )
    database_name = f"quantos_test_{uuid4().hex}"
    test_settings = local_settings.model_copy(update={"db_name": database_name})

    asyncio.run(_create_database(local_settings, database_name))
    asyncio.run(_create_tables(test_settings))
    try:
        yield test_settings
    finally:
        asyncio.run(_drop_database(local_settings, database_name))
