"""M6-05 reuses 0022 provider-validation audit persistence."""

from __future__ import annotations

import asyncio

from sqlalchemy import delete, func, select
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncConnection

from quantos.config import Settings
from quantos.db import create_database_resources
from quantos.persistence.models.dual_market_configuration import (
    DualMarketOperationalConfigurationORM,
    OperationalProviderValidationAuditORM,
)
from quantos.persistence.models.dual_market_feed import ProviderInstrumentMappingORM
from quantos.persistence.models.paper_feed import PaperInstrumentAllowlistORM
from quantos.persistence.repositories.dual_market_configuration import (
    SQLAlchemyDualMarketConfigurationRepository,
)
from quantos.persistence.repositories.dual_market_feed import (
    SQLAlchemyDualMarketFeedRepository,
)
from quantos.persistence.repositories.paper_feed import SQLAlchemyPaperFeedRepository
from tests.unit.governance.dual_market_configuration_fixtures import candidate_bundle
from tests.unit.governance.runtime_provider_validation_fixtures import runtime_bundle


async def _tables(connection: AsyncConnection) -> set[str]:
    def inspect(sync_connection: Connection) -> set[str]:
        from sqlalchemy import inspect as sa_inspect

        return set(sa_inspect(sync_connection).get_table_names())

    return await connection.run_sync(inspect)


async def _cleanup(settings: Settings) -> None:
    m604 = candidate_bundle()
    resources = create_database_resources(settings)
    try:
        async with resources.session_factory() as db:
            await db.execute(
                delete(OperationalProviderValidationAuditORM).where(
                    OperationalProviderValidationAuditORM.configuration_hash
                    == m604.configuration.content_hash
                )
            )
            await db.execute(
                delete(DualMarketOperationalConfigurationORM).where(
                    DualMarketOperationalConfigurationORM.configuration_hash
                    == m604.configuration.content_hash
                )
            )
            await db.execute(
                delete(ProviderInstrumentMappingORM).where(
                    ProviderInstrumentMappingORM.mapping_hash.in_(
                        tuple(item.content_hash for item in m604.mappings)
                    )
                )
            )
            await db.execute(
                delete(PaperInstrumentAllowlistORM).where(
                    PaperInstrumentAllowlistORM.allowlist_hash
                    == m604.allowlist.content_hash
                )
            )
            await db.commit()
    finally:
        await resources.engine.dispose()


def test_runtime_validation_audits_reuse_0022(
    test_database_settings: Settings,
) -> None:
    async def run() -> None:
        m604 = candidate_bundle()
        m605 = runtime_bundle()
        resources = create_database_resources(test_database_settings)
        feed = SQLAlchemyPaperFeedRepository(resources.session_factory)
        mappings = SQLAlchemyDualMarketFeedRepository(resources.session_factory)
        repository = SQLAlchemyDualMarketConfigurationRepository(
            resources.session_factory
        )
        try:
            await feed.save_allowlist(m604.allowlist)
            for mapping in m604.mappings:
                await mappings.save_mapping(mapping)
            await repository.save_configuration(m604.configuration)
            for audit in m605.provider_audits:
                await repository.append_validation_audit(audit)
            restored = await repository.validation_audits(
                m604.configuration.content_hash
            )
            assert restored == tuple(
                sorted(m605.provider_audits, key=lambda item: item.audit_id)
            )
            assert all(audit.provider_call_count == 0 for audit in restored)
            assert all(audit.trading_endpoint_call_count == 0 for audit in restored)
            async with resources.session_factory() as db:
                count = await db.scalar(
                    select(func.count())
                    .select_from(OperationalProviderValidationAuditORM)
                    .where(
                        OperationalProviderValidationAuditORM.configuration_hash
                        == m604.configuration.content_hash
                    )
                )
            assert count == 2
        finally:
            await resources.engine.dispose()
            await _cleanup(test_database_settings)

    asyncio.run(run())


def test_runtime_validation_requires_no_new_migration(
    test_database_settings: Settings,
) -> None:
    async def run() -> None:
        resources = create_database_resources(test_database_settings)
        try:
            async with resources.engine.connect() as connection:
                tables = await _tables(connection)
            assert {
                "dual_market_operational_configurations",
                "operational_provider_validation_audits",
            } <= tables
            assert not any(name.startswith("runtime_provider_") for name in tables)
        finally:
            await resources.engine.dispose()

    asyncio.run(run())
