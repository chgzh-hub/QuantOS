"""Durable repositories for M6 Paper activation governance preparation."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from quantos.db.session import session_scope
from quantos.governance.paper_activation import (
    PaperActivationAuthorityRecord,
    PaperGovernanceApprovalEvent,
    PaperGovernanceApprovalRecord,
    RiskAuthorizationRevocationAuditRecord,
)
from quantos.persistence.exceptions import RepositoryError
from quantos.persistence.models.paper_activation_governance import (
    PaperActivationAuthorityORM,
    PaperGovernanceApprovalEventORM,
    PaperGovernanceApprovalORM,
    RiskAuthorizationRevocationAuditORM,
)


class PaperGovernancePersistenceError(RepositoryError):
    """Raised when governance persistence cannot safely preserve semantics."""


class PaperGovernanceConflictError(PaperGovernancePersistenceError):
    """Raised for a semantic conflict or invalid append-only transition."""


class SQLAlchemyPaperActivationGovernanceRepository:
    """Append-only governance ledger plus immutable authority repository."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self._session_factory) as session:
                yield session
        except PaperGovernancePersistenceError:
            raise
        except (IntegrityError, SQLAlchemyError, ValidationError, ValueError) as exc:
            raise PaperGovernancePersistenceError(
                "Paper governance persistence failed closed."
            ) from exc

    async def create_approval(
        self, approval: PaperGovernanceApprovalRecord
    ) -> PaperGovernanceApprovalRecord:
        async with self._session() as session:
            row = await session.get(PaperGovernanceApprovalORM, approval.approval_id)
            if row is not None:
                current = self._approval(row)
                if current != approval:
                    raise PaperGovernanceConflictError(
                        "Approval identity already has different immutable content."
                    )
                return current
            by_hash = await session.scalar(
                select(PaperGovernanceApprovalORM).where(
                    PaperGovernanceApprovalORM.approval_hash == approval.approval_hash
                )
            )
            if by_hash is not None:
                current = self._approval(by_hash)
                if current != approval:
                    raise PaperGovernanceConflictError(
                        "Approval hash already has different immutable content."
                    )
                return current
            session.add(
                PaperGovernanceApprovalORM(
                    approval_id=approval.approval_id,
                    status=approval.status.value,
                    approval_hash=approval.approval_hash,
                    approval_payload=approval.model_dump(mode="json"),
                    created_at=approval.created_at,
                )
            )
            await session.flush()
            return approval

    async def get_approval(
        self, approval_id: UUID
    ) -> PaperGovernanceApprovalRecord | None:
        async with self._session() as session:
            row = await session.get(PaperGovernanceApprovalORM, approval_id)
            return None if row is None else self._approval(row)

    async def get_approval_state(self, approval_id: UUID) -> str | None:
        async with self._session() as session:
            row = await session.get(PaperGovernanceApprovalORM, approval_id)
            return None if row is None else str(row.status)

    async def append_approval_event(
        self, event: PaperGovernanceApprovalEvent
    ) -> PaperGovernanceApprovalEvent:
        async with self._session() as session:
            approval = await session.scalar(
                select(PaperGovernanceApprovalORM)
                .where(PaperGovernanceApprovalORM.approval_id == event.approval_id)
                .with_for_update()
            )
            if approval is None:
                raise PaperGovernanceConflictError("Approval does not exist.")
            row = await session.get(PaperGovernanceApprovalEventORM, event.event_id)
            if row is not None:
                current = self._event(row)
                if current != event:
                    raise PaperGovernanceConflictError(
                        "Approval event identity conflict."
                    )
                return current
            by_sequence = await session.scalar(
                select(PaperGovernanceApprovalEventORM).where(
                    PaperGovernanceApprovalEventORM.approval_id == event.approval_id,
                    PaperGovernanceApprovalEventORM.sequence == event.sequence,
                )
            )
            if by_sequence is not None:
                current = self._event(by_sequence)
                if current != event:
                    raise PaperGovernanceConflictError(
                        "Approval event sequence conflict."
                    )
                return current
            latest = await session.scalar(
                select(func.max(PaperGovernanceApprovalEventORM.sequence)).where(
                    PaperGovernanceApprovalEventORM.approval_id == event.approval_id
                )
            )
            if event.sequence != int(latest or 0) + 1:
                raise PaperGovernanceConflictError(
                    "Approval event sequence is not the next append-only value."
                )
            if event.event_type.value != "CREATED":
                approval.status = event.event_type.value
            session.add(
                PaperGovernanceApprovalEventORM(
                    event_id=event.event_id,
                    approval_id=event.approval_id,
                    sequence=event.sequence,
                    event_type=event.event_type.value,
                    event_hash=event.event_hash,
                    event_payload=event.model_dump(mode="json"),
                    created_at=event.event_at,
                )
            )
            await session.flush()
            return event

    async def list_approval_events(
        self, approval_id: UUID
    ) -> tuple[PaperGovernanceApprovalEvent, ...]:
        async with self._session() as session:
            rows = tuple(
                await session.scalars(
                    select(PaperGovernanceApprovalEventORM)
                    .where(PaperGovernanceApprovalEventORM.approval_id == approval_id)
                    .order_by(PaperGovernanceApprovalEventORM.sequence)
                )
            )
            return tuple(self._event(row) for row in rows)

    async def save_activation_authority(
        self, authority: PaperActivationAuthorityRecord
    ) -> PaperActivationAuthorityRecord:
        if authority.state.value == "ACTIVE":
            raise PaperGovernanceConflictError(
                "PAPER_ACTIVATION_NOT_ALLOWED_IN_PREREQUISITE_MILESTONE"
            )
        async with self._session() as session:
            row = await session.get(
                PaperActivationAuthorityORM, authority.activation_id
            )
            if row is not None:
                current = self._activation(row)
                if current != authority:
                    raise PaperGovernanceConflictError(
                        "Activation authority identity conflict."
                    )
                return current
            session.add(
                PaperActivationAuthorityORM(
                    activation_id=authority.activation_id,
                    approval_id=authority.approval_id,
                    state=authority.state.value,
                    activation_hash=authority.activation_hash,
                    activation_payload=authority.model_dump(mode="json"),
                    created_at=authority.created_at,
                )
            )
            await session.flush()
            return authority

    async def get_activation_authority(
        self, activation_id: UUID
    ) -> PaperActivationAuthorityRecord | None:
        async with self._session() as session:
            row = await session.get(PaperActivationAuthorityORM, activation_id)
            return None if row is None else self._activation(row)

    async def save_revocation_audit(
        self, audit: RiskAuthorizationRevocationAuditRecord
    ) -> RiskAuthorizationRevocationAuditRecord:
        async with self._session() as session:
            row = await session.get(RiskAuthorizationRevocationAuditORM, audit.audit_id)
            if row is not None:
                current = self._audit(row)
                if current != audit:
                    raise PaperGovernanceConflictError(
                        "Revocation audit identity conflict."
                    )
                return current
            by_switch = await session.scalar(
                select(RiskAuthorizationRevocationAuditORM).where(
                    RiskAuthorizationRevocationAuditORM.authorization_id
                    == audit.authorization_id,
                    RiskAuthorizationRevocationAuditORM.switch_event_id
                    == audit.switch_event_id,
                )
            )
            if by_switch is not None:
                current = self._audit(by_switch)
                if current != audit:
                    raise PaperGovernanceConflictError(
                        "Revocation audit semantic retry conflict."
                    )
                return current
            session.add(
                RiskAuthorizationRevocationAuditORM(
                    audit_id=audit.audit_id,
                    authorization_id=audit.authorization_id,
                    switch_event_id=audit.switch_event_id,
                    policy_hash=audit.policy_hash,
                    record_hash=audit.record_hash,
                    audit_payload=audit.model_dump(mode="json"),
                    created_at=audit.created_at,
                )
            )
            await session.flush()
            return audit

    async def get_revocation_audit(
        self, audit_id: UUID
    ) -> RiskAuthorizationRevocationAuditRecord | None:
        async with self._session() as session:
            row = await session.get(RiskAuthorizationRevocationAuditORM, audit_id)
            return None if row is None else self._audit(row)

    @staticmethod
    def _approval(row: PaperGovernanceApprovalORM) -> PaperGovernanceApprovalRecord:
        return PaperGovernanceApprovalRecord.model_validate(row.approval_payload)

    @staticmethod
    def _event(row: PaperGovernanceApprovalEventORM) -> PaperGovernanceApprovalEvent:
        return PaperGovernanceApprovalEvent.model_validate(row.event_payload)

    @staticmethod
    def _activation(
        row: PaperActivationAuthorityORM,
    ) -> PaperActivationAuthorityRecord:
        return PaperActivationAuthorityRecord.model_validate(row.activation_payload)

    @staticmethod
    def _audit(
        row: RiskAuthorizationRevocationAuditORM,
    ) -> RiskAuthorizationRevocationAuditRecord:
        return RiskAuthorizationRevocationAuditRecord.model_validate(row.audit_payload)
