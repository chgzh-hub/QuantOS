"""Atomic feed session/audit compare-and-swap, immutable allowlist versions."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from quantos.db.session import session_scope
from quantos.execution.paper_feed_models import (
    FeedErrorCode,
    PaperFeedError,
    PaperInstrumentAllowlist,
    PaperMarketFeedAuditRecord,
    PaperMarketFeedSession,
)
from quantos.persistence.models.paper_feed import (
    PaperInstrumentAllowlistORM as ScopeRow,
)
from quantos.persistence.models.paper_feed import (
    PaperMarketFeedAuditORM as AuditRow,
)
from quantos.persistence.models.paper_feed import (
    PaperMarketFeedSessionORM as SessionRow,
)


def _require(condition: bool) -> None:
    if not condition:
        raise PaperFeedError(FeedErrorCode.AUDIT_FAILURE)


class SQLAlchemyPaperFeedRepository:
    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self.factory = factory

    @asynccontextmanager
    async def _transaction(self) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self.factory) as session:
                yield session
        except Exception:
            raise PaperFeedError(FeedErrorCode.AUDIT_FAILURE) from None

    async def save_allowlist(self, scope: PaperInstrumentAllowlist) -> None:
        scope = PaperInstrumentAllowlist.model_validate_json(scope.model_dump_json())
        async with self._transaction() as db:
            old = await db.get(ScopeRow, scope.content_hash)
            if old is not None:
                _require(self._scope(old) == scope)
                return
            db.add(
                ScopeRow(
                    allowlist_hash=scope.content_hash,
                    allowlist_id=scope.allowlist_id,
                    version=scope.version,
                    payload=scope.model_dump(mode="json"),
                )
            )

    @staticmethod
    def _scope(row: ScopeRow) -> PaperInstrumentAllowlist:
        value = PaperInstrumentAllowlist.model_validate(row.payload)
        _require(
            (value.content_hash, value.allowlist_id, value.version)
            == (row.allowlist_hash, row.allowlist_id, row.version)
        )
        return value

    async def get_allowlist(self, allowlist_hash: str) -> PaperInstrumentAllowlist:
        async with self._transaction() as db:
            row = await db.get(ScopeRow, allowlist_hash)
            if row is None:
                raise PaperFeedError(FeedErrorCode.NOT_CONFIGURED)
            superseding = await db.scalar(
                select(ScopeRow.allowlist_hash)
                .where(
                    ScopeRow.allowlist_id == row.allowlist_id,
                    ScopeRow.allowlist_hash != row.allowlist_hash,
                    ScopeRow.created_at >= row.created_at,
                )
                .limit(1)
            )
            if superseding is not None:
                raise PaperFeedError(FeedErrorCode.SCOPE_MISMATCH)
            return self._scope(row)

    @staticmethod
    def _session(row: SessionRow) -> PaperMarketFeedSession:
        value = PaperMarketFeedSession.model_validate(row.payload)
        _require(
            (
                value.feed_session_id,
                value.binding.allowlist_hash,
                value.revision,
                value.content_hash,
            )
            == (row.feed_session_id, row.allowlist_hash, row.revision, row.session_hash)
        )
        return value

    async def create_session(self, session: PaperMarketFeedSession) -> None:
        session = PaperMarketFeedSession.model_validate_json(session.model_dump_json())
        _require(session.revision == 0 and session.connection_state == "DISCONNECTED")
        async with self._transaction() as db:
            old = await db.get(SessionRow, session.feed_session_id)
            if old is not None:
                _require(self._session(old) == session)
                return
            db.add(
                SessionRow(
                    feed_session_id=session.feed_session_id,
                    allowlist_hash=session.binding.allowlist_hash,
                    revision=0,
                    session_hash=session.content_hash,
                    payload=session.model_dump(mode="json"),
                )
            )

    async def load_session(self, session_id: UUID) -> PaperMarketFeedSession:
        async with self._transaction() as db:
            row = await db.get(SessionRow, session_id)
            if row is None:
                raise PaperFeedError(FeedErrorCode.NOT_CONFIGURED)
            return self._session(row)

    async def audits(self, session_id: UUID) -> tuple[PaperMarketFeedAuditRecord, ...]:
        async with self._transaction() as db:
            session_row = await db.get(SessionRow, session_id)
            _require(session_row is not None)
            assert session_row is not None
            current = self._session(session_row)
            rows = (
                await db.scalars(
                    select(AuditRow)
                    .where(AuditRow.feed_session_id == session_id)
                    .order_by(AuditRow.revision)
                )
            ).all()
            records: list[PaperMarketFeedAuditRecord] = []
            previous_hash: str | None = None
            for index, row in enumerate(rows, start=1):
                record = PaperMarketFeedAuditRecord.model_validate(row.payload)
                _require(
                    (
                        record.audit_id,
                        record.feed_session_id,
                        record.revision,
                        record.content_hash,
                    )
                    == (row.audit_id, session_id, index, row.record_hash)
                )
                _require(
                    row.revision == index
                    and record.binding == current.binding
                    and record.provider_hash == current.provider.content_hash
                )
                if previous_hash is not None:
                    _require(record.previous_session_hash == previous_hash)
                previous_hash = record.session_hash
                records.append(record)
            _require(len(records) == current.revision)
            if records:
                _require(records[-1].session_hash == current.content_hash)
            return tuple(records)

    async def append(
        self,
        before: PaperMarketFeedSession,
        after: PaperMarketFeedSession,
        audit: PaperMarketFeedAuditRecord,
    ) -> None:
        before = PaperMarketFeedSession.model_validate_json(before.model_dump_json())
        after = PaperMarketFeedSession.model_validate_json(after.model_dump_json())
        audit = PaperMarketFeedAuditRecord.model_validate_json(audit.model_dump_json())
        _require(
            after.feed_session_id == before.feed_session_id == audit.feed_session_id
            and after.revision == before.revision + 1 == audit.revision
            and after.binding == before.binding == audit.binding
            and after.provider == before.provider
            and after.opened_at == before.opened_at
            and audit.provider_hash == before.provider.content_hash
            and audit.previous_session_hash == before.content_hash
            and audit.session_hash == after.content_hash
            and audit.before_health == before.connection_state
            and audit.after_health == after.connection_state
            and audit.before_readiness == before.status
            and audit.after_readiness == after.status
        )
        async with self._transaction() as db:
            row = await db.scalar(
                select(SessionRow)
                .where(SessionRow.feed_session_id == before.feed_session_id)
                .with_for_update()
            )
            _require(row is not None)
            assert row is not None
            existing = await db.get(AuditRow, audit.audit_id)
            if existing is not None:
                _require(
                    PaperMarketFeedAuditRecord.model_validate(existing.payload) == audit
                )
                return
            _require(self._session(row) == before)
            db.add(
                AuditRow(
                    audit_id=audit.audit_id,
                    feed_session_id=audit.feed_session_id,
                    revision=audit.revision,
                    record_hash=audit.content_hash,
                    payload=audit.model_dump(mode="json"),
                )
            )
            row.revision = after.revision
            row.session_hash = after.content_hash
            row.payload = after.model_dump(mode="json")
            await db.flush()
