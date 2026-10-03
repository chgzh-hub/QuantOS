"""Application services for Paper market sessions and orderbook projections."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from quantos.core.enums import OrderType
from quantos.execution.paper_execution_models import PaperMarketContextV2
from quantos.execution.paper_market_session import (
    PaperMarketSession,
    PaperMarketSessionError,
    PaperMarketSessionErrorCode,
    PaperMarketSessionEventType,
    PaperMarketSessionIntegrityChecker,
    PaperMarketSessionStatus,
    PaperMatchingEvaluation,
    PaperOrderBook,
    PaperOrderBookIntegrityChecker,
    PaperOrderTimeInForce,
    PaperVenueLifecyclePolicy,
    PaperVenueOrderBinding,
)
from quantos.execution.paper_venue import (
    DurablePaperVenueOrderStatus,
    PaperVenueOrder,
    PaperVenueSessionStatus,
)
from quantos.persistence.repositories.paper_market_session import (
    SQLAlchemyPaperMarketSessionRepository,
)
from quantos.persistence.repositories.paper_venue import (
    SQLAlchemyPaperVenueRepository,
)


class PaperMarketSessionService:
    def __init__(
        self,
        *,
        repository: SQLAlchemyPaperMarketSessionRepository,
        venue_repository: SQLAlchemyPaperVenueRepository,
    ) -> None:
        self._repository = repository
        self._venue_repository = venue_repository

    async def create_pre_open(
        self,
        *,
        venue_session_id: UUID,
        instrument_id: str,
        symbol: str,
        exchange: str,
        session_date: date,
        opened_at: datetime,
        scheduled_close_at: datetime | None,
        policy: PaperVenueLifecyclePolicy,
        market_authority_hash: str,
    ) -> PaperMarketSession:
        venue_session = await self._venue_repository.get_session(venue_session_id)
        if (
            venue_session is None
            or venue_session.status is not PaperVenueSessionStatus.OPEN
            or venue_session.market_data_authority_hash != market_authority_hash
        ):
            raise PaperMarketSessionError(
                PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_AUTHORITY_MISMATCH
            )
        value = PaperMarketSession.create_pre_open(
            venue_session_id=venue_session_id,
            instrument_id=instrument_id,
            symbol=symbol,
            exchange=exchange,
            session_date=session_date,
            opened_at=opened_at,
            scheduled_close_at=scheduled_close_at,
            lifecycle_policy=policy,
            market_authority_hash=market_authority_hash,
        )
        return await self._repository.create(value)

    async def transition(
        self,
        market_session_id: UUID,
        *,
        new_status: PaperMarketSessionStatus,
        reason_code: str,
        effective_at: datetime,
    ) -> PaperMarketSession:
        return await self._repository.transition(
            market_session_id,
            new_status=new_status,
            reason_code=reason_code,
            effective_at=effective_at,
        )

    @staticmethod
    def cancellation_allowed(
        *,
        market_session: PaperMarketSession,
        policy: PaperVenueLifecyclePolicy,
    ) -> bool:
        if market_session.lifecycle_policy_hash != policy.lifecycle_policy_hash:
            raise PaperMarketSessionError(
                PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_AUTHORITY_MISMATCH
            )
        return market_session.status in {
            PaperMarketSessionStatus.PRE_OPEN,
            PaperMarketSessionStatus.OPEN,
        } or (
            market_session.status is PaperMarketSessionStatus.HALTED
            and policy.halted_cancel_allowed
        )


class PaperOrderBookService:
    def __init__(
        self,
        *,
        repository: SQLAlchemyPaperMarketSessionRepository,
        venue_repository: SQLAlchemyPaperVenueRepository,
    ) -> None:
        self._repository = repository
        self._venue_repository = venue_repository
        self._book_checker = PaperOrderBookIntegrityChecker()
        self._session_checker = PaperMarketSessionIntegrityChecker()

    async def bind_order(
        self,
        *,
        market_session_id: UUID,
        order: PaperVenueOrder,
        time_in_force: PaperOrderTimeInForce,
        policy: PaperVenueLifecyclePolicy,
    ) -> PaperVenueOrderBinding:
        if order.order_type is OrderType.MARKET:
            snapshot = await self._repository.snapshot(market_session_id)
            if snapshot.session.status is PaperMarketSessionStatus.PRE_OPEN:
                raise PaperMarketSessionError(
                    PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_PREOPEN_MARKET_BLOCKED
                )
        return await self._repository.bind_order(
            market_session_id=market_session_id,
            order=order,
            time_in_force=time_in_force,
            policy=policy,
        )

    async def reconstruct(self, market_session_id: UUID) -> PaperOrderBook:
        market_snapshot = await self._repository.snapshot(market_session_id)
        self._session_checker.validate(
            market_session=market_snapshot.session,
            events=market_snapshot.events,
        )
        venue_snapshot = await self._venue_repository.snapshot(
            market_snapshot.session.venue_session_id
        )
        return self._book_checker.validate(
            market_session=market_snapshot.session,
            venue_snapshot=venue_snapshot,
            events=market_snapshot.events,
        )

    async def evaluate(
        self,
        *,
        market_session_id: UUID,
        context: PaperMarketContextV2,
        model_set_hash: str,
        evaluated_at: datetime,
    ) -> PaperMatchingEvaluation:
        market_snapshot = await self._repository.snapshot(market_session_id)
        for event in market_snapshot.events:
            if event.event_type is not PaperMarketSessionEventType.MATCHING_EVALUATED:
                continue
            existing = PaperMatchingEvaluation.model_validate(event.payload)
            if existing.context_id == context.context_id:
                if existing.context_hash != context.context_hash:
                    raise PaperMarketSessionError(
                        PaperMarketSessionErrorCode.PAPER_MATCHING_CONTEXT_CONFLICT
                    )
                return existing
        book = await self.reconstruct(market_session_id)
        evaluation = PaperMatchingEvaluation.create(
            market_session=market_snapshot.session,
            context=context,
            orderbook=book,
            model_set_hash=model_set_hash,
            evaluation_sequence=context.sequence,
            evaluated_at=evaluated_at,
        )
        return await self._repository.record_evaluation(evaluation)


class PaperMarketSessionCloseService:
    """Idempotently applies explicit DAY/GTC handling at market-session close."""

    def __init__(
        self,
        *,
        repository: SQLAlchemyPaperMarketSessionRepository,
        venue_repository: SQLAlchemyPaperVenueRepository,
    ) -> None:
        self._repository = repository
        self._venue_repository = venue_repository

    async def close(
        self,
        market_session_id: UUID,
        *,
        policy: PaperVenueLifecyclePolicy,
        effective_at: datetime,
        reason_code: str = "EXPLICIT_ENGINEERING_SESSION_CLOSE",
    ) -> PaperMarketSession:
        before = await self._repository.snapshot(market_session_id)
        if before.session.lifecycle_policy_hash != policy.lifecycle_policy_hash:
            raise PaperMarketSessionError(
                PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_AUTHORITY_MISMATCH
            )
        closed = await self._repository.transition(
            market_session_id,
            new_status=PaperMarketSessionStatus.CLOSED,
            reason_code=reason_code,
            effective_at=effective_at,
        )
        current = await self._repository.snapshot(market_session_id)
        venue_snapshot = await self._venue_repository.snapshot(closed.venue_session_id)
        bindings = tuple(
            PaperVenueOrderBinding.model_validate(event.payload)
            for event in current.events
            if event.event_type is PaperMarketSessionEventType.ORDER_BOUND
        )
        order_by_id = {item.venue_order_id: item for item in venue_snapshot.orders}
        for binding in sorted(bindings, key=lambda item: item.priority_sequence):
            order = order_by_id.get(binding.venue_order_id)
            if order is None:
                raise PaperMarketSessionError(
                    PaperMarketSessionErrorCode.PAPER_ORDERBOOK_INTEGRITY_FAILURE
                )
            if binding.time_in_force is PaperOrderTimeInForce.DAY:
                if order.status in {
                    DurablePaperVenueOrderStatus.OPEN,
                    DurablePaperVenueOrderStatus.PARTIALLY_FILLED,
                }:
                    order = await self._venue_repository.expire_order(
                        session_id=closed.venue_session_id,
                        venue_order_id=order.venue_order_id,
                        expired_at=effective_at,
                    )
                if order.status is DurablePaperVenueOrderStatus.EXPIRED:
                    await self._repository.record_close_order_action(
                        market_session_id=market_session_id,
                        venue_order_id=order.venue_order_id,
                        event_type=PaperMarketSessionEventType.ORDER_EXPIRED,
                        reason_code="SESSION_EXPIRED",
                        effective_at=effective_at,
                        payload={
                            "venue_status": "expired",
                            "local_status_mapping": "cancelled",
                        },
                    )
            elif order.status in {
                DurablePaperVenueOrderStatus.OPEN,
                DurablePaperVenueOrderStatus.PARTIALLY_FILLED,
            }:
                await self._repository.record_close_order_action(
                    market_session_id=market_session_id,
                    venue_order_id=order.venue_order_id,
                    event_type=(PaperMarketSessionEventType.GTC_CARRY_FORWARD_PENDING),
                    reason_code="GTC_CARRY_FORWARD_FOUNDATION_ONLY",
                    effective_at=effective_at,
                    payload={"venue_status": order.status.value},
                )
        final_market = await self._repository.snapshot(market_session_id)
        final_venue = await self._venue_repository.snapshot(closed.venue_session_id)
        PaperMarketSessionIntegrityChecker().validate_close_completeness(
            market_session=final_market.session,
            events=final_market.events,
            venue_snapshot=final_venue,
        )
        return closed
