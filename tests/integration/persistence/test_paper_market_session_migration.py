"""Isolated migration cycle for M5-04 Paper market-session persistence."""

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

TABLES = {"paper_market_sessions", "paper_market_session_events"}


async def _state(settings: Settings) -> tuple[str, set[str], set[str]]:
    resources = create_database_resources(settings)
    try:
        async with resources.engine.connect() as connection:
            revision = await connection.scalar(
                text("SELECT version_num FROM alembic_version")
            )
            table_rows = await connection.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = 'public'"
                )
            )
            column_rows = await connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'public' "
                    "AND table_name = 'paper_venue_orders'"
                )
            )
            return (
                str(revision),
                {str(row[0]) for row in table_rows},
                {str(row[0]) for row in column_rows},
            )
    finally:
        await resources.engine.dispose()


def test_paper_market_session_migration_upgrade_downgrade_upgrade(
    test_database_settings: Settings,
) -> None:
    database_name = f"quantos_m504_migration_{uuid4().hex}"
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
            command.upgrade(config, "head")
            revision, tables, columns = asyncio.run(_state(isolated))
            assert revision == "0022_dual_market_operational_config"
            assert TABLES <= tables
            assert "expired_at" in columns

            command.downgrade(config, "0016_paper_venue_state")
            revision, tables, columns = asyncio.run(_state(isolated))
            assert revision == "0016_paper_venue_state"
            assert TABLES.isdisjoint(tables)
            assert "expired_at" not in columns

            command.upgrade(config, "head")
            command.check(config)
            revision, tables, columns = asyncio.run(_state(isolated))
            assert revision == "0022_dual_market_operational_config"
            assert TABLES <= tables
            assert "expired_at" in columns
    finally:
        asyncio.run(_drop_database(test_database_settings, database_name))
