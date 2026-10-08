"""M6-04 operational configuration persistence and 0022 migration evidence."""

from __future__ import annotations

import asyncio
import os
from unittest.mock import patch
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete, update

from quantos.config import Settings
from quantos.db import create_database_resources
from quantos.persistence.models.dual_market_configuration import (
    DualMarketOperationalConfigurationORM,
    OperationalProviderValidationAuditORM,
)
from quantos.persistence.models.dual_market_feed import ProviderInstrumentMappingORM
from quantos.persistence.models.paper_feed import PaperInstrumentAllowlistORM
from quantos.persistence.repositories.dual_market_configuration import (
    DualMarketConfigurationPersistenceError,
    SQLAlchemyDualMarketConfigurationRepository,
)
from quantos.persistence.repositories.dual_market_feed import (
    SQLAlchemyDualMarketFeedRepository,
)
from quantos.persistence.repositories.paper_feed import SQLAlchemyPaperFeedRepository
from tests.integration.persistence.conftest import _create_database, _drop_database
from tests.integration.persistence.test_paper_activation_governance_migration import (
    _state,
)
from tests.unit.governance.dual_market_configuration_fixtures import candidate_bundle


async def _cleanup(settings: Settings) -> None:
    resources = create_database_resources(settings)
    try:
        async with resources.session_factory() as db:
            await db.execute(delete(OperationalProviderValidationAuditORM))
            await db.execute(delete(DualMarketOperationalConfigurationORM))
            await db.execute(delete(ProviderInstrumentMappingORM))
            await db.execute(delete(PaperInstrumentAllowlistORM))
            await db.commit()
    finally:
        await resources.engine.dispose()


async def _persist_candidate(settings: Settings) -> None:
    resources = create_database_resources(settings)
    bundle = candidate_bundle()
    feed = SQLAlchemyPaperFeedRepository(resources.session_factory)
    mappings = SQLAlchemyDualMarketFeedRepository(resources.session_factory)
    configurations = SQLAlchemyDualMarketConfigurationRepository(
        resources.session_factory
    )
    try:
        await feed.save_allowlist(bundle.allowlist)
        for mapping in bundle.mappings:
            await mappings.save_mapping(mapping)
        await configurations.save_configuration(bundle.configuration)
        for audit in bundle.audits:
            await configurations.append_validation_audit(audit)
    finally:
        await resources.engine.dispose()


def test_configuration_persistence_roundtrip(
    test_database_settings: Settings,
) -> None:
    async def run() -> None:
        bundle = candidate_bundle()
        await _persist_candidate(test_database_settings)
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemyDualMarketConfigurationRepository(
            resources.session_factory
        )
        try:
            assert (
                await repository.load_configuration(bundle.configuration.content_hash)
                == bundle.configuration
            )
            assert await repository.validation_audits(
                bundle.configuration.content_hash
            ) == tuple(sorted(bundle.audits, key=lambda item: item.audit_id))
        finally:
            await resources.engine.dispose()
            await _cleanup(test_database_settings)

    asyncio.run(run())


def test_configuration_tamper_fails_closed(
    test_database_settings: Settings,
) -> None:
    async def run() -> None:
        bundle = candidate_bundle()
        await _persist_candidate(test_database_settings)
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemyDualMarketConfigurationRepository(
            resources.session_factory
        )
        try:
            async with resources.session_factory() as db:
                await db.execute(
                    update(DualMarketOperationalConfigurationORM)
                    .where(
                        DualMarketOperationalConfigurationORM.configuration_hash
                        == bundle.configuration.content_hash
                    )
                    .values(state="TAMPERED")
                )
                await db.commit()
            with pytest.raises(
                DualMarketConfigurationPersistenceError, match="TAMPERED"
            ):
                await repository.load_configuration(bundle.configuration.content_hash)
        finally:
            await resources.engine.dispose()
            await _cleanup(test_database_settings)

    asyncio.run(run())


def test_dual_market_configuration_migration_roundtrip(
    test_database_settings: Settings,
) -> None:
    name = f"quantos_m604_migration_{uuid4().hex}"
    isolated = test_database_settings.model_copy(update={"db_name": name})
    asyncio.run(_create_database(test_database_settings, name))
    environment = {
        "QUANTOS_DB_HOST": isolated.db_host,
        "QUANTOS_DB_PORT": str(isolated.db_port),
        "QUANTOS_DB_NAME": name,
        "QUANTOS_DB_USER": isolated.db_user,
        "QUANTOS_DB_PASSWORD": isolated.db_password.get_secret_value(),
    }
    expected = {
        "dual_market_operational_configurations",
        "operational_provider_validation_audits",
    }
    try:
        with patch.dict(os.environ, environment):
            config = Config("alembic.ini")
            command.upgrade(config, "0021_dual_market_feed_authority")
            revision, tables = asyncio.run(_state(isolated))
            assert revision == "0021_dual_market_feed_authority"
            assert expected.isdisjoint(tables)

            command.upgrade(config, "0022_dual_market_operational_config")
            revision, tables = asyncio.run(_state(isolated))
            assert revision == "0022_dual_market_operational_config"
            assert expected <= tables

            command.downgrade(config, "0021_dual_market_feed_authority")
            revision, tables = asyncio.run(_state(isolated))
            assert revision == "0021_dual_market_feed_authority"
            assert expected.isdisjoint(tables)

            command.upgrade(config, "head")
            command.check(config)
            revision, tables = asyncio.run(_state(isolated))
            assert revision == "0022_dual_market_operational_config"
            assert expected <= tables
    finally:
        asyncio.run(_drop_database(test_database_settings, name))
