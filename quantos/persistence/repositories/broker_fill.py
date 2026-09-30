"""Atomic fill, Trade, Order lifecycle, and portfolio-accounting UoW."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import cast
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from quantos.core.enums import OrderStatus
from quantos.core.models import Trade
from quantos.db.session import session_scope
from quantos.execution.broker_fill import (
    BrokerFillEvent,
    BrokerFillPolicy,
    FillErrorCode,
    FillExecutionAuditRecord,
    FillIdentityPolicy,
    FillProcessingError,
    FillProcessingRecord,
    FillProcessingResult,
    FillTradeIntegrityChecker,
    TradeExecutionLink,
    create_audit,
    create_processing_record,
    create_trade,
    create_trade_link,
)
from quantos.execution.broker_submission import (
    BrokerOrderLink,
    BrokerSubmissionRequest,
    OrderSubmissionBundle,
    OrderSubmissionRecord,
    SubmissionState,
)
from quantos.execution.order_lifecycle import (
    OrderLifecycleCommand,
    OrderLifecycleError,
    OrderLifecycleErrorCode,
)
from quantos.execution.order_service import OrderLifecycleService
from quantos.persistence.exceptions import RepositoryError
from quantos.persistence.mappers.core import trade_to_domain, trade_to_orm
from quantos.persistence.models import TradeORM
from quantos.persistence.models.broker_fill import (
    BrokerFillEventORM,
    FillExecutionAuditRecordORM,
    FillProcessingRecordORM,
    TradeExecutionLinkORM,
)
from quantos.persistence.models.broker_submission import (
    BrokerOrderLinkORM,
    OrderSubmissionRecordORM,
)
from quantos.persistence.repositories.order_lifecycle import (
    SQLAlchemyOrderLifecycleRepository,
)
from quantos.persistence.repositories.portfolio_recovery import (
    SQLAlchemyPortfolioAccountingStateRepository,
)
from quantos.portfolio.accounting_engine import PortfolioAccountingEngine
from quantos.portfolio.accounting_models import (
    AccountingInstrumentIdentity,
    PortfolioAccountingState,
    TradeAccountingContext,
    TradeAccountingPolicy,
)

ZERO = Decimal("0")


class SQLAlchemyFillTradeRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._orders = SQLAlchemyOrderLifecycleRepository(session_factory)
        self._order_service = OrderLifecycleService(self._orders)
        self._accounting = SQLAlchemyPortfolioAccountingStateRepository(session_factory)
        self._engine = PortfolioAccountingEngine()
        self._integrity = FillTradeIntegrityChecker()

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        try:
            async with session_scope(self._session_factory) as session:
                yield session
        except (FillProcessingError, OrderLifecycleError, RepositoryError):
            raise
        except (IntegrityError, SQLAlchemyError, ValidationError, ValueError):
            raise FillProcessingError(FillErrorCode.FILL_PROCESSING_FAILED) from None

    async def process(
        self,
        *,
        fill: BrokerFillEvent,
        fill_policy: BrokerFillPolicy,
        identity_policy: FillIdentityPolicy,
        prior_state: PortfolioAccountingState,
        instrument: AccountingInstrumentIdentity,
        accounting_policy: TradeAccountingPolicy,
    ) -> FillProcessingResult:
        self._validate_policy(fill, fill_policy, identity_policy)
        async with self._session() as session:
            existing = await self._fill_by_identity(session, fill.fill_identity_hash)
            if existing is not None:
                persisted = BrokerFillEvent.model_validate(existing.event_payload)
                if (
                    persisted != fill
                    or existing.fill_identity_hash != persisted.fill_identity_hash
                    or existing.event_hash != persisted.event_hash
                    or existing.order_id != persisted.order_id
                ):
                    raise FillProcessingError(FillErrorCode.FILL_IDENTITY_CONFLICT)
                processing = await session.scalar(
                    select(FillProcessingRecordORM).where(
                        FillProcessingRecordORM.fill_event_id == fill.fill_event_id
                    )
                )
                if processing is None:
                    raise FillProcessingError(FillErrorCode.FILL_PROCESSING_FAILED)
                return await self._load_result(session, processing)

            submission = await self._submission(session, fill)
            link_row = await self._orders._required_link_by_order(
                session, fill.order_id
            )
            order_bundle = await self._orders._load_bundle(session, link_row)
            order = order_bundle.current_order
            self._validate_order(
                fill, order.status, order.symbol, order.side.value, submission
            )
            await self._validate_ordering(session, fill)
            cumulative = order.filled_quantity + fill.fill_quantity
            if cumulative > order.quantity:
                raise OrderLifecycleError(OrderLifecycleErrorCode.ORDER_OVERFILL)
            target = (
                OrderStatus.FILLED
                if cumulative == order.quantity
                else OrderStatus.PARTIALLY_FILLED
            )
            trade = create_trade(fill=fill, order=order)
            context = TradeAccountingContext.create(
                trade_id=trade.trade_id, instrument=instrument
            )
            try:
                application = self._engine.apply_trade(
                    prior_state=prior_state,
                    trade=trade,
                    context=context,
                    policy=accounting_policy,
                )
            except Exception as error:
                raise FillProcessingError(
                    FillErrorCode.PORTFOLIO_ACCOUNTING_AUTHORITY_MISMATCH
                ) from error
            lifecycle_identity = f"broker-fill:{fill.fill_identity_hash}"
            command = OrderLifecycleCommand.create(
                event_identity=lifecycle_identity,
                order_id=order.order_id,
                execution_attempt_id=submission.request.execution_attempt_id,
                target_status=target,
                cumulative_filled_quantity=cumulative,
                effective_at=fill.fill_timestamp,
                reason_code=f"BROKER_FILL:{fill.event_hash}",
            )
            session.add(self._fill_row(fill))
            await session.flush()
            await self._after_fill_persisted(session, fill)
            session.add(trade_to_orm(trade))
            await session.flush()
            await self._after_trade_created(session, trade)
            trade_link = create_trade_link(
                fill=fill, trade=trade, submission=submission
            )
            session.add(self._link_row(trade_link))
            await session.flush()
            await self._after_trade_linked(session, trade_link)
            lifecycle = await self._order_service.transition_in_session(
                session, command
            )
            await self._after_lifecycle(session, fill)
            await self._accounting.persist_transition_in_session(
                session=session,
                prior_state=prior_state,
                application=application,
                trade=trade,
                context=context,
                policy=accounting_policy,
            )
            await self._after_accounting(session, fill)
            record = create_processing_record(
                fill=fill,
                trade=trade,
                application=application,
                lifecycle_event_identity=lifecycle_identity,
                at=fill.received_at,
            )
            audit = create_audit(fill=fill, submission=submission, record=record)
            result = FillProcessingResult(
                fill=fill,
                trade=trade,
                link=trade_link,
                accounting=application,
                record=record,
                audit=audit,
            )
            session.add(self._record_row(record, result))
            session.add(self._audit_row(fill, audit))
            await session.flush()
            self._integrity.validate(result, order=lifecycle.current_order)
            await self._validate_sums(
                session, fill.order_id, lifecycle.current_order.filled_quantity
            )
            return result

    async def load_by_fill_identity(
        self, fill_identity_hash: str
    ) -> FillProcessingResult | None:
        async with self._session() as session:
            row = await session.scalar(
                select(FillProcessingRecordORM).where(
                    FillProcessingRecordORM.fill_identity_hash == fill_identity_hash
                )
            )
            return None if row is None else await self._load_result(session, row)

    @staticmethod
    async def _load_result(
        session: AsyncSession, row: FillProcessingRecordORM
    ) -> FillProcessingResult:
        result = FillProcessingResult.model_validate(row.result_payload)
        trade_row = await session.get(TradeORM, result.trade.trade_id)
        link_row = await session.scalar(
            select(TradeExecutionLinkORM).where(
                TradeExecutionLinkORM.fill_event_id == result.fill.fill_event_id
            )
        )
        audit_row = await session.get(
            FillExecutionAuditRecordORM, result.audit.audit_id
        )
        if (
            trade_row is None
            or trade_to_domain(trade_row) != result.trade
            or link_row is None
            or TradeExecutionLink.model_validate(link_row.link_payload) != result.link
            or audit_row is None
            or FillExecutionAuditRecord.model_validate(audit_row.audit_payload)
            != result.audit
            or row.record_hash != result.record.record_hash
            or row.result_hash != result.record.result_hash
            or row.state != result.record.state.value
        ):
            raise FillProcessingError(FillErrorCode.TRADE_FILL_LINK_DIVERGENCE)
        return result

    @staticmethod
    def _validate_policy(
        fill: BrokerFillEvent, policy: BrokerFillPolicy, identity: FillIdentityPolicy
    ) -> None:
        if policy.adapter_identity_hash != fill.adapter_identity_hash:
            raise FillProcessingError(FillErrorCode.ADAPTER_AUTHORITY_MISMATCH)
        if (
            policy.fill_identity_policy_hash != identity.identity_policy_hash
            or identity.fallback_authority != "NONE_FAIL_CLOSED"
        ):
            raise FillProcessingError(FillErrorCode.FILL_IDENTITY_INSUFFICIENT)

    @staticmethod
    def _validate_order(
        fill: BrokerFillEvent,
        status: OrderStatus,
        symbol: str,
        side: str,
        submission: OrderSubmissionBundle,
    ) -> None:
        if (
            submission.record.state is not SubmissionState.SUBMITTED
            or submission.broker_link is None
        ):
            raise FillProcessingError(FillErrorCode.FILL_ORDER_MISMATCH)
        if (
            fill.client_order_id != submission.record.client_order_id
            or fill.broker_order_id != submission.broker_link.broker_order_id
        ):
            raise FillProcessingError(FillErrorCode.FILL_ORDER_MISMATCH)
        if fill.symbol != symbol:
            raise FillProcessingError(FillErrorCode.FILL_SYMBOL_MISMATCH)
        if fill.side.value != side:
            raise FillProcessingError(FillErrorCode.FILL_SIDE_MISMATCH)
        if status is OrderStatus.CANCELLED:
            raise FillProcessingError(FillErrorCode.CANCEL_FILL_RACE_POLICY_UNRESOLVED)
        if status in {OrderStatus.FILLED, OrderStatus.REJECTED}:
            raise FillProcessingError(FillErrorCode.FILL_AFTER_TERMINAL_ORDER)
        if status not in {
            OrderStatus.SUBMITTED,
            OrderStatus.ACCEPTED,
            OrderStatus.PARTIALLY_FILLED,
        }:
            raise FillProcessingError(FillErrorCode.FILL_ORDER_MISMATCH)

    async def _validate_ordering(
        self, session: AsyncSession, fill: BrokerFillEvent
    ) -> None:
        latest = await session.scalar(
            select(BrokerFillEventORM)
            .where(BrokerFillEventORM.order_id == fill.order_id)
            .order_by(
                BrokerFillEventORM.fill_timestamp.desc(),
                BrokerFillEventORM.broker_sequence.desc().nullslast(),
            )
            .limit(1)
        )
        if latest is None:
            return
        if fill.fill_timestamp < latest.fill_timestamp:
            raise FillProcessingError(FillErrorCode.FILL_RESEQUENCING_REQUIRED)
        if (
            fill.broker_sequence is not None
            and latest.broker_sequence is not None
            and fill.broker_sequence <= latest.broker_sequence
        ):
            raise FillProcessingError(FillErrorCode.FILL_ORDERING_AMBIGUOUS)

    async def _submission(
        self, session: AsyncSession, fill: BrokerFillEvent
    ) -> OrderSubmissionBundle:
        row = await session.scalar(
            select(OrderSubmissionRecordORM)
            .where(OrderSubmissionRecordORM.order_id == fill.order_id)
            .with_for_update()
        )
        link_row = await session.scalar(
            select(BrokerOrderLinkORM).where(
                BrokerOrderLinkORM.order_id == fill.order_id
            )
        )
        if row is None or link_row is None:
            raise FillProcessingError(FillErrorCode.FILL_ORDER_MISMATCH)
        return OrderSubmissionBundle(
            request=BrokerSubmissionRequest.model_validate(row.request_payload),
            record=OrderSubmissionRecord.model_validate(row.record_payload),
            events=(),
            broker_link=BrokerOrderLink.model_validate(link_row.link_payload),
        )

    @staticmethod
    async def _fill_by_identity(
        session: AsyncSession, identity: str
    ) -> BrokerFillEventORM | None:
        value = await session.scalar(
            select(BrokerFillEventORM).where(
                BrokerFillEventORM.fill_identity_hash == identity
            )
        )
        return value

    @staticmethod
    async def _validate_sums(
        session: AsyncSession, order_id: UUID, filled: Decimal
    ) -> None:
        trade_qty = await session.scalar(
            select(func.coalesce(func.sum(TradeORM.quantity), ZERO)).where(
                TradeORM.order_id == order_id
            )
        )
        fill_qty = await session.scalar(
            select(
                func.coalesce(func.sum(BrokerFillEventORM.fill_quantity), ZERO)
            ).where(BrokerFillEventORM.order_id == order_id)
        )
        trade_commission = await session.scalar(
            select(func.coalesce(func.sum(TradeORM.commission), ZERO)).where(
                TradeORM.order_id == order_id
            )
        )
        fill_commission = await session.scalar(
            select(func.coalesce(func.sum(BrokerFillEventORM.commission), ZERO)).where(
                BrokerFillEventORM.order_id == order_id
            )
        )
        if trade_qty != filled or fill_qty != filled:
            raise FillProcessingError(FillErrorCode.ORDER_FILL_REPLAY_DIVERGENCE)
        if trade_commission != fill_commission:
            raise FillProcessingError(FillErrorCode.TRADE_FILL_LINK_DIVERGENCE)

    @staticmethod
    def _fill_row(fill: BrokerFillEvent) -> BrokerFillEventORM:
        return BrokerFillEventORM(
            fill_event_id=fill.fill_event_id,
            fill_identity_hash=fill.fill_identity_hash,
            adapter_identity_hash=fill.adapter_identity_hash,
            client_order_id=fill.client_order_id,
            broker_order_id=fill.broker_order_id,
            broker_fill_id=fill.broker_fill_id,
            order_id=fill.order_id,
            symbol=fill.symbol,
            side=fill.side.value,
            fill_quantity=fill.fill_quantity,
            fill_price=fill.fill_price,
            commission=fill.commission,
            fill_timestamp=fill.fill_timestamp,
            received_at=fill.received_at,
            broker_sequence=fill.broker_sequence,
            event_hash=fill.event_hash,
            event_payload=_json(fill),
        )

    @staticmethod
    def _link_row(link: TradeExecutionLink) -> TradeExecutionLinkORM:
        return TradeExecutionLinkORM(
            link_id=link.link_id,
            trade_id=link.trade_id,
            fill_event_id=link.fill_event_id,
            fill_identity_hash=link.fill_identity_hash,
            broker_fill_id=link.broker_fill_id,
            broker_order_id=link.broker_order_id,
            client_order_id=link.client_order_id,
            order_id=link.order_id,
            execution_attempt_id=link.execution_attempt_id,
            execution_request_id=link.execution_request_id,
            authorization_id=link.authorization_id,
            link_hash=link.link_hash,
            link_payload=_json(link),
        )

    @staticmethod
    def _record_row(
        record: FillProcessingRecord, result: FillProcessingResult
    ) -> FillProcessingRecordORM:
        return FillProcessingRecordORM(
            processing_record_id=record.processing_record_id,
            fill_event_id=record.fill_event_id,
            fill_identity_hash=record.fill_identity_hash,
            trade_id=record.trade_id,
            state=record.state.value,
            lifecycle_event_identity=record.lifecycle_event_identity,
            accounting_transition_id=record.accounting_transition_id,
            accounting_transition_hash=record.accounting_transition_hash,
            result_hash=record.result_hash,
            created_at=record.created_at,
            updated_at=record.updated_at,
            record_hash=record.record_hash,
            record_payload=_json(record),
            result_payload=_json(result),
        )

    @staticmethod
    def _audit_row(
        fill: BrokerFillEvent, audit: FillExecutionAuditRecord
    ) -> FillExecutionAuditRecordORM:
        return FillExecutionAuditRecordORM(
            audit_id=audit.audit_id,
            fill_event_id=fill.fill_event_id,
            trade_id=audit.trade_id,
            fill_identity_hash=audit.fill_identity_hash,
            adapter_identity_hash=audit.adapter_identity_hash,
            order_id=audit.order_id,
            submission_record_id=audit.submission_record_id,
            lifecycle_event_identity=audit.lifecycle_event_identity,
            accounting_transition_id=audit.accounting_transition_id,
            processing_result_hash=audit.processing_result_hash,
            audit_hash=audit.audit_hash,
            audit_payload=_json(audit),
        )

    async def _after_fill_persisted(
        self, session: AsyncSession, fill: BrokerFillEvent
    ) -> None:
        pass

    async def _after_trade_created(self, session: AsyncSession, trade: Trade) -> None:
        pass

    async def _after_trade_linked(
        self, session: AsyncSession, link: TradeExecutionLink
    ) -> None:
        pass

    async def _after_lifecycle(
        self, session: AsyncSession, fill: BrokerFillEvent
    ) -> None:
        pass

    async def _after_accounting(
        self, session: AsyncSession, fill: BrokerFillEvent
    ) -> None:
        pass


def _json(value: BaseModel) -> dict[str, object]:
    return cast(dict[str, object], json.loads(value.model_dump_json()))
