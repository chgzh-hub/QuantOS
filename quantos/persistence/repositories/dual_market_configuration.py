"""Immutable M6-04 configuration and append-only validation audit repository."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from quantos.db.session import session_scope
from quantos.governance.dual_market_configuration import (
    DualMarketOperationalConfiguration,
    OperationalProviderValidationAudit,
)
from quantos.persistence.models.dual_market_configuration import (
    DualMarketOperationalConfigurationORM,
    OperationalProviderValidationAuditORM,
)


class DualMarketConfigurationPersistenceError(RuntimeError):
    pass


def _reject_secret_fields(payload: object) -> None:
    prohibited = {"api_key", "api_secret", "password", "token", "credential"}

    def visit(value: object) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                normalized = str(key).lower()
                if normalized in prohibited or normalized.endswith("_secret"):
                    raise DualMarketConfigurationPersistenceError(
                        "M6_04_SECRET_FIELD_PERSISTENCE_BLOCKED"
                    )
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    visit(payload)


class SQLAlchemyDualMarketConfigurationRepository:
    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = factory

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self._factory) as session:
                yield session
        except DualMarketConfigurationPersistenceError:
            raise
        except Exception:
            raise DualMarketConfigurationPersistenceError(
                "M6_04_CONFIGURATION_PERSISTENCE_FAILED_CLOSED"
            ) from None

    async def save_configuration(
        self, configuration: DualMarketOperationalConfiguration
    ) -> None:
        configuration = DualMarketOperationalConfiguration.model_validate_json(
            configuration.model_dump_json()
        )
        payload = configuration.model_dump(mode="json")
        _reject_secret_fields(payload)
        async with self._session() as db:
            row = await db.get(
                DualMarketOperationalConfigurationORM, configuration.content_hash
            )
            if row is not None:
                if self._configuration(row) != configuration:
                    raise DualMarketConfigurationPersistenceError(
                        "M6_04_CONFIGURATION_CONFLICT"
                    )
                return
            conflict = await db.scalar(
                select(DualMarketOperationalConfigurationORM).where(
                    DualMarketOperationalConfigurationORM.configuration_id
                    == configuration.configuration_id,
                    DualMarketOperationalConfigurationORM.version
                    == configuration.version,
                )
            )
            if conflict is not None:
                raise DualMarketConfigurationPersistenceError(
                    "M6_04_CONFIGURATION_CONFLICT"
                )
            db.add(
                DualMarketOperationalConfigurationORM(
                    configuration_hash=configuration.content_hash,
                    configuration_id=configuration.configuration_id,
                    version=configuration.version,
                    state=configuration.state.value,
                    allowlist_hash=configuration.durable_allowlist_hash,
                    payload=payload,
                )
            )

    async def load_configuration(
        self, configuration_hash: str
    ) -> DualMarketOperationalConfiguration:
        async with self._session() as db:
            row = await db.get(
                DualMarketOperationalConfigurationORM, configuration_hash
            )
            if row is None:
                raise DualMarketConfigurationPersistenceError(
                    "M6_04_CONFIGURATION_NOT_FOUND"
                )
            return self._configuration(row)

    async def append_validation_audit(
        self, audit: OperationalProviderValidationAudit
    ) -> None:
        audit = OperationalProviderValidationAudit.model_validate_json(
            audit.model_dump_json()
        )
        payload = audit.model_dump(mode="json")
        _reject_secret_fields(payload)
        async with self._session() as db:
            configuration = await db.get(
                DualMarketOperationalConfigurationORM, audit.configuration_hash
            )
            if configuration is None:
                raise DualMarketConfigurationPersistenceError(
                    "M6_04_CONFIGURATION_NOT_FOUND"
                )
            row = await db.get(OperationalProviderValidationAuditORM, audit.audit_id)
            if row is not None:
                if self._audit(row) != audit:
                    raise DualMarketConfigurationPersistenceError(
                        "M6_04_VALIDATION_AUDIT_CONFLICT"
                    )
                return
            db.add(
                OperationalProviderValidationAuditORM(
                    audit_id=audit.audit_id,
                    configuration_hash=audit.configuration_hash,
                    provider=audit.provider.value,
                    outcome=audit.outcome.value,
                    evidence_hash=audit.evidence_hash,
                    payload=payload,
                )
            )

    async def validation_audits(
        self, configuration_hash: str
    ) -> tuple[OperationalProviderValidationAudit, ...]:
        async with self._session() as db:
            rows = (
                await db.scalars(
                    select(OperationalProviderValidationAuditORM)
                    .where(
                        OperationalProviderValidationAuditORM.configuration_hash
                        == configuration_hash
                    )
                    .order_by(OperationalProviderValidationAuditORM.audit_id)
                )
            ).all()
            return tuple(self._audit(row) for row in rows)

    @staticmethod
    def _configuration(
        row: DualMarketOperationalConfigurationORM,
    ) -> DualMarketOperationalConfiguration:
        _reject_secret_fields(row.payload)
        value = DualMarketOperationalConfiguration.model_validate(row.payload)
        if (
            value.content_hash != row.configuration_hash
            or value.configuration_id != row.configuration_id
            or value.version != row.version
            or value.state.value != row.state
            or value.durable_allowlist_hash != row.allowlist_hash
        ):
            raise DualMarketConfigurationPersistenceError(
                "M6_04_CONFIGURATION_TAMPERED"
            )
        return value

    @staticmethod
    def _audit(
        row: OperationalProviderValidationAuditORM,
    ) -> OperationalProviderValidationAudit:
        _reject_secret_fields(row.payload)
        value = OperationalProviderValidationAudit.model_validate(row.payload)
        if (
            value.audit_id != row.audit_id
            or value.configuration_hash != row.configuration_hash
            or value.provider.value != row.provider
            or value.outcome.value != row.outcome
            or value.evidence_hash != row.evidence_hash
        ):
            raise DualMarketConfigurationPersistenceError(
                "M6_04_VALIDATION_AUDIT_TAMPERED"
            )
        return value
