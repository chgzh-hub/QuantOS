"""Transactional PostgreSQL repository for M3-06 risk authorization bundles."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, cast
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from quantos.db.session import session_scope
from quantos.persistence.exceptions import (
    AuthorizationConflictError,
    IllegalAuthorizationTransitionError,
    RepositoryError,
)
from quantos.persistence.models import (
    RiskAuditRecordORM,
    RiskAuthorizationEventORM,
    RiskAuthorizationORM,
    RiskEvaluationORM,
)
from quantos.risk.authorization import (
    AuthorizationConsumptionState,
    AuthorizationEventType,
    AuthorizationRevocationReason,
    ConsumptionAttemptStatus,
    RecoveredRiskAuthorizationBundle,
    RiskAuthorizationBundle,
    RiskAuthorizationBundleRepository,
    RiskAuthorizationEvent,
    RiskAuthorizationStatus,
    derive_authorization_state,
)
from quantos.risk.limit_engine import (
    VersionedRiskAuditRecord,
    VersionedRiskEvaluation,
)


class SQLAlchemyRiskAuthorizationBundleRepository(RiskAuthorizationBundleRepository):
    """Persist evaluation, audit, and authorization in one transaction."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self._session_factory) as session:
                yield session
        except (AuthorizationConflictError, IllegalAuthorizationTransitionError):
            raise
        except IntegrityError:
            raise RepositoryError(
                "Risk authorization transaction violated ledger integrity."
            ) from None
        except (SQLAlchemyError, ValidationError, ValueError):
            raise RepositoryError(
                "Risk authorization transaction failed safely."
            ) from None

    async def persist_bundle(
        self, bundle: RiskAuthorizationBundle
    ) -> RecoveredRiskAuthorizationBundle:
        async with self._session() as session:
            await self._lock_intent_authority(
                session, bundle.authorization.order_intent_id
            )
            existing = await session.get(
                RiskAuthorizationORM, bundle.authorization.authorization_id
            )
            if existing is not None:
                recovered = await self._load(
                    session, existing, bundle.evaluation.evaluation_timestamp
                )
                if recovered.bundle != bundle:
                    raise AuthorizationConflictError(
                        "Authorization identity exists with different facts."
                    )
                return recovered

            await self._reject_partial_identity(session, bundle)
            await self._reject_active_intent_conflict(session, bundle)
            session.add(self._evaluation_row(bundle))
            await session.flush()
            session.add(self._audit_row(bundle))
            await session.flush()
            await self._before_authorization_insert(session, bundle)
            session.add(self._authorization_row(bundle))
            await session.flush()
            return RecoveredRiskAuthorizationBundle(
                bundle=bundle,
                events=(),
                state=derive_authorization_state(
                    bundle.authorization,
                    (),
                    current_time=bundle.evaluation.evaluation_timestamp,
                ),
            )

    async def get_by_authorization_id(
        self, authorization_id: UUID, *, current_time: datetime
    ) -> RecoveredRiskAuthorizationBundle | None:
        async with self._session() as session:
            row = await session.get(RiskAuthorizationORM, authorization_id)
            return None if row is None else await self._load(session, row, current_time)

    async def get_by_evaluation_id(
        self, evaluation_id: UUID, *, current_time: datetime
    ) -> RecoveredRiskAuthorizationBundle | None:
        statement = select(RiskAuthorizationORM).where(
            RiskAuthorizationORM.evaluation_id == evaluation_id
        )
        async with self._session() as session:
            row = (await session.execute(statement)).scalar_one_or_none()
            return None if row is None else await self._load(session, row, current_time)

    async def list_by_order_intent_id(
        self, order_intent_id: UUID, *, current_time: datetime
    ) -> tuple[RecoveredRiskAuthorizationBundle, ...]:
        statement = (
            select(RiskAuthorizationORM)
            .where(RiskAuthorizationORM.order_intent_id == order_intent_id)
            .order_by(
                RiskAuthorizationORM.issued_at, RiskAuthorizationORM.authorization_id
            )
        )
        return await self._list(statement, current_time)

    async def list_by_correlation_id(
        self, correlation_id: UUID, *, current_time: datetime
    ) -> tuple[RecoveredRiskAuthorizationBundle, ...]:
        statement = (
            select(RiskAuthorizationORM)
            .where(RiskAuthorizationORM.correlation_id == correlation_id)
            .order_by(
                RiskAuthorizationORM.issued_at, RiskAuthorizationORM.authorization_id
            )
        )
        return await self._list(statement, current_time)

    async def list_active_eligible(
        self, *, current_time: datetime
    ) -> tuple[RecoveredRiskAuthorizationBundle, ...]:
        statement = (
            select(RiskAuthorizationORM)
            .where(
                RiskAuthorizationORM.authorization_status
                == RiskAuthorizationStatus.AUTHORIZED.value
            )
            .order_by(
                RiskAuthorizationORM.issued_at, RiskAuthorizationORM.authorization_id
            )
        )
        values = await self._list(statement, current_time)
        return tuple(
            item
            for item in values
            if item.state.status is RiskAuthorizationStatus.AUTHORIZED
            and item.state.consumption_state is AuthorizationConsumptionState.AVAILABLE
        )

    async def list_by_decision_status(
        self,
        *,
        decision_type: str,
        authorization_status: RiskAuthorizationStatus,
        current_time: datetime,
    ) -> tuple[RecoveredRiskAuthorizationBundle, ...]:
        statement = (
            select(RiskAuthorizationORM)
            .where(
                RiskAuthorizationORM.decision_type == decision_type,
                RiskAuthorizationORM.authorization_status == authorization_status.value,
            )
            .order_by(
                RiskAuthorizationORM.issued_at, RiskAuthorizationORM.authorization_id
            )
        )
        return await self._list(statement, current_time)

    async def consume(
        self, authorization_id: UUID, *, consumed_at: datetime, authority: str
    ) -> ConsumptionAttemptStatus:
        async with self._session() as session:
            row = await self._locked_authorization(session, authorization_id)
            recovered = await self._load(session, row, consumed_at)
            if recovered.state.status is RiskAuthorizationStatus.NOT_AUTHORIZED:
                return ConsumptionAttemptStatus.NOT_AUTHORIZED
            if recovered.state.status is RiskAuthorizationStatus.REVOKED:
                return ConsumptionAttemptStatus.REVOKED
            if recovered.state.status is RiskAuthorizationStatus.EXPIRED:
                return ConsumptionAttemptStatus.EXPIRED
            if (
                recovered.state.consumption_state
                is AuthorizationConsumptionState.CONSUMED
            ):
                return ConsumptionAttemptStatus.ALREADY_CONSUMED
            event = RiskAuthorizationEvent.create(
                authorization_id=authorization_id,
                event_type=AuthorizationEventType.CONSUMED,
                event_at=consumed_at,
                authority=authority,
            )
            session.add(self._event_row(event))
            await session.flush()
            return ConsumptionAttemptStatus.CONSUMED

    async def revoke(
        self,
        authorization_id: UUID,
        *,
        reason: AuthorizationRevocationReason,
        revoked_at: datetime,
        authority: str,
    ) -> RiskAuthorizationEvent:
        async with self._session() as session:
            row = await self._locked_authorization(session, authorization_id)
            recovered = await self._load(session, row, revoked_at)
            existing = tuple(
                event
                for event in recovered.events
                if event.event_type is AuthorizationEventType.REVOKED
            )
            proposed = RiskAuthorizationEvent.create(
                authorization_id=authorization_id,
                event_type=AuthorizationEventType.REVOKED,
                reason_code=reason,
                event_at=revoked_at,
                authority=authority,
            )
            if existing:
                if existing[0] != proposed:
                    raise IllegalAuthorizationTransitionError(
                        "Authorization already has a different revocation."
                    )
                return existing[0]
            if (
                recovered.state.status is not RiskAuthorizationStatus.AUTHORIZED
                or recovered.state.consumption_state
                is not AuthorizationConsumptionState.AVAILABLE
            ):
                raise IllegalAuthorizationTransitionError(
                    "Only an available authorization can be revoked."
                )
            session.add(self._event_row(proposed))
            await session.flush()
            return proposed

    async def _list(
        self, statement: Any, current_time: datetime
    ) -> tuple[RecoveredRiskAuthorizationBundle, ...]:
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
            loaded: list[RecoveredRiskAuthorizationBundle] = []
            for row in rows:
                loaded.append(await self._load(session, row, current_time))
            return tuple(loaded)

    async def _load(
        self,
        session: AsyncSession,
        authorization_row: RiskAuthorizationORM,
        current_time: datetime,
    ) -> RecoveredRiskAuthorizationBundle:
        evaluation_row = await session.get(
            RiskEvaluationORM, authorization_row.evaluation_id
        )
        audit_row = await session.get(RiskAuditRecordORM, authorization_row.audit_id)
        if evaluation_row is None or audit_row is None:
            raise RepositoryError("Risk authorization has an orphaned ledger record.")
        statement = (
            select(RiskAuthorizationEventORM)
            .where(
                RiskAuthorizationEventORM.authorization_id
                == authorization_row.authorization_id
            )
            .order_by(
                RiskAuthorizationEventORM.event_at,
                RiskAuthorizationEventORM.event_hash,
            )
        )
        event_rows = (await session.scalars(statement)).all()
        bundle = RiskAuthorizationBundle(
            evaluation=VersionedRiskEvaluation.model_validate(
                evaluation_row.evaluation_payload
            ),
            audit_record=VersionedRiskAuditRecord.model_validate(
                audit_row.audit_payload
            ),
            authorization=self._authorization_domain(authorization_row),
        )
        events = tuple(
            RiskAuthorizationEvent.model_validate(item.event_payload)
            for item in event_rows
        )
        return RecoveredRiskAuthorizationBundle(
            bundle=bundle,
            events=events,
            state=derive_authorization_state(
                bundle.authorization, events, current_time=current_time
            ),
        )

    async def _reject_partial_identity(
        self, session: AsyncSession, bundle: RiskAuthorizationBundle
    ) -> None:
        if (
            await session.get(RiskEvaluationORM, bundle.evaluation.evaluation_id)
            is not None
            or await session.get(RiskAuditRecordORM, bundle.audit_record.audit_id)
            is not None
        ):
            raise AuthorizationConflictError(
                "Partial or conflicting risk ledger identity already exists."
            )

    async def _reject_active_intent_conflict(
        self, session: AsyncSession, bundle: RiskAuthorizationBundle
    ) -> None:
        statement = select(RiskAuthorizationORM).where(
            RiskAuthorizationORM.order_intent_id
            == bundle.authorization.order_intent_id,
            RiskAuthorizationORM.authorization_status
            == RiskAuthorizationStatus.AUTHORIZED.value,
        )
        rows = (await session.scalars(statement)).all()
        for row in rows:
            recovered = await self._load(session, row, bundle.authorization.issued_at)
            if (
                recovered.state.status is RiskAuthorizationStatus.AUTHORIZED
                and recovered.state.consumption_state
                is AuthorizationConsumptionState.AVAILABLE
            ):
                raise AuthorizationConflictError(
                    "Order intent already has a different active authorization."
                )

    @staticmethod
    async def _lock_intent_authority(
        session: AsyncSession, order_intent_id: UUID
    ) -> None:
        lock_key = int.from_bytes(
            order_intent_id.bytes[:8], byteorder="big", signed=True
        )
        await session.scalar(select(func.pg_advisory_xact_lock(lock_key)))

    async def _locked_authorization(
        self, session: AsyncSession, authorization_id: UUID
    ) -> RiskAuthorizationORM:
        statement = (
            select(RiskAuthorizationORM)
            .where(RiskAuthorizationORM.authorization_id == authorization_id)
            .with_for_update()
        )
        row = (await session.execute(statement)).scalar_one_or_none()
        if row is None:
            raise RepositoryError("Risk authorization was not found.")
        return row

    async def _before_authorization_insert(
        self, session: AsyncSession, bundle: RiskAuthorizationBundle
    ) -> None:
        """Test seam executed inside the transaction before authorization insert."""

    @staticmethod
    def _evaluation_row(bundle: RiskAuthorizationBundle) -> RiskEvaluationORM:
        evaluation = bundle.evaluation
        authorization = bundle.authorization
        core = evaluation.original_core_evaluation
        ordered = {
            "core": _json_list(core.ordered_rule_results),
            "original_limits": _json_list(evaluation.original_limit_results),
            "revalidation_core": (
                []
                if evaluation.revalidation_core_evaluation is None
                else _json_list(
                    evaluation.revalidation_core_evaluation.ordered_rule_results
                )
            ),
            "revalidation_limits": _json_list(evaluation.revalidation_limit_results),
        }
        return RiskEvaluationORM(
            evaluation_id=evaluation.evaluation_id,
            evaluation_hash=evaluation.evaluation_hash,
            idempotency_key=evaluation.idempotency_key,
            order_intent_id=evaluation.order_intent_id,
            correlation_id=authorization.correlation_id,
            normalized_intent_hash=authorization.normalized_intent_hash,
            original_context_hash=evaluation.original_context_hash,
            accounting_state_hash=core.accounting_state_hash,
            portfolio_valuation_hash=core.portfolio_valuation_hash,
            market_context_hash=core.market_context_hash,
            policy_id=core.policy_id,
            policy_version=core.policy_version,
            policy_hash=core.policy_hash,
            effective_policy_hash=evaluation.effective_policy_hash,
            limit_set_hash=evaluation.limit_set_hash,
            operational_state_hash=core.operational_state_hash,
            evaluation_timestamp=evaluation.evaluation_timestamp,
            ordered_rule_results=ordered,
            final_decision_type=evaluation.final_decision.decision.value,
            evaluation_payload=_json_model(evaluation),
        )

    @staticmethod
    def _audit_row(bundle: RiskAuthorizationBundle) -> RiskAuditRecordORM:
        evaluation = bundle.evaluation
        audit = bundle.audit_record
        core_results = evaluation.original_core_evaluation.ordered_rule_results
        limit_results = (
            evaluation.original_limit_results + evaluation.revalidation_limit_results
        )
        identities: list[object] = [
            item.rule.model_dump(mode="json") for item in core_results
        ] + [item.rule.model_dump(mode="json") for item in limit_results]
        outcomes = cast(
            list[object],
            [item.outcome.value for item in core_results]
            + [item.outcome.value for item in limit_results],
        )
        reasons = cast(
            list[object],
            [item.reason_code.value for item in core_results]
            + [item.audit.reason_code.value for item in limit_results],
        )
        modifications: list[object] = []
        exceptions: list[object] = []
        for item in core_results:
            if item.modification is not None:
                modifications.append(item.modification.model_dump(mode="json"))
            if item.exception_type is not None:
                exceptions.append(
                    {
                        "exception_type": item.exception_type,
                        "sanitized_error_fingerprint": item.sanitized_error_fingerprint,
                    }
                )
        for limit_item in limit_results:
            if limit_item.modification is not None:
                modifications.append(limit_item.modification.model_dump(mode="json"))
            if limit_item.exception_type is not None:
                exceptions.append(
                    {
                        "exception_type": limit_item.exception_type,
                        "sanitized_error_fingerprint": (
                            limit_item.sanitized_error_fingerprint
                        ),
                    }
                )
        return RiskAuditRecordORM(
            audit_id=audit.audit_id,
            evaluation_id=audit.evaluation_id,
            evaluation_hash=audit.evaluation_hash,
            audit_hash=audit.audit_hash,
            ordered_rule_identities=identities,
            rule_outcomes=outcomes,
            reason_codes=reasons,
            limit_provenance=[
                item.model_dump(mode="json") for item in audit.limit_facts
            ],
            modification_proposals=modifications,
            sanitized_exception_identities=exceptions,
            final_decision_type=audit.final_outcome.value,
            audit_payload=_json_model(audit),
        )

    @staticmethod
    def _authorization_row(bundle: RiskAuthorizationBundle) -> RiskAuthorizationORM:
        value = bundle.authorization
        return RiskAuthorizationORM(
            authorization_id=value.authorization_id,
            evaluation_id=value.evaluation_id,
            audit_id=value.audit_id,
            authorization_hash=value.authorization_hash,
            evaluation_hash=value.evaluation_hash,
            audit_hash=value.audit_hash,
            order_intent_id=value.order_intent_id,
            correlation_id=value.correlation_id,
            original_intent_hash=value.original_intent_hash,
            effective_intent_hash=value.effective_intent_hash,
            effective_intent_payload=value.effective_intent.model_dump(mode="json"),
            policy_id=value.policy_id,
            policy_version=value.policy_version,
            policy_hash=value.policy_hash,
            effective_policy_hash=value.effective_policy_hash,
            limit_set_hash=value.limit_set_hash,
            accounting_state_hash=value.accounting_state_hash,
            portfolio_valuation_hash=value.portfolio_valuation_hash,
            market_context_hash=value.market_context_hash,
            operational_state_hash=value.operational_state_hash,
            decision_type=value.decision_type.value,
            authorization_status=value.authorization_status.value,
            issued_at=value.issued_at,
            valid_until=value.valid_until,
            initial_consumption_state=value.initial_consumption_state.value,
            downstream_eligibility=value.downstream_eligibility,
            authorization_policy_id=value.authorization_policy_id,
            authorization_policy_hash=value.authorization_policy_hash,
            authorization_payload=_json_model(value),
        )

    @staticmethod
    def _authorization_domain(row: RiskAuthorizationORM) -> Any:
        from quantos.risk.authorization import RiskAuthorizationRecord

        return RiskAuthorizationRecord.model_validate(row.authorization_payload)

    @staticmethod
    def _event_row(value: RiskAuthorizationEvent) -> RiskAuthorizationEventORM:
        return RiskAuthorizationEventORM(
            event_id=value.event_id,
            authorization_id=value.authorization_id,
            event_type=value.event_type.value,
            reason_code=None if value.reason_code is None else value.reason_code.value,
            authority=value.authority,
            event_at=value.event_at,
            event_hash=value.event_hash,
            event_payload=_json_model(value),
        )


def _json_model(value: BaseModel) -> dict[str, object]:
    return cast(dict[str, object], json.loads(value.model_dump_json()))


def _json_list(values: tuple[BaseModel, ...]) -> list[object]:
    return [json.loads(item.model_dump_json()) for item in values]
