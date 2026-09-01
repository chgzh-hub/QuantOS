"""CRUD tests against a disposable real PostgreSQL database."""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from quantos.config import Settings
from quantos.core.enums import (
    AssetType,
    OrderIntentType,
    OrderStatus,
    OrderType,
    PositionSide,
    RiskDecisionType,
    Side,
    SignalType,
)
from quantos.core.models import (
    Instrument,
    Order,
    OrderIntent,
    PortfolioSnapshot,
    Position,
    RiskDecision,
    Signal,
    Trade,
)
from quantos.db import create_database_resources
from quantos.persistence import DuplicateEntityError
from quantos.persistence.repositories import (
    SQLAlchemyInstrumentRepository,
    SQLAlchemyOrderIntentRepository,
    SQLAlchemyOrderRepository,
    SQLAlchemyPortfolioSnapshotRepository,
    SQLAlchemyPositionRepository,
    SQLAlchemyRiskDecisionRepository,
    SQLAlchemySignalRepository,
    SQLAlchemyTradeRepository,
)

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def make_intent() -> OrderIntent:
    return OrderIntent(
        strategy_id=f"strategy-{uuid4().hex}",
        symbol=f"SYM-{uuid4().hex}",
        side=Side.BUY,
        order_type=OrderType.LIMIT,
        intent_type=OrderIntentType.QUANTITY,
        quantity=Decimal("1.123456789012345678"),
        limit_price=Decimal("100.123456789012345678"),
        created_at=NOW,
    )


def test_instrument_repository_crud_and_duplicate(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemyInstrumentRepository(resources.session_factory)
        symbol = f"SYM-{uuid4().hex}"
        entity = Instrument(
            symbol=symbol,
            exchange="TEST",
            name="Test Instrument",
            asset_type=AssetType.STOCK,
            currency="USD",
            lot_size=Decimal("1"),
            tick_size=Decimal("0.000000000000000001"),
        )
        try:
            await repository.add(entity)
            assert await repository.get_by_id(entity.instrument_id) == entity
            assert await repository.get_by_symbol_exchange(symbol, "TEST") == entity
            assert entity in await repository.list()
            duplicate = entity.model_copy(update={"instrument_id": uuid4()})
            with pytest.raises(DuplicateEntityError):
                await repository.add(duplicate)
            assert await repository.get_by_id(uuid4()) is None
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_signal_repository_precision_timezone_and_lists(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemySignalRepository(resources.session_factory)
        strategy_id = f"strategy-{uuid4().hex}"
        symbol = f"SYM-{uuid4().hex}"
        local_time = datetime(
            2026, 1, 1, 8, 30, tzinfo=timezone(timedelta(hours=8))
        )
        entity = Signal(
            strategy_id=strategy_id,
            strategy_version="1.0.0",
            symbol=symbol,
            timestamp=local_time,
            signal_type=SignalType.TARGET_PERCENT,
            value=Decimal("0.123456789012345678"),
            reason="integration test",
        )
        try:
            await repository.add(entity)
            restored = await repository.get_by_id(entity.signal_id)
            assert restored is not None
            assert restored.value == Decimal("0.123456789012345678")
            assert restored.timestamp == local_time.astimezone(timezone.utc)
            assert entity in await repository.list_by_strategy(strategy_id)
            assert entity in await repository.list_by_symbol(symbol)
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_order_intent_repository_preserves_decimal(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemyOrderIntentRepository(resources.session_factory)
        entity = make_intent()
        try:
            await repository.add(entity)
            restored = await repository.get_by_id(entity.order_intent_id)
            assert restored is not None
            assert restored.quantity == Decimal("1.123456789012345678")
            assert restored.limit_price == Decimal("100.123456789012345678")
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_risk_decision_repository_add_and_list(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        intents = SQLAlchemyOrderIntentRepository(resources.session_factory)
        decisions = SQLAlchemyRiskDecisionRepository(resources.session_factory)
        intent = make_intent()
        entity = RiskDecision(
            order_intent_id=intent.order_intent_id,
            decision=RiskDecisionType.MODIFY,
            timestamp=NOW,
            reason="reduced",
            modified_quantity=Decimal("0.1"),
        )
        try:
            await intents.add(intent)
            await decisions.add(entity)
            assert await decisions.get_by_id(entity.risk_decision_id) == entity
            assert entity in await decisions.list_by_order_intent(
                intent.order_intent_id
            )
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_order_repository_add_get_and_status_list(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        intents = SQLAlchemyOrderIntentRepository(resources.session_factory)
        orders = SQLAlchemyOrderRepository(resources.session_factory)
        intent = make_intent()
        entity = Order(
            order_intent_id=intent.order_intent_id,
            strategy_id=intent.strategy_id,
            symbol=intent.symbol,
            side=Side.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("1.123456789012345678"),
            filled_quantity=Decimal("0.1"),
            status=OrderStatus.PARTIALLY_FILLED,
            limit_price=intent.limit_price,
            created_at=NOW,
            updated_at=NOW,
        )
        try:
            await intents.add(intent)
            await orders.add(entity)
            restored = await orders.get_by_id(entity.order_id)
            assert restored is not None
            assert restored.filled_quantity == Decimal("0.1")
            assert entity in await orders.list_by_strategy(intent.strategy_id)
            assert entity in await orders.list_by_status(OrderStatus.PARTIALLY_FILLED)
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_trade_repository_add_get_and_order_list(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        intents = SQLAlchemyOrderIntentRepository(resources.session_factory)
        orders = SQLAlchemyOrderRepository(resources.session_factory)
        trades = SQLAlchemyTradeRepository(resources.session_factory)
        intent = make_intent()
        order = Order(
            order_intent_id=intent.order_intent_id,
            strategy_id=intent.strategy_id,
            symbol=intent.symbol,
            side=Side.BUY,
            order_type=OrderType.MARKET,
            quantity=Decimal("1"),
            filled_quantity=Decimal("1"),
            status=OrderStatus.FILLED,
            created_at=NOW,
            updated_at=NOW,
        )
        entity = Trade(
            order_id=order.order_id,
            strategy_id=intent.strategy_id,
            symbol=intent.symbol,
            side=Side.BUY,
            quantity=Decimal("1"),
            price=Decimal("100.123456789012345678"),
            timestamp=NOW,
            commission=Decimal("0.000000000000000001"),
        )
        try:
            await intents.add(intent)
            await orders.add(order)
            await trades.add(entity)
            assert await trades.get_by_id(entity.trade_id) == entity
            assert entity in await trades.list_by_order(order.order_id)
            assert entity in await trades.list_by_symbol(intent.symbol)
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_position_repository_upsert_insert_update_get_and_list(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemyPositionRepository(resources.session_factory)
        portfolio_id = uuid4()
        symbol = f"SYM-{uuid4().hex}"
        initial = Position(
            symbol=symbol,
            quantity=Decimal("1"),
            average_price=Decimal("100"),
            market_price=Decimal("101"),
            unrealized_pnl=Decimal("1"),
            realized_pnl=Decimal("0"),
            position_side=PositionSide.LONG,
        )
        updated = initial.model_copy(
            update={"quantity": Decimal("2"), "market_price": Decimal("102")}
        )
        try:
            await repository.upsert(portfolio_id, initial)
            await repository.upsert(portfolio_id, updated)
            restored = await repository.get(
                portfolio_id, symbol, PositionSide.LONG
            )
            assert restored == updated
            assert await repository.list(portfolio_id) == [updated]
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_portfolio_snapshot_repository_latest_and_time_range(
    test_database_settings: Settings,
) -> None:
    async def scenario() -> None:
        resources = create_database_resources(test_database_settings)
        repository = SQLAlchemyPortfolioSnapshotRepository(
            resources.session_factory
        )
        portfolio_id = uuid4()
        first = PortfolioSnapshot(
            portfolio_id=portfolio_id,
            timestamp=NOW,
            cash=Decimal("0.1"),
            market_value=Decimal("1"),
            total_equity=Decimal("1.1"),
            unrealized_pnl=Decimal("0"),
            realized_pnl=Decimal("0"),
            positions=(),
        )
        second = first.model_copy(
            update={"timestamp": NOW + timedelta(hours=1), "cash": Decimal("0.2")}
        )
        try:
            await repository.add(first)
            await repository.add(second)
            assert await repository.latest(portfolio_id) == second
            assert await repository.list_by_time_range(
                portfolio_id, NOW, NOW + timedelta(hours=1)
            ) == [first, second]
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())
