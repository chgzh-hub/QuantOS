"""M5-04 durable market-session, orderbook, halt, close, and restart tests."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import delete

from quantos.config import Settings
from quantos.db import create_database_resources
from quantos.execution.broker_fill import BrokerFillEvent
from quantos.execution.paper_market_session import (
    PaperMarketSessionError,
    PaperMarketSessionErrorCode,
    PaperMarketSessionEventType,
    PaperMarketSessionStatus,
    PaperOrderTimeInForce,
)
from quantos.execution.paper_market_session_service import (
    PaperMarketSessionCloseService,
    PaperMarketSessionService,
    PaperOrderBookService,
)
from quantos.execution.paper_venue import (
    DurablePaperVenueOrderStatus,
    PaperVenueFill,
    PaperVenueOrder,
)
from quantos.persistence.models.paper_market_session import (
    PaperMarketSessionEventORM,
    PaperMarketSessionORM,
)
from quantos.persistence.models.paper_venue import (
    PaperVenueEventORM,
    PaperVenueFillORM,
    PaperVenueOrderORM,
    PaperVenueSessionORM,
)
from quantos.persistence.repositories.paper_market_session import (
    SQLAlchemyPaperMarketSessionRepository,
)
from quantos.persistence.repositories.paper_venue import (
    SQLAlchemyPaperVenueRepository,
)
from tests.unit.execution.test_m5_paper_execution_models import NOW, _evaluate, _stack
from tests.unit.execution.test_m5_paper_market_session import _order, _policy
from tests.unit.execution.test_m5_paper_venue import _session as _venue_session


async def _clear(factory: object) -> None:
    typed = factory
    async with typed() as session:  # type: ignore[operator]
        for model in (
            PaperMarketSessionEventORM,
            PaperMarketSessionORM,
            PaperVenueEventORM,
            PaperVenueFillORM,
            PaperVenueOrderORM,
            PaperVenueSessionORM,
        ):
            await session.execute(delete(model))
        await session.commit()


def test_market_session_restart_priority_matching_halt_and_close_tif(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        await _clear(resources.session_factory)
        try:
            venue_repository = SQLAlchemyPaperVenueRepository(resources.session_factory)
            market_repository = SQLAlchemyPaperMarketSessionRepository(
                resources.session_factory
            )
            venue_session = await venue_repository.open_session(_venue_session())
            policy = _policy()
            stack = _stack()
            session_service = PaperMarketSessionService(
                repository=market_repository,
                venue_repository=venue_repository,
            )
            market_session = await session_service.create_pre_open(
                venue_session_id=venue_session.session_id,
                instrument_id="synthetic:AAA:XNAS",
                symbol="AAA",
                exchange="XNAS",
                session_date=NOW.date(),
                opened_at=NOW,
                scheduled_close_at=NOW + timedelta(hours=8),
                policy=policy,
                market_authority_hash=stack.authority.authority_hash,
            )
            assert (
                await session_service.create_pre_open(
                    venue_session_id=venue_session.session_id,
                    instrument_id="synthetic:AAA:XNAS",
                    symbol="AAA",
                    exchange="XNAS",
                    session_date=NOW.date(),
                    opened_at=NOW,
                    scheduled_close_at=NOW + timedelta(hours=8),
                    policy=policy,
                    market_authority_hash=stack.authority.authority_hash,
                )
                == market_session
            )

            day_order = await venue_repository.submit_order(
                _order("day-high", side=stack.request.side, limit_price=Decimal("101"))
            )
            gtc_order = await venue_repository.submit_order(
                _order("gtc-low", side=stack.request.side, limit_price=Decimal("99"))
            )
            book_service = PaperOrderBookService(
                repository=market_repository,
                venue_repository=venue_repository,
            )
            day_binding = await book_service.bind_order(
                market_session_id=market_session.market_session_id,
                order=day_order,
                time_in_force=PaperOrderTimeInForce.DAY,
                policy=policy,
            )
            assert (
                await book_service.bind_order(
                    market_session_id=market_session.market_session_id,
                    order=day_order,
                    time_in_force=PaperOrderTimeInForce.DAY,
                    policy=policy,
                )
                == day_binding
            )
            await book_service.bind_order(
                market_session_id=market_session.market_session_id,
                order=gtc_order,
                time_in_force=PaperOrderTimeInForce.GTC,
                policy=policy,
            )
            opened = await session_service.transition(
                market_session.market_session_id,
                new_status=PaperMarketSessionStatus.OPEN,
                reason_code="INTEGRATION_OPEN",
                effective_at=NOW + timedelta(seconds=1),
            )
            assert (
                await session_service.transition(
                    market_session.market_session_id,
                    new_status=PaperMarketSessionStatus.OPEN,
                    reason_code="ACK_LOSS_RETRY",
                    effective_at=NOW + timedelta(seconds=1),
                )
                == opened
            )
            assert (
                await session_service.create_pre_open(
                    venue_session_id=venue_session.session_id,
                    instrument_id="synthetic:AAA:XNAS",
                    symbol="AAA",
                    exchange="XNAS",
                    session_date=NOW.date(),
                    opened_at=NOW,
                    scheduled_close_at=NOW + timedelta(hours=8),
                    policy=policy,
                    market_authority_hash=stack.authority.authority_hash,
                )
                == opened
            )
            book = await book_service.reconstruct(market_session.market_session_id)
            assert tuple(item.venue_order_id for item in book.buy_orders) == (
                day_order.venue_order_id,
                gtc_order.venue_order_id,
            )
            evaluation = await book_service.evaluate(
                market_session_id=market_session.market_session_id,
                context=stack.contexts[0],
                model_set_hash=stack.model_set.model_set_hash,
                evaluated_at=NOW + timedelta(seconds=2),
            )
            assert (
                await book_service.evaluate(
                    market_session_id=market_session.market_session_id,
                    context=stack.contexts[0],
                    model_set_hash=stack.model_set.model_set_hash,
                    evaluated_at=NOW + timedelta(seconds=2),
                )
                == evaluation
            )
            conflicting_context = stack.contexts[0].model_copy(
                update={"context_hash": "f" * 64}
            )
            with pytest.raises(PaperMarketSessionError) as caught:
                await book_service.evaluate(
                    market_session_id=market_session.market_session_id,
                    context=conflicting_context,
                    model_set_hash=stack.model_set.model_set_hash,
                    evaluated_at=NOW + timedelta(seconds=2),
                )
            assert caught.value.code is (
                PaperMarketSessionErrorCode.PAPER_MATCHING_CONTEXT_CONFLICT
            )
            halted = await session_service.transition(
                market_session.market_session_id,
                new_status=PaperMarketSessionStatus.HALTED,
                reason_code="INTEGRATION_HALT",
                effective_at=NOW + timedelta(seconds=3),
            )
            halted_book = await book_service.reconstruct(
                market_session.market_session_id
            )
            assert halted_book.ordered_candidates
            assert PaperMarketSessionService.cancellation_allowed(
                market_session=halted, policy=policy
            )
            halted_context = _stack(
                fractions=(Decimal("0.5"), Decimal("0.5"))
            ).contexts[1]
            with pytest.raises(PaperMarketSessionError) as caught:
                await book_service.evaluate(
                    market_session_id=market_session.market_session_id,
                    context=halted_context,
                    model_set_hash=stack.model_set.model_set_hash,
                    evaluated_at=NOW + timedelta(seconds=4),
                )
            assert caught.value.code is (
                PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_NOT_OPEN
            )
            resumed = await session_service.transition(
                market_session.market_session_id,
                new_status=PaperMarketSessionStatus.OPEN,
                reason_code="INTEGRATION_RESUME",
                effective_at=NOW + timedelta(seconds=5),
            )
            assert resumed.status is PaperMarketSessionStatus.OPEN
            outcome = _evaluate(stack)
            fill_event = BrokerFillEvent.create(
                adapter=stack.adapter,
                client_order_id=day_order.client_order_id,
                broker_order_id=day_order.venue_order_id,
                broker_fill_id="m5-04-partial-day-fill",
                order_id=day_order.local_order_id,
                symbol=day_order.symbol,
                side=day_order.side,
                fill_quantity=Decimal("3"),
                fill_price=Decimal("100"),
                commission=Decimal("0.25"),
                fill_timestamp=NOW + timedelta(seconds=6),
                received_at=NOW + timedelta(seconds=6),
                broker_sequence=1,
            )
            durable_fill = PaperVenueFill.create(
                session=venue_session,
                order=day_order,
                fill=fill_event,
                provenance=outcome.provenance,
            )
            await venue_repository.append_fill(durable_fill)

            restarted_market_repository = SQLAlchemyPaperMarketSessionRepository(
                resources.session_factory
            )
            restarted_venue_repository = SQLAlchemyPaperVenueRepository(
                resources.session_factory
            )
            restarted_book_service = PaperOrderBookService(
                repository=restarted_market_repository,
                venue_repository=restarted_venue_repository,
            )
            assert (
                await restarted_book_service.reconstruct(
                    market_session.market_session_id
                )
            ).orderbook_hash == (
                await book_service.reconstruct(market_session.market_session_id)
            ).orderbook_hash

            close_service = PaperMarketSessionCloseService(
                repository=restarted_market_repository,
                venue_repository=restarted_venue_repository,
            )
            closed = await close_service.close(
                market_session.market_session_id,
                policy=policy,
                effective_at=NOW + timedelta(hours=8),
            )
            assert closed.status is PaperMarketSessionStatus.CLOSED
            first_close_snapshot = await restarted_market_repository.snapshot(
                market_session.market_session_id
            )
            assert (
                await close_service.close(
                    market_session.market_session_id,
                    policy=policy,
                    effective_at=NOW + timedelta(hours=8),
                )
                == closed
            )
            second_close_snapshot = await restarted_market_repository.snapshot(
                market_session.market_session_id
            )
            assert len(second_close_snapshot.events) == len(first_close_snapshot.events)
            final_venue = await restarted_venue_repository.snapshot(
                venue_session.session_id
            )
            final_orders = {item.venue_order_id: item for item in final_venue.orders}
            assert final_orders[day_order.venue_order_id].status is (
                DurablePaperVenueOrderStatus.EXPIRED
            )
            assert final_orders[day_order.venue_order_id].filled_quantity == Decimal(
                "3"
            )
            assert final_orders[gtc_order.venue_order_id].status is (
                DurablePaperVenueOrderStatus.OPEN
            )
            assert not (
                await restarted_book_service.reconstruct(
                    market_session.market_session_id
                )
            ).ordered_candidates
            assert any(
                event.event_type
                is PaperMarketSessionEventType.GTC_CARRY_FORWARD_PENDING
                for event in second_close_snapshot.events
            )
        finally:
            await _clear(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_preopen_market_and_closed_submission_are_blocked(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        await _clear(resources.session_factory)
        try:
            venue_repository = SQLAlchemyPaperVenueRepository(resources.session_factory)
            market_repository = SQLAlchemyPaperMarketSessionRepository(
                resources.session_factory
            )
            venue_session = await venue_repository.open_session(_venue_session())
            stack = _stack()
            policy = _policy()
            session_service = PaperMarketSessionService(
                repository=market_repository, venue_repository=venue_repository
            )
            market_session = await session_service.create_pre_open(
                venue_session_id=venue_session.session_id,
                instrument_id="synthetic:AAA:XNAS",
                symbol="AAA",
                exchange="XNAS",
                session_date=NOW.date(),
                opened_at=NOW,
                scheduled_close_at=None,
                policy=policy,
                market_authority_hash=stack.authority.authority_hash,
            )
            market_order = PaperVenueOrder.accepted(
                session=venue_session,
                request=stack.request,
                venue_order_id="preopen-market",
                accepted_at=NOW,
            )
            book_service = PaperOrderBookService(
                repository=market_repository, venue_repository=venue_repository
            )
            with pytest.raises(PaperMarketSessionError) as caught:
                await book_service.bind_order(
                    market_session_id=market_session.market_session_id,
                    order=market_order,
                    time_in_force=PaperOrderTimeInForce.DAY,
                    policy=policy,
                )
            assert caught.value.code is (
                PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_PREOPEN_MARKET_BLOCKED
            )
            await session_service.transition(
                market_session.market_session_id,
                new_status=PaperMarketSessionStatus.CLOSED,
                reason_code="PREOPEN_CLOSE",
                effective_at=NOW + timedelta(seconds=1),
            )
            limit_order = _order("closed-limit", side=stack.request.side)
            with pytest.raises(PaperMarketSessionError) as caught:
                await book_service.bind_order(
                    market_session_id=market_session.market_session_id,
                    order=limit_order,
                    time_in_force=PaperOrderTimeInForce.DAY,
                    policy=policy,
                )
            assert caught.value.code is (
                PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_SUBMIT_BLOCKED
            )
        finally:
            await _clear(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())
