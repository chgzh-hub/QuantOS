"""M6-02 PostgreSQL restart, atomic audit failure and migration evidence."""

import asyncio
import os
from unittest.mock import patch
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete, event

from quantos.config import Settings
from quantos.db import create_database_resources
from quantos.execution.paper_feed_models import (
    AllowlistStatus,
    PaperFeedError,
    PaperInstrumentAllowlist,
)
from quantos.persistence.models.paper_feed import (
    PaperInstrumentAllowlistORM,
    PaperMarketFeedAuditORM,
    PaperMarketFeedSessionORM,
)
from quantos.persistence.repositories.paper_feed import SQLAlchemyPaperFeedRepository
from tests.integration.persistence.conftest import _create_database, _drop_database
from tests.integration.persistence.test_paper_activation_governance_migration import (
    _state,
)
from tests.unit.governance.paper_feed_fixtures import INSTRUMENT, NOW, FeedFixture


@pytest.mark.parametrize("failure", (False, True), ids=("restart", "audit_failure"))
def test_feed_persistence(test_database_settings: Settings, failure: bool) -> None:
    async def run() -> None:
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemyPaperFeedRepository(resources.session_factory)
        f = FeedFixture(repository)

        def fail_audit(*args: object) -> None:
            raise RuntimeError("TEST_ONLY_AUDIT_INSERT_FAILURE")

        try:
            await f.start()
            await repository.save_allowlist(f.scope)
            before = await repository.load_session(f.session.feed_session_id)
            if failure:
                event.listen(PaperMarketFeedAuditORM, "before_insert", fail_audit)
                try:
                    with pytest.raises(PaperFeedError, match="AUDIT_FAILURE"):
                        await f.service.ingest(f.quote(), NOW)
                finally:
                    event.remove(PaperMarketFeedAuditORM, "before_insert", fail_audit)
                assert await repository.load_session(before.feed_session_id) == before
                assert len(await repository.audits(before.feed_session_id)) == 3
                assert not await f.service.health()
            else:
                await f.service.ingest(f.quote(), NOW)
                old = await repository.load_session(f.session.feed_session_id)
                records = await repository.audits(old.feed_session_id)
                assert len(records) == old.revision == 4
                restarted = f.new_service(old)
                plan = await restarted.recover()
                assert plan.last_valid_fact == f.quote() and plan.execution_blocked
                assert not await restarted.health()
                with pytest.raises(PaperFeedError):
                    await restarted.context_for_matching(INSTRUMENT, "QUOTE_V1", NOW)
                await restarted.connect(NOW, reconnect=True)
                assert not await restarted.readiness(NOW)
                await restarted.ingest(
                    f.quote(message_id="TEST_ONLY_2", sequence=2), NOW
                )
                assert await restarted.readiness(NOW)
                assert await repository.get_allowlist(f.scope.content_hash) == f.scope
        finally:
            async with resources.session_factory() as db:
                await db.execute(
                    delete(PaperMarketFeedAuditORM).where(
                        PaperMarketFeedAuditORM.feed_session_id
                        == f.session.feed_session_id
                    )
                )
                await db.execute(
                    delete(PaperMarketFeedSessionORM).where(
                        PaperMarketFeedSessionORM.feed_session_id
                        == f.session.feed_session_id
                    )
                )
                await db.execute(
                    delete(PaperInstrumentAllowlistORM).where(
                        PaperInstrumentAllowlistORM.allowlist_hash
                        == f.scope.content_hash
                    )
                )
                await db.commit()
            await resources.engine.dispose()

    asyncio.run(run())


def test_feed_migration_roundtrip(test_database_settings: Settings) -> None:
    name = f"quantos_m602_migration_{uuid4().hex}"
    isolated = test_database_settings.model_copy(update={"db_name": name})
    asyncio.run(_create_database(test_database_settings, name))
    environment = {
        "QUANTOS_DB_HOST": isolated.db_host,
        "QUANTOS_DB_PORT": str(isolated.db_port),
        "QUANTOS_DB_NAME": name,
        "QUANTOS_DB_USER": isolated.db_user,
        "QUANTOS_DB_PASSWORD": isolated.db_password.get_secret_value(),
    }
    tables_expected = {
        "paper_instrument_allowlists",
        "paper_market_feed_sessions",
        "paper_market_feed_audits",
    }
    try:
        with patch.dict(os.environ, environment):
            config = Config("alembic.ini")
            command.upgrade(config, "0019_paper_activation_governance")
            revision, tables = asyncio.run(_state(isolated))
            assert revision == "0019_paper_activation_governance"
            assert tables_expected.isdisjoint(tables)
            command.upgrade(config, "0020_paper_market_feed_scope")
            revision, tables = asyncio.run(_state(isolated))
            assert (
                revision == "0020_paper_market_feed_scope" and tables_expected <= tables
            )
            command.downgrade(config, "0019_paper_activation_governance")
            revision, tables = asyncio.run(_state(isolated))
            assert (
                revision == "0019_paper_activation_governance"
                and tables_expected.isdisjoint(tables)
            )
            command.upgrade(config, "0020_paper_market_feed_scope")
            command.check(config)
            revision, tables = asyncio.run(_state(isolated))
            assert (
                revision == "0020_paper_market_feed_scope" and tables_expected <= tables
            )
    finally:
        asyncio.run(_drop_database(test_database_settings, name))


def test_feed_scope_revision_invalidates_existing_session(
    test_database_settings: Settings,
) -> None:
    async def run() -> None:
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemyPaperFeedRepository(resources.session_factory)
        f = FeedFixture(repository)
        try:
            await f.start()
            await f.service.ingest(f.quote(), NOW)
            assert await f.service.readiness(NOW)
            revoked = PaperInstrumentAllowlist.model_validate(
                {
                    **f.scope.model_dump(exclude={"content_hash"}),
                    "version": "2",
                    "status": AllowlistStatus.REVOKED,
                }
            )
            await repository.save_allowlist(revoked)
            with pytest.raises(PaperFeedError):
                await f.service.context_for_matching(INSTRUMENT, "QUOTE_V1", NOW)
            assert not await f.service.readiness(NOW)
            assert len(await repository.audits(f.session.feed_session_id)) == 5
            with pytest.raises(PaperFeedError):
                await repository.save_allowlist(
                    PaperInstrumentAllowlist.model_validate(
                        {
                            **f.scope.model_dump(exclude={"content_hash"}),
                            "operator_reference": "CONFLICTING_TEST_ONLY_OPERATOR",
                        }
                    )
                )
        finally:
            async with resources.session_factory() as db:
                await db.execute(
                    delete(PaperMarketFeedAuditORM).where(
                        PaperMarketFeedAuditORM.feed_session_id
                        == f.session.feed_session_id
                    )
                )
                await db.execute(
                    delete(PaperMarketFeedSessionORM).where(
                        PaperMarketFeedSessionORM.feed_session_id
                        == f.session.feed_session_id
                    )
                )
                await db.execute(
                    delete(PaperInstrumentAllowlistORM).where(
                        PaperInstrumentAllowlistORM.allowlist_id == f.scope.allowlist_id
                    )
                )
                await db.commit()
            await resources.engine.dispose()

    asyncio.run(run())
