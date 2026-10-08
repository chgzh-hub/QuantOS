"""Isolated upgrade/downgrade/upgrade smoke for M5-03 paper venue tables."""

from __future__ import annotations

import asyncio
import os
from unittest.mock import patch
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import text

from quantos.config import Settings
from quantos.db import create_database_resources
from tests.integration.persistence.conftest import _create_database, _drop_database

TABLES = {
    "paper_venue_sessions",
    "paper_venue_orders",
    "paper_venue_fills",
    "paper_venue_events",
}


async def _state(settings: Settings) -> tuple[str, set[str]]:
    resources = create_database_resources(settings)
    try:
        async with resources.engine.connect() as connection:
            revision = await connection.scalar(
                text("SELECT version_num FROM alembic_version")
            )
            rows = await connection.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = 'public'"
                )
            )
            return str(revision), {str(row[0]) for row in rows}
    finally:
        await resources.engine.dispose()


def test_paper_venue_migration_upgrade_downgrade_upgrade(
    test_database_settings: Settings,
) -> None:
    database_name = f"quantos_m503_migration_{uuid4().hex}"
    isolated = test_database_settings.model_copy(update={"db_name": database_name})
    asyncio.run(_create_database(test_database_settings, database_name))
    environment = {
        "QUANTOS_DB_HOST": isolated.db_host,
        "QUANTOS_DB_PORT": str(isolated.db_port),
        "QUANTOS_DB_NAME": database_name,
        "QUANTOS_DB_USER": isolated.db_user,
        "QUANTOS_DB_PASSWORD": isolated.db_password.get_secret_value(),
    }
    try:
        with patch.dict(os.environ, environment):
            config = Config("alembic.ini")
            command.upgrade(config, "0016_paper_venue_state")
            revision, tables = asyncio.run(_state(isolated))
            assert revision == "0016_paper_venue_state"
            assert TABLES <= tables

            command.downgrade(config, "0015_execution_recovery")
            revision, tables = asyncio.run(_state(isolated))
            assert revision == "0015_execution_recovery"
            assert TABLES.isdisjoint(tables)

            command.upgrade(config, "0016_paper_venue_state")
            revision, tables = asyncio.run(_state(isolated))
            assert revision == "0016_paper_venue_state"
            assert TABLES <= tables

            command.upgrade(config, "head")
            command.check(config)
            revision, tables = asyncio.run(_state(isolated))
            assert revision == "0022_dual_market_operational_config"
            assert TABLES <= tables
    finally:
        asyncio.run(_drop_database(test_database_settings, database_name))
