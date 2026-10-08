"""M6-03 provider mapping, gateway audit, and migration evidence."""

from __future__ import annotations

import asyncio
import os
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete, update

from quantos.config import Settings
from quantos.db import create_database_resources
from quantos.persistence.models.dual_market_feed import (
    PaperGatewayAuditORM,
    PaperGatewayIdentityORM,
    ProviderInstrumentMappingORM,
)
from quantos.persistence.repositories.dual_market_feed import (
    DualMarketPersistenceError,
    SQLAlchemyDualMarketFeedRepository,
)
from quantos.providers.operational_models import (
    GatewayAuditEvent,
    MappingError,
    PaperGatewayAuditRecord,
)
from tests.integration.persistence.conftest import _create_database, _drop_database
from tests.integration.persistence.test_paper_activation_governance_migration import (
    _state,
)
from tests.unit.governance.dual_market_fixtures import (
    CN_NOW,
    gateway_identity,
    mappings,
)


async def _clean(settings: Settings) -> None:
    resources = create_database_resources(settings)
    try:
        async with resources.session_factory() as db:
            await db.execute(delete(PaperGatewayAuditORM))
            await db.execute(delete(PaperGatewayIdentityORM))
            await db.execute(delete(ProviderInstrumentMappingORM))
            await db.commit()
    finally:
        await resources.engine.dispose()


def test_dual_market_repository_roundtrip(test_database_settings: Settings) -> None:
    async def run() -> None:
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemyDualMarketFeedRepository(resources.session_factory)
        cn, us = mappings()
        identity = gateway_identity()
        audit = PaperGatewayAuditRecord(
            audit_id=UUID("40000000-0000-0000-0000-000000000001"),
            gateway_hash=identity.content_hash,
            event=GatewayAuditEvent.IDENTITY_ACCEPTED,
            timestamp=CN_NOW,
        )
        try:
            await repository.save_mapping(cn)
            await repository.save_mapping(us)
            await repository.save_gateway_identity(identity)
            await repository.append_gateway_audit(audit)
            await repository.append_gateway_audit(audit)
            assert await repository.load_mapping(cn.content_hash) == cn
            assert await repository.catalog((cn.content_hash, us.content_hash))
            assert await repository.gateway_audits(identity.content_hash) == (audit,)
        finally:
            await resources.engine.dispose()
            await _clean(test_database_settings)

    asyncio.run(run())


def test_mapping_conflict_and_tamper_fail_closed(
    test_database_settings: Settings,
) -> None:
    async def run() -> None:
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemyDualMarketFeedRepository(resources.session_factory)
        mapping = mappings()[0]
        try:
            await repository.save_mapping(mapping)
            conflict = type(mapping).model_validate(
                {
                    **mapping.model_dump(exclude={"content_hash"}),
                    "operator_reference": "TEST_ONLY_CONFLICT",
                }
            )
            with pytest.raises(MappingError, match="CONFLICT_CRITICAL"):
                await repository.save_mapping(conflict)
            async with resources.session_factory() as db:
                await db.execute(
                    update(ProviderInstrumentMappingORM)
                    .where(
                        ProviderInstrumentMappingORM.mapping_hash
                        == mapping.content_hash
                    )
                    .values(provider_symbol="TAMPERED")
                )
                await db.commit()
            with pytest.raises(DualMarketPersistenceError, match="TAMPERED"):
                await repository.load_mapping(mapping.content_hash)
        finally:
            await resources.engine.dispose()
            await _clean(test_database_settings)

    asyncio.run(run())


def test_dual_market_feed_migration_roundtrip(
    test_database_settings: Settings,
) -> None:
    name = f"quantos_m603_migration_{uuid4().hex}"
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
        "provider_instrument_mappings",
        "paper_gateway_identities",
        "paper_gateway_audits",
    }
    try:
        with patch.dict(os.environ, environment):
            config = Config("alembic.ini")
            command.upgrade(config, "0020_paper_market_feed_scope")
            revision, tables = asyncio.run(_state(isolated))
            assert revision == "0020_paper_market_feed_scope"
            assert expected.isdisjoint(tables)

            command.upgrade(config, "0021_dual_market_feed_authority")
            revision, tables = asyncio.run(_state(isolated))
            assert revision == "0021_dual_market_feed_authority"
            assert expected <= tables

            command.downgrade(config, "0020_paper_market_feed_scope")
            revision, tables = asyncio.run(_state(isolated))
            assert revision == "0020_paper_market_feed_scope"
            assert expected.isdisjoint(tables)

            command.upgrade(config, "head")
            command.check(config)
            revision, tables = asyncio.run(_state(isolated))
            assert revision == "0022_dual_market_operational_config"
            assert expected <= tables
    finally:
        asyncio.run(_drop_database(test_database_settings, name))
