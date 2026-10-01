"""Atomic PostgreSQL integration for M4-04 fill to Trade processing."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from quantos.config import Settings
from quantos.core.enums import OrderStatus
from quantos.core.models import Trade
from quantos.db import create_database_resources
from quantos.execution.broker_fill import (
    BrokerFillEvent,
    BrokerFillPolicy,
    FillErrorCode,
    FillIdentityPolicy,
    FillProcessingError,
    TradeExecutionLink,
)
from quantos.execution.broker_submission import (
    BrokerSubmissionPolicy,
    OrderSubmissionBundle,
)
from quantos.execution.fake_broker import FakeBrokerAdapter, FakeBrokerMode
from quantos.execution.fill_service import FillIngestionService
from quantos.execution.order_lifecycle import OrderLifecycleBundle
from quantos.execution.submission_service import BrokerSubmissionService
from quantos.persistence.models import (
    BrokerOrderReconciliationRecordORM,
    OrderCancelAuditRecordORM,
    OrderCancelEventORM,
    OrderCancelRecordORM,
    PortfolioAccountingStateORM,
    PortfolioAccountingTransitionORM,
    TradeORM,
)
from quantos.persistence.models.broker_fill import (
    BrokerFillEventORM,
    FillExecutionAuditRecordORM,
    FillProcessingRecordORM,
    TradeExecutionLinkORM,
)
from quantos.persistence.models.broker_submission import (
    BrokerOrderLinkORM,
    OrderSubmissionEventORM,
    OrderSubmissionRecordORM,
)
from quantos.persistence.repositories.broker_fill import SQLAlchemyFillTradeRepository
from quantos.persistence.repositories.order_lifecycle import (
    SQLAlchemyOrderLifecycleRepository,
)
from quantos.persistence.repositories.portfolio_recovery import (
    SQLAlchemyPortfolioAccountingStateRepository,
)
from quantos.portfolio.accounting_models import (
    AccountingInstrumentIdentity,
    PortfolioAccountingState,
    TradeAccountingPolicy,
)
from quantos.risk.limit_synthetic import SYNTHETIC_LIMIT_NOW
from tests.integration.persistence.test_order_lifecycle import _clear, _create, _setup

PORTFOLIO_ID = UUID("90000000-0000-0000-0000-000000000004")


async def _clear_all(factory: object) -> None:
    typed = factory
    async with typed() as session:  # type: ignore[operator]
        for model in (
            OrderCancelAuditRecordORM,
            BrokerOrderReconciliationRecordORM,
            OrderCancelEventORM,
            OrderCancelRecordORM,
            FillExecutionAuditRecordORM,
            FillProcessingRecordORM,
            TradeExecutionLinkORM,
            BrokerFillEventORM,
            PortfolioAccountingTransitionORM,
            PortfolioAccountingStateORM,
            BrokerOrderLinkORM,
            OrderSubmissionEventORM,
            OrderSubmissionRecordORM,
        ):
            await session.execute(delete(model))
        await session.commit()
    await _clear(factory)


async def _foundation(settings: Settings):  # type: ignore[no-untyped-def]
    resources = create_database_resources(settings)
    await _clear_all(resources.session_factory)
    values = await _setup(resources.session_factory)
    orders = SQLAlchemyOrderLifecycleRepository(resources.session_factory)
    created = await _create(orders, values)
    broker = FakeBrokerAdapter(
        mode=FakeBrokerMode.ACCEPT, clock=SYNTHETIC_LIMIT_NOW + timedelta(seconds=2)
    )
    submission_policy = BrokerSubmissionPolicy.create_testing(
        version="1.0.0", created_at=SYNTHETIC_LIMIT_NOW
    )
    submitted = await BrokerSubmissionService(
        repository=__import__(
            "quantos.persistence.repositories.broker_submission",
            fromlist=["SQLAlchemyBrokerSubmissionRepository"],
        ).SQLAlchemyBrokerSubmissionRepository(resources.session_factory),
        order_repository=orders,
    ).submit(
        order_id=created.current_order.order_id,
        adapter=broker,
        policy=submission_policy,
        effective_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=2),
    )
    identity = FillIdentityPolicy.create_testing(version="1.0.0")
    fill_policy = BrokerFillPolicy.create_testing(
        version="1.0.0",
        adapter=broker.identity,
        identity_policy=identity,
        created_at=SYNTHETIC_LIMIT_NOW,
    )
    accounting_policy = TradeAccountingPolicy.create_testing(
        version="1.0.0",
        name="M4-04 synthetic accounting",
        base_currency="USD",
        created_at=SYNTHETIC_LIMIT_NOW,
    )
    initial = PortfolioAccountingState.create_initial(
        portfolio_id=PORTFOLIO_ID,
        base_currency="USD",
        cash=Decimal("1000000"),
        accounting_timestamp=SYNTHETIC_LIMIT_NOW,
        policy=accounting_policy,
    )
    await SQLAlchemyPortfolioAccountingStateRepository(
        resources.session_factory
    ).persist_initial(initial)
    instrument = AccountingInstrumentIdentity(
        instrument_id=created.instruction.instrument_id,
        symbol=created.current_order.symbol,
        exchange=created.instruction.exchange,
        currency="USD",
    )
    return (
        resources,
        orders,
        created,
        broker,
        submitted,
        identity,
        fill_policy,
        accounting_policy,
        initial,
        instrument,
    )


def _fill(
    broker: FakeBrokerAdapter,
    submitted: OrderSubmissionBundle,
    created: OrderLifecycleBundle,
    *,
    name: str,
    quantity: Decimal,
    seconds: int,
    sequence: int,
    price: Decimal = Decimal("10"),
    commission: Decimal = Decimal("0.25"),
) -> BrokerFillEvent:
    assert submitted.broker_link is not None
    return broker.create_fill(
        client_order_id=submitted.record.client_order_id,
        broker_order_id=submitted.broker_link.broker_order_id,
        broker_fill_id=name,
        order_id=created.current_order.order_id,
        symbol=created.current_order.symbol,
        side=created.current_order.side,
        quantity=quantity,
        price=price,
        commission=commission,
        fill_timestamp=SYNTHETIC_LIMIT_NOW + timedelta(seconds=seconds),
        received_at=SYNTHETIC_LIMIT_NOW + timedelta(seconds=seconds, milliseconds=1),
        sequence=sequence,
    )


def test_three_partial_fills_duplicate_restart_and_accounting(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        values = await _foundation(test_database_settings)
        (
            resources,
            orders,
            created,
            broker,
            submitted,
            identity,
            fill_policy,
            accounting_policy,
            state,
            instrument,
        ) = values
        try:
            service = FillIngestionService(
                SQLAlchemyFillTradeRepository(resources.session_factory)
            )
            qty = created.current_order.quantity
            parts = (qty / Decimal("4"), qty / Decimal("4"), qty / Decimal("2"))
            results = []
            for index, part in enumerate(parts, 1):
                fill = _fill(
                    broker,
                    submitted,
                    created,
                    name=f"fill-{index}",
                    quantity=part,
                    seconds=2 + index,
                    sequence=index,
                    price=Decimal(str(9 + index)),
                )
                result = await service.ingest(
                    fill=fill,
                    fill_policy=fill_policy,
                    identity_policy=identity,
                    prior_state=state,
                    instrument=instrument,
                    accounting_policy=accounting_policy,
                )
                results.append(result)
                state = result.accounting.state
            duplicate = await service.ingest(
                fill=results[0].fill,
                fill_policy=fill_policy,
                identity_policy=identity,
                prior_state=state,
                instrument=instrument,
                accounting_policy=accounting_policy,
            )
            assert duplicate == results[0]
            recovered = await SQLAlchemyFillTradeRepository(
                resources.session_factory
            ).load_by_fill_identity(results[2].fill.fill_identity_hash)
            assert recovered == results[2]
            current = await orders.get_by_order_id(created.current_order.order_id)
            assert (
                current is not None
                and current.current_order.status is OrderStatus.FILLED
                and current.current_order.filled_quantity == qty
            )
            assert state.sequence == 3 and state.cumulative_commission == Decimal(
                "0.75"
            )
            async with resources.session_factory() as session:
                counts = []
                for model in (
                    BrokerFillEventORM,
                    TradeORM,
                    TradeExecutionLinkORM,
                    FillProcessingRecordORM,
                    FillExecutionAuditRecordORM,
                ):
                    counts.append(
                        int(
                            await session.scalar(
                                select(func.count()).select_from(model)
                            )
                            or 0
                        )
                    )
                assert counts == [3, 3, 3, 3, 3]
        finally:
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_conflict_resequence_and_all_atomic_failure_seams(
    test_database_settings: Settings,
) -> None:
    class FailureRepository(SQLAlchemyFillTradeRepository):
        failure_point = ""

        async def _fail(self, point: str) -> None:
            if self.failure_point == point:
                raise RuntimeError(f"synthetic failure {point}")

        async def _after_fill_persisted(
            self, session: AsyncSession, fill: BrokerFillEvent
        ) -> None:
            await self._fail("fill")

        async def _after_trade_created(
            self, session: AsyncSession, trade: Trade
        ) -> None:
            await self._fail("trade")

        async def _after_trade_linked(
            self, session: AsyncSession, link: TradeExecutionLink
        ) -> None:
            await self._fail("link")

        async def _after_lifecycle(
            self, session: AsyncSession, fill: BrokerFillEvent
        ) -> None:
            await self._fail("lifecycle")

        async def _after_accounting(
            self, session: AsyncSession, fill: BrokerFillEvent
        ) -> None:
            await self._fail("accounting")

    async def scenario() -> None:
        values = await _foundation(test_database_settings)
        (
            resources,
            orders,
            created,
            broker,
            submitted,
            identity,
            fill_policy,
            accounting_policy,
            state,
            instrument,
        ) = values
        try:
            fill = _fill(
                broker,
                submitted,
                created,
                name="atomic",
                quantity=created.current_order.quantity / Decimal("2"),
                seconds=3,
                sequence=1,
            )
            for point in ("fill", "trade", "link", "lifecycle", "accounting"):
                repository = FailureRepository(resources.session_factory)
                repository.failure_point = point
                with pytest.raises(RuntimeError, match=f"synthetic failure {point}"):
                    await FillIngestionService(repository).ingest(
                        fill=fill,
                        fill_policy=fill_policy,
                        identity_policy=identity,
                        prior_state=state,
                        instrument=instrument,
                        accounting_policy=accounting_policy,
                    )
                current = await orders.get_by_order_id(created.current_order.order_id)
                assert (
                    current is not None and current.current_order.filled_quantity == 0
                )
                async with resources.session_factory() as session:
                    for model in (
                        BrokerFillEventORM,
                        TradeORM,
                        TradeExecutionLinkORM,
                        FillProcessingRecordORM,
                        FillExecutionAuditRecordORM,
                        PortfolioAccountingTransitionORM,
                    ):
                        assert (
                            int(
                                await session.scalar(
                                    select(func.count()).select_from(model)
                                )
                                or 0
                            )
                            == 0
                        )
            service = FillIngestionService(
                SQLAlchemyFillTradeRepository(resources.session_factory)
            )
            first = await service.ingest(
                fill=fill,
                fill_policy=fill_policy,
                identity_policy=identity,
                prior_state=state,
                instrument=instrument,
                accounting_policy=accounting_policy,
            )
            conflict = fill.model_copy(update={"fill_price": Decimal("99")})
            with pytest.raises(FillProcessingError) as caught:
                await service.ingest(
                    fill=conflict,
                    fill_policy=fill_policy,
                    identity_policy=identity,
                    prior_state=first.accounting.state,
                    instrument=instrument,
                    accounting_policy=accounting_policy,
                )
            assert caught.value.code is FillErrorCode.FILL_IDENTITY_CONFLICT
            earlier = _fill(
                broker,
                submitted,
                created,
                name="earlier",
                quantity=created.current_order.quantity / Decimal("2"),
                seconds=2,
                sequence=2,
            )
            with pytest.raises(FillProcessingError) as reordered:
                await service.ingest(
                    fill=earlier,
                    fill_policy=fill_policy,
                    identity_policy=identity,
                    prior_state=first.accounting.state,
                    instrument=instrument,
                    accounting_policy=accounting_policy,
                )
            assert reordered.value.code is FillErrorCode.FILL_RESEQUENCING_REQUIRED
        finally:
            await _clear_all(resources.session_factory)
            await resources.engine.dispose()

    asyncio.run(scenario())
