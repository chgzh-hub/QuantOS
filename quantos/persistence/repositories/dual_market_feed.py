"""Immutable provider mapping and append-only gateway audit repository."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from quantos.db.session import session_scope
from quantos.persistence.models.dual_market_feed import (
    PaperGatewayAuditORM,
    PaperGatewayIdentityORM,
    ProviderInstrumentMappingORM,
)
from quantos.providers.operational_models import (
    MappingError,
    MappingErrorCode,
    PaperGatewayAuditRecord,
    ProviderInstrumentMapping,
    ProviderInstrumentMappingCatalog,
)
from quantos.providers.qmt.gateway import QmtGatewayIdentity


class DualMarketPersistenceError(RuntimeError):
    pass


class SQLAlchemyDualMarketFeedRepository:
    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = factory

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self._factory) as session:
                yield session
        except (MappingError, DualMarketPersistenceError):
            raise
        except Exception:
            raise DualMarketPersistenceError(
                "DUAL_MARKET_PERSISTENCE_FAILED_CLOSED"
            ) from None

    async def save_mapping(self, mapping: ProviderInstrumentMapping) -> None:
        mapping = ProviderInstrumentMapping.model_validate_json(
            mapping.model_dump_json()
        )
        async with self._session() as db:
            existing = await db.get(ProviderInstrumentMappingORM, mapping.content_hash)
            if existing is not None:
                if self._mapping(existing) != mapping:
                    raise MappingError(MappingErrorCode.CONFLICT)
                return
            conflict = await db.scalar(
                select(ProviderInstrumentMappingORM).where(
                    ProviderInstrumentMappingORM.version == mapping.version,
                    (
                        (ProviderInstrumentMappingORM.mapping_id == mapping.mapping_id)
                        | (
                            (
                                ProviderInstrumentMappingORM.provider
                                == mapping.provider.value
                            )
                            & (
                                ProviderInstrumentMappingORM.provider_symbol
                                == mapping.provider_symbol
                            )
                        )
                        | (
                            (
                                ProviderInstrumentMappingORM.instrument_id
                                == mapping.instrument.instrument_id
                            )
                            & (
                                ProviderInstrumentMappingORM.provider
                                == mapping.provider.value
                            )
                        )
                    ),
                )
            )
            if conflict is not None:
                raise MappingError(MappingErrorCode.CONFLICT)
            db.add(
                ProviderInstrumentMappingORM(
                    mapping_hash=mapping.content_hash,
                    mapping_id=mapping.mapping_id,
                    version=mapping.version,
                    provider=mapping.provider.value,
                    provider_symbol=mapping.provider_symbol,
                    instrument_id=mapping.instrument.instrument_id,
                    status=mapping.status.value,
                    payload=mapping.model_dump(mode="json"),
                )
            )

    async def load_mapping(self, mapping_hash: str) -> ProviderInstrumentMapping:
        async with self._session() as db:
            row = await db.get(ProviderInstrumentMappingORM, mapping_hash)
            if row is None:
                raise MappingError(MappingErrorCode.NOT_FOUND)
            return self._mapping(row)

    async def catalog(
        self, mapping_hashes: tuple[str, ...]
    ) -> ProviderInstrumentMappingCatalog:
        mappings = tuple([await self.load_mapping(value) for value in mapping_hashes])
        return ProviderInstrumentMappingCatalog(mappings)

    async def save_gateway_identity(self, identity: QmtGatewayIdentity) -> None:
        identity = QmtGatewayIdentity.model_validate_json(identity.model_dump_json())
        async with self._session() as db:
            row = await db.get(PaperGatewayIdentityORM, identity.content_hash)
            if row is not None:
                if self._identity(row) != identity:
                    raise DualMarketPersistenceError("GATEWAY_IDENTITY_CONFLICT")
                return
            db.add(
                PaperGatewayIdentityORM(
                    gateway_hash=identity.content_hash,
                    gateway_id=identity.gateway_id,
                    boot_id=identity.boot_id,
                    payload=identity.model_dump(mode="json"),
                )
            )

    async def append_gateway_audit(self, record: PaperGatewayAuditRecord) -> None:
        record = PaperGatewayAuditRecord.model_validate_json(record.model_dump_json())
        async with self._session() as db:
            identity = await db.get(PaperGatewayIdentityORM, record.gateway_hash)
            if identity is None:
                raise DualMarketPersistenceError("GATEWAY_IDENTITY_NOT_PERSISTED")
            existing = await db.get(PaperGatewayAuditORM, record.audit_id)
            if existing is not None:
                if self._audit(existing) != record:
                    raise DualMarketPersistenceError("GATEWAY_AUDIT_CONFLICT")
                return
            db.add(
                PaperGatewayAuditORM(
                    audit_id=record.audit_id,
                    gateway_hash=record.gateway_hash,
                    record_hash=record.content_hash,
                    payload=record.model_dump(mode="json"),
                )
            )

    async def gateway_audits(
        self, gateway_hash: str
    ) -> tuple[PaperGatewayAuditRecord, ...]:
        async with self._session() as db:
            rows = (
                await db.scalars(
                    select(PaperGatewayAuditORM)
                    .where(PaperGatewayAuditORM.gateway_hash == gateway_hash)
                    .order_by(
                        PaperGatewayAuditORM.created_at, PaperGatewayAuditORM.audit_id
                    )
                )
            ).all()
            return tuple(self._audit(row) for row in rows)

    @staticmethod
    def _mapping(row: ProviderInstrumentMappingORM) -> ProviderInstrumentMapping:
        value = ProviderInstrumentMapping.model_validate(row.payload)
        if (
            value.content_hash != row.mapping_hash
            or value.mapping_id != row.mapping_id
            or value.version != row.version
            or value.provider.value != row.provider
            or value.provider_symbol != row.provider_symbol
            or value.instrument.instrument_id != row.instrument_id
            or value.status.value != row.status
        ):
            raise DualMarketPersistenceError("PROVIDER_MAPPING_TAMPERED")
        return value

    @staticmethod
    def _identity(row: PaperGatewayIdentityORM) -> QmtGatewayIdentity:
        value = QmtGatewayIdentity.model_validate(row.payload)
        if (
            value.content_hash != row.gateway_hash
            or value.gateway_id != row.gateway_id
            or value.boot_id != row.boot_id
        ):
            raise DualMarketPersistenceError("GATEWAY_IDENTITY_TAMPERED")
        return value

    @staticmethod
    def _audit(row: PaperGatewayAuditORM) -> PaperGatewayAuditRecord:
        value = PaperGatewayAuditRecord.model_validate(row.payload)
        if (
            value.audit_id != row.audit_id
            or value.gateway_hash != row.gateway_hash
            or value.content_hash != row.record_hash
        ):
            raise DualMarketPersistenceError("GATEWAY_AUDIT_TAMPERED")
        return value
