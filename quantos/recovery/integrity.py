"""Read-only integrity checking for the durable M3-06 risk ledger."""

from __future__ import annotations

from datetime import datetime

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from quantos.persistence.models import (
    RiskAuditRecordORM,
    RiskAuthorizationEventORM,
    RiskAuthorizationORM,
    RiskEvaluationORM,
)
from quantos.recovery.models import (
    LedgerIntegrityStatus,
    RiskLedgerIntegrityIssue,
    RiskLedgerIntegrityReport,
)
from quantos.risk.authorization import (
    RiskAuthorizationBundle,
    RiskAuthorizationEvent,
    RiskAuthorizationRecord,
    derive_authorization_state,
)
from quantos.risk.limit_engine import (
    VersionedRiskAuditRecord,
    VersionedRiskEvaluation,
)


class RiskLedgerIntegrityChecker:
    """Validate persisted payloads, normalized columns, links, and event history."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def check(self, *, checked_at: datetime) -> RiskLedgerIntegrityReport:
        issues: list[RiskLedgerIntegrityIssue] = []
        checked = 0
        try:
            async with self._session_factory() as session:
                authorizations = (
                    await session.scalars(
                        select(RiskAuthorizationORM).order_by(
                            RiskAuthorizationORM.authorization_id
                        )
                    )
                ).all()
                checked = len(authorizations)
                for row in authorizations:
                    await self._check_authorization(session, row, checked_at, issues)
                await self._check_orphans(session, issues)
        except SQLAlchemyError:
            issues.append(
                _issue(
                    LedgerIntegrityStatus.LEDGER_INCOMPLETE,
                    "ledger",
                    "unavailable",
                    "AUTHORIZATION_LEDGER_UNAVAILABLE",
                )
            )
        status = _overall_status(issues)
        return RiskLedgerIntegrityReport(
            status=status,
            checked_authorizations=checked,
            issues=tuple(issues),
            checked_at=checked_at,
        )

    async def _check_authorization(
        self,
        session: AsyncSession,
        row: RiskAuthorizationORM,
        checked_at: datetime,
        issues: list[RiskLedgerIntegrityIssue],
    ) -> None:
        record_id = str(row.authorization_id)
        evaluation_row = await session.get(RiskEvaluationORM, row.evaluation_id)
        audit_row = await session.get(RiskAuditRecordORM, row.audit_id)
        if evaluation_row is None or audit_row is None:
            issues.append(
                _issue(
                    LedgerIntegrityStatus.LEDGER_INCOMPLETE,
                    "authorization",
                    record_id,
                    "MISSING_EVALUATION_OR_AUDIT",
                )
            )
            return
        try:
            evaluation = VersionedRiskEvaluation.model_validate(
                evaluation_row.evaluation_payload
            )
            audit = VersionedRiskAuditRecord.model_validate(audit_row.audit_payload)
            authorization = RiskAuthorizationRecord.model_validate(
                row.authorization_payload
            )
            RiskAuthorizationBundle(
                evaluation=evaluation,
                audit_record=audit,
                authorization=authorization,
            )
        except (ValidationError, ValueError):
            issues.append(
                _issue(
                    LedgerIntegrityStatus.PAYLOAD_INVALID,
                    "authorization",
                    record_id,
                    "PAYLOAD_IDENTITY_INVALID",
                )
            )
            return
        if not _normalized_columns_match(row, evaluation_row, audit_row, authorization):
            issues.append(
                _issue(
                    LedgerIntegrityStatus.HASH_MISMATCH,
                    "authorization",
                    record_id,
                    "NORMALIZED_COLUMN_PAYLOAD_MISMATCH",
                )
            )
        event_rows = (
            await session.scalars(
                select(RiskAuthorizationEventORM)
                .where(
                    RiskAuthorizationEventORM.authorization_id
                    == row.authorization_id
                )
                .order_by(
                    RiskAuthorizationEventORM.event_at,
                    RiskAuthorizationEventORM.event_hash,
                )
            )
        ).all()
        try:
            events = tuple(
                RiskAuthorizationEvent.model_validate(item.event_payload)
                for item in event_rows
            )
            if any(
                item.event_id != domain.event_id
                or item.event_hash != domain.event_hash
                or item.event_type != domain.event_type.value
                or item.authorization_id != domain.authorization_id
                for item, domain in zip(event_rows, events, strict=True)
            ):
                raise ValueError("event normalized columns differ")
            derive_authorization_state(
                authorization, events, current_time=checked_at
            )
        except (ValidationError, ValueError):
            issues.append(
                _issue(
                    LedgerIntegrityStatus.INVALID_EVENT_SEQUENCE,
                    "authorization_event",
                    record_id,
                    "INVALID_EVENT_PAYLOAD_OR_SEQUENCE",
                )
            )

    async def _check_orphans(
        self,
        session: AsyncSession,
        issues: list[RiskLedgerIntegrityIssue],
    ) -> None:
        audit_ids = set(await session.scalars(select(RiskAuditRecordORM.audit_id)))
        authorization_audits = set(
            await session.scalars(select(RiskAuthorizationORM.audit_id))
        )
        for orphan in sorted(audit_ids - authorization_audits, key=str):
            issues.append(
                _issue(
                    LedgerIntegrityStatus.LEDGER_INCOMPLETE,
                    "audit",
                    str(orphan),
                    "ORPHAN_AUDIT",
                )
            )
        evaluation_ids = set(
            await session.scalars(select(RiskEvaluationORM.evaluation_id))
        )
        audit_evaluations = set(
            await session.scalars(select(RiskAuditRecordORM.evaluation_id))
        )
        for orphan in sorted(evaluation_ids - audit_evaluations, key=str):
            issues.append(
                _issue(
                    LedgerIntegrityStatus.LEDGER_INCOMPLETE,
                    "evaluation",
                    str(orphan),
                    "ORPHAN_EVALUATION",
                )
            )


def _normalized_columns_match(
    authorization_row: RiskAuthorizationORM,
    evaluation_row: RiskEvaluationORM,
    audit_row: RiskAuditRecordORM,
    authorization: RiskAuthorizationRecord,
) -> bool:
    return (
        authorization_row.authorization_id == authorization.authorization_id
        and authorization_row.authorization_hash == authorization.authorization_hash
        and authorization_row.evaluation_hash == authorization.evaluation_hash
        and authorization_row.audit_hash == authorization.audit_hash
        and evaluation_row.evaluation_hash == authorization.evaluation_hash
        and audit_row.audit_hash == authorization.audit_hash
        and authorization_row.accounting_state_hash
        == authorization.accounting_state_hash
        and authorization_row.portfolio_valuation_hash
        == authorization.portfolio_valuation_hash
        and authorization_row.effective_policy_hash
        == authorization.effective_policy_hash
        and authorization_row.operational_state_hash
        == authorization.operational_state_hash
        and authorization_row.decision_type == authorization.decision_type.value
        and authorization_row.authorization_status
        == authorization.authorization_status.value
    )


def _overall_status(
    issues: list[RiskLedgerIntegrityIssue],
) -> LedgerIntegrityStatus:
    for status in (
        LedgerIntegrityStatus.PAYLOAD_INVALID,
        LedgerIntegrityStatus.HASH_MISMATCH,
        LedgerIntegrityStatus.INVALID_EVENT_SEQUENCE,
        LedgerIntegrityStatus.LEDGER_INCOMPLETE,
    ):
        if any(item.status is status for item in issues):
            return status
    return LedgerIntegrityStatus.VALID


def _issue(
    status: LedgerIntegrityStatus,
    record_type: str,
    record_id: str,
    reason_code: str,
) -> RiskLedgerIntegrityIssue:
    return RiskLedgerIntegrityIssue(
        status=status,
        record_type=record_type,
        record_id=record_id,
        reason_code=reason_code,
    )
