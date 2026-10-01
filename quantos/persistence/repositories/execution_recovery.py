"""PostgreSQL execution-chain tracing and append-only recovery audit."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from quantos.core.models import Order, Trade
from quantos.db.session import session_scope
from quantos.execution.broker_cancellation import (
    BrokerOrderReconciliationRecord,
    OrderCancelRecord,
)
from quantos.execution.broker_fill import BrokerFillEvent, TradeExecutionLink
from quantos.execution.broker_submission import BrokerOrderLink, OrderSubmissionRecord
from quantos.execution.models import (
    ExecutionAttempt,
    ExecutionOrderLink,
    ExecutionRequest,
)
from quantos.execution.recovery import (
    ExecutionChainFacts,
    ExecutionRecoveryAuditRecord,
    ExecutionRecoveryLookup,
)
from quantos.persistence.exceptions import RepositoryError
from quantos.persistence.mappers.core import order_to_domain, trade_to_domain
from quantos.persistence.models import OrderORM, TradeORM
from quantos.persistence.models.broker_cancellation import (
    BrokerOrderReconciliationRecordORM,
    OrderCancelRecordORM,
)
from quantos.persistence.models.broker_fill import (
    BrokerFillEventORM,
    TradeExecutionLinkORM,
)
from quantos.persistence.models.broker_submission import (
    BrokerOrderLinkORM,
    OrderSubmissionRecordORM,
)
from quantos.persistence.models.execution import ExecutionAttemptORM
from quantos.persistence.models.execution_recovery import (
    ExecutionRecoveryAuditRecordORM,
)
from quantos.persistence.models.order_lifecycle import (
    ExecutionOrderLinkORM,
    OrderLifecycleEventORM,
)
from quantos.persistence.models.recovery import (
    PortfolioAccountingStateORM,
    PortfolioAccountingTransitionORM,
)
from quantos.persistence.models.risk import RiskAuthorizationORM
from quantos.portfolio.accounting_models import (
    PortfolioAccountingState,
    PortfolioTradeTransition,
    trade_semantic_hash,
)
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.authorization import RiskAuthorizationRecord


class SQLAlchemyExecutionRecoveryRepository:
    """Resolve a complete chain without ever invoking a broker or cache."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self._session_factory) as session:
                yield session
        except RepositoryError:
            raise
        except (IntegrityError, SQLAlchemyError, ValidationError, ValueError):
            raise RepositoryError("Execution recovery failed safely.") from None

    async def load_facts(self, lookup: ExecutionRecoveryLookup) -> ExecutionChainFacts:
        async with self._session() as session:
            authorization_id = await self._resolve_authorization_id(session, lookup)
            authorization_row = await session.get(
                RiskAuthorizationORM, authorization_id
            )
            if authorization_row is None:
                raise RepositoryError("Execution authorization was not found.")
            authorization = RiskAuthorizationRecord.model_validate(
                authorization_row.authorization_payload
            )
            if (
                authorization.authorization_id != authorization_row.authorization_id
                or authorization.authorization_hash
                != authorization_row.authorization_hash
            ):
                raise RepositoryError("Execution authorization integrity differs.")

            attempt_row = await session.scalar(
                select(ExecutionAttemptORM).where(
                    ExecutionAttemptORM.authorization_id == authorization_id
                )
            )
            request: ExecutionRequest | None = None
            attempt: ExecutionAttempt | None = None
            order_link_row: ExecutionOrderLinkORM | None = None
            if attempt_row is not None:
                request = ExecutionRequest.model_validate(attempt_row.request_payload)
                attempt = ExecutionAttempt.model_validate(attempt_row.attempt_payload)
                if (
                    request.execution_request_hash != attempt_row.execution_request_hash
                    or attempt.attempt_hash != attempt_row.attempt_hash
                ):
                    raise RepositoryError("Execution attempt integrity differs.")
                order_link_row = await session.scalar(
                    select(ExecutionOrderLinkORM).where(
                        ExecutionOrderLinkORM.execution_attempt_id
                        == attempt.execution_attempt_id
                    )
                )

            order: Order | None = None
            order_link: ExecutionOrderLink | None = None
            submission_row: OrderSubmissionRecordORM | None = None
            broker_link_row: BrokerOrderLinkORM | None = None
            if order_link_row is not None:
                order_link = ExecutionOrderLink.model_validate(
                    order_link_row.link_payload
                )
                if order_link.link_hash != order_link_row.link_hash:
                    raise RepositoryError("Execution order link integrity differs.")
                order_row = await session.get(OrderORM, order_link.order_id)
                if order_row is None:
                    raise RepositoryError("Execution order link is orphaned.")
                order = order_to_domain(order_row)
                submission_row = await session.scalar(
                    select(OrderSubmissionRecordORM).where(
                        OrderSubmissionRecordORM.order_id == order.order_id
                    )
                )
                broker_link_row = await session.scalar(
                    select(BrokerOrderLinkORM).where(
                        BrokerOrderLinkORM.order_id == order.order_id
                    )
                )

            submission: OrderSubmissionRecord | None = None
            broker_link: BrokerOrderLink | None = None
            if submission_row is not None:
                submission = OrderSubmissionRecord.model_validate(
                    submission_row.record_payload
                )
                if submission.record_hash != submission_row.record_hash:
                    raise RepositoryError("Submission integrity differs.")
            if broker_link_row is not None:
                broker_link = BrokerOrderLink.model_validate(
                    broker_link_row.link_payload
                )
                if broker_link.link_hash != broker_link_row.link_hash:
                    raise RepositoryError("Broker order link integrity differs.")

            order_id = None if order is None else order.order_id
            fills = await self._fills(session, order_id)
            trade_links = await self._trade_links(session, order_id)
            trades = await self._trades(
                session, tuple(link.trade_id for link in trade_links)
            )
            transitions = await self._transitions(
                session, tuple(trade.trade_id for trade in trades)
            )
            accounting_state_hash = await self._accounting_state_hash(
                session, transitions
            )
            cancellation, reconciliation = await self._cancellation(session, order_id)
            lifecycle_hashes = await self._lifecycle_hashes(session, order_id)

            return ExecutionChainFacts.create(
                authorization_id=authorization.authorization_id,
                authorization_status=authorization.authorization_status.value,
                authorization_hash=authorization.authorization_hash,
                execution_request_id=None
                if request is None
                else request.execution_request_id,
                execution_request_hash=None
                if request is None
                else request.execution_request_hash,
                execution_attempt_id=None
                if attempt is None
                else attempt.execution_attempt_id,
                attempt_hash=None if attempt is None else attempt.attempt_hash,
                order_id=order_id,
                order_hash=None
                if order is None
                else portfolio_semantic_hash(order.model_dump(mode="json")),
                order_status=None if order is None else order.status.value,
                ordered_quantity=None if order is None else str(order.quantity),
                filled_quantity=None if order is None else str(order.filled_quantity),
                order_link_hash=None if order_link is None else order_link.link_hash,
                client_order_id=None
                if submission is None
                else submission.client_order_id,
                submission_state=None if submission is None else submission.state.value,
                submission_hash=None if submission is None else submission.record_hash,
                broker_order_id=None
                if broker_link is None
                else broker_link.broker_order_id,
                broker_link_hash=None if broker_link is None else broker_link.link_hash,
                fill_hashes=tuple(fill.event_hash for fill in fills),
                fill_quantities=tuple(str(fill.fill_quantity) for fill in fills),
                fill_commissions=tuple(str(fill.commission) for fill in fills),
                trade_ids=tuple(trade.trade_id for trade in trades),
                trade_hashes=tuple(trade_semantic_hash(trade) for trade in trades),
                trade_quantities=tuple(str(trade.quantity) for trade in trades),
                trade_commissions=tuple(str(trade.commission) for trade in trades),
                trade_link_hashes=tuple(link.link_hash for link in trade_links),
                accounting_transition_ids=tuple(
                    row.transition_id for row in transitions
                ),
                accounting_transition_hashes=tuple(
                    row.transition_hash for row in transitions
                ),
                accounting_state_hash=accounting_state_hash,
                cancel_state=None if cancellation is None else cancellation.state.value,
                cancel_hash=None if cancellation is None else cancellation.record_hash,
                reconciliation_state=None
                if reconciliation is None
                else reconciliation.outcome.value,
                reconciliation_hash=None
                if reconciliation is None
                else reconciliation.record_hash,
                lifecycle_hashes=lifecycle_hashes,
            )

    async def record_audit(
        self, record: ExecutionRecoveryAuditRecord
    ) -> ExecutionRecoveryAuditRecord:
        async with self._session() as session:
            lock_key = int.from_bytes(
                record.recovery_plan_id.bytes[:8], byteorder="big", signed=True
            )
            await session.scalar(select(func.pg_advisory_xact_lock(lock_key)))
            existing = await session.scalar(
                select(ExecutionRecoveryAuditRecordORM).where(
                    ExecutionRecoveryAuditRecordORM.recovery_plan_id
                    == record.recovery_plan_id,
                    ExecutionRecoveryAuditRecordORM.issue == record.issue,
                    ExecutionRecoveryAuditRecordORM.action == record.action.value,
                )
            )
            if existing is not None:
                persisted = ExecutionRecoveryAuditRecord.model_validate(
                    existing.audit_payload
                )
                if (
                    persisted.result != record.result
                    or persisted.affected_identities != record.affected_identities
                ):
                    raise RepositoryError("Recovery audit identity conflict.")
                return persisted
            session.add(
                ExecutionRecoveryAuditRecordORM(
                    recovery_audit_id=record.recovery_audit_id,
                    recovery_plan_id=record.recovery_plan_id,
                    chain_identity=record.chain_identity,
                    issue=record.issue,
                    action=record.action.value,
                    result=record.result,
                    affected_identities=list(record.affected_identities),
                    timestamp=record.timestamp,
                    audit_hash=record.audit_hash,
                    audit_payload=record.model_dump(mode="json"),
                )
            )
            await session.flush()
            return record

    @staticmethod
    async def _resolve_authorization_id(
        session: AsyncSession, lookup: ExecutionRecoveryLookup
    ) -> UUID:
        if lookup.authorization_id is not None:
            return lookup.authorization_id
        attempt: ExecutionAttemptORM | None = None
        if lookup.execution_attempt_id is not None:
            attempt = await session.get(
                ExecutionAttemptORM, lookup.execution_attempt_id
            )
        elif lookup.execution_request_id is not None:
            attempt = await session.scalar(
                select(ExecutionAttemptORM).where(
                    ExecutionAttemptORM.execution_request_id
                    == lookup.execution_request_id
                )
            )
        else:
            link: ExecutionOrderLinkORM | None = None
            if lookup.order_id is not None:
                link = await session.scalar(
                    select(ExecutionOrderLinkORM).where(
                        ExecutionOrderLinkORM.order_id == lookup.order_id
                    )
                )
            elif lookup.client_order_id is not None:
                submission = await session.scalar(
                    select(OrderSubmissionRecordORM).where(
                        OrderSubmissionRecordORM.client_order_id
                        == lookup.client_order_id
                    )
                )
                if submission is not None:
                    link = await session.scalar(
                        select(ExecutionOrderLinkORM).where(
                            ExecutionOrderLinkORM.order_id == submission.order_id
                        )
                    )
            if link is not None:
                return link.authorization_id
        if attempt is None:
            raise RepositoryError("Execution recovery identity was not found.")
        return attempt.authorization_id

    @staticmethod
    async def _fills(
        session: AsyncSession, order_id: UUID | None
    ) -> tuple[BrokerFillEvent, ...]:
        if order_id is None:
            return ()
        rows = (
            await session.scalars(
                select(BrokerFillEventORM)
                .where(BrokerFillEventORM.order_id == order_id)
                .order_by(
                    BrokerFillEventORM.fill_timestamp, BrokerFillEventORM.fill_event_id
                )
            )
        ).all()
        values = tuple(
            BrokerFillEvent.model_validate(row.event_payload) for row in rows
        )
        if any(
            row.event_hash != value.event_hash
            for row, value in zip(rows, values, strict=True)
        ):
            raise RepositoryError("Fill integrity differs.")
        return values

    @staticmethod
    async def _trade_links(
        session: AsyncSession, order_id: UUID | None
    ) -> tuple[TradeExecutionLink, ...]:
        if order_id is None:
            return ()
        rows = (
            await session.scalars(
                select(TradeExecutionLinkORM)
                .where(TradeExecutionLinkORM.order_id == order_id)
                .order_by(
                    TradeExecutionLinkORM.created_at, TradeExecutionLinkORM.link_id
                )
            )
        ).all()
        values = tuple(
            TradeExecutionLink.model_validate(row.link_payload) for row in rows
        )
        if any(
            row.link_hash != value.link_hash
            for row, value in zip(rows, values, strict=True)
        ):
            raise RepositoryError("Trade execution link integrity differs.")
        return values

    @staticmethod
    async def _trades(
        session: AsyncSession, trade_ids: tuple[UUID, ...]
    ) -> tuple[Trade, ...]:
        values: list[Trade] = []
        for trade_id in trade_ids:
            row = await session.get(TradeORM, trade_id)
            if row is None:
                raise RepositoryError("Trade execution link is orphaned.")
            values.append(trade_to_domain(row))
        return tuple(values)

    @staticmethod
    async def _transitions(
        session: AsyncSession, trade_ids: tuple[UUID, ...]
    ) -> tuple[PortfolioAccountingTransitionORM, ...]:
        if not trade_ids:
            return ()
        rows = (
            await session.scalars(
                select(PortfolioAccountingTransitionORM)
                .where(PortfolioAccountingTransitionORM.trade_id.in_(trade_ids))
                .order_by(PortfolioAccountingTransitionORM.sequence)
            )
        ).all()
        for row in rows:
            transition = PortfolioTradeTransition.model_validate(row.transition_payload)
            if transition.transition_hash != row.transition_hash:
                raise RepositoryError(
                    "Portfolio accounting transition integrity differs."
                )
        return tuple(rows)

    @staticmethod
    async def _accounting_state_hash(
        session: AsyncSession,
        transitions: tuple[PortfolioAccountingTransitionORM, ...],
    ) -> str | None:
        if not transitions:
            return None
        row = await session.get(
            PortfolioAccountingStateORM, transitions[-1].resulting_state_id
        )
        if row is None:
            raise RepositoryError("Accounting transition result is orphaned.")
        state = PortfolioAccountingState.model_validate(row.state_payload)
        if state.state_hash != row.state_hash:
            raise RepositoryError("Portfolio accounting state integrity differs.")
        return state.state_hash

    @staticmethod
    async def _cancellation(
        session: AsyncSession, order_id: UUID | None
    ) -> tuple[OrderCancelRecord | None, BrokerOrderReconciliationRecord | None]:
        if order_id is None:
            return None, None
        row = await session.scalar(
            select(OrderCancelRecordORM).where(
                OrderCancelRecordORM.order_id == order_id
            )
        )
        if row is None:
            return None, None
        cancellation = OrderCancelRecord.model_validate(row.record_payload)
        if cancellation.record_hash != row.record_hash:
            raise RepositoryError("Cancellation integrity differs.")
        reconciliation_row = await session.scalar(
            select(BrokerOrderReconciliationRecordORM)
            .where(BrokerOrderReconciliationRecordORM.order_id == order_id)
            .order_by(BrokerOrderReconciliationRecordORM.sequence.desc())
            .limit(1)
        )
        reconciliation = (
            None
            if reconciliation_row is None
            else BrokerOrderReconciliationRecord.model_validate(
                reconciliation_row.record_payload
            )
        )
        if (
            reconciliation is not None
            and reconciliation_row is not None
            and reconciliation.record_hash != reconciliation_row.record_hash
        ):
            raise RepositoryError("Reconciliation integrity differs.")
        return cancellation, reconciliation

    @staticmethod
    async def _lifecycle_hashes(
        session: AsyncSession, order_id: UUID | None
    ) -> tuple[str, ...]:
        if order_id is None:
            return ()
        rows = (
            await session.scalars(
                select(OrderLifecycleEventORM)
                .where(OrderLifecycleEventORM.order_id == order_id)
                .order_by(OrderLifecycleEventORM.sequence)
            )
        ).all()
        return tuple(row.event_hash for row in rows)
