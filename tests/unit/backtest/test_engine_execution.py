"""M0-18 engine-level risk, execution, accounting, and determinism tests."""

import asyncio
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from quantos.backtest import BacktestContext, BacktestEngine, BacktestExecution
from quantos.core.enums import (
    BacktestRunStatus,
    OrderIntentType,
    OrderStatus,
    OrderType,
    Side,
    Timeframe,
)
from quantos.core.models import Bar, OrderIntent, Signal, StrategyVersion
from tests.unit.backtest.helpers import (
    FIRST_BAR_TIME,
    SECOND_BAR_TIME,
    NoOpStrategy,
    make_config,
    make_run_input,
    make_strategy_version,
    snapshot_fixture,
)


def bar(
    timestamp: datetime,
    close: Decimal,
    *,
    symbol: str = "TEST_A",
    exchange: str = "TESTEX",
) -> Bar:
    return Bar(
        symbol=symbol,
        exchange=exchange,
        timestamp=timestamp,
        open=close,
        high=close,
        low=close,
        close=close,
        volume=Decimal("1000"),
        timeframe=Timeframe.ONE_DAY,
    )


def emit_intent(
    context: BacktestContext,
    version: StrategyVersion,
    bar_value: Bar,
    *,
    side: Side = Side.BUY,
    quantity: Decimal = Decimal("1"),
    order_type: OrderType = OrderType.MARKET,
    intent_type: OrderIntentType = OrderIntentType.QUANTITY,
) -> None:
    assert context.current_time is not None
    values: dict[str, object] = {
        "strategy_id": str(version.strategy_id),
        "symbol": bar_value.symbol,
        "side": side,
        "order_type": order_type,
        "intent_type": intent_type,
        "created_at": context.current_time,
    }
    if intent_type is OrderIntentType.QUANTITY:
        values["quantity"] = quantity
    elif intent_type is OrderIntentType.TARGET_POSITION:
        values["target_quantity"] = quantity
    else:
        values["target_percent"] = Decimal("0.5")
    if order_type is OrderType.LIMIT:
        values["limit_price"] = bar_value.close
    context.emit_order_intent(OrderIntent.model_validate(values))


class BuyFirstBar(NoOpStrategy):
    def __init__(self, version: StrategyVersion, quantity: Decimal = Decimal("1")):
        self.version = version
        self.quantity = quantity
        self.seen = 0
        self.second_bar_cash: Decimal | None = None
        self.second_bar_position = Decimal("0")

    async def on_bar(self, context: BacktestContext, bar_value: Bar) -> None:
        self.seen += 1
        if self.seen == 1:
            emit_intent(context, self.version, bar_value, quantity=self.quantity)
        elif self.seen == 2:
            self.second_bar_cash = context.cash
            position = context.get_position(bar_value.symbol, bar_value.exchange)
            self.second_bar_position = (
                Decimal("0") if position is None else position.quantity
            )


class BuyThenSell(BuyFirstBar):
    async def on_bar(self, context: BacktestContext, bar_value: Bar) -> None:
        await super().on_bar(context, bar_value)
        if self.seen == 2:
            emit_intent(context, self.version, bar_value, side=Side.SELL)


class LastBarBuy(NoOpStrategy):
    def __init__(self, version: StrategyVersion) -> None:
        self.version = version
        self.seen = 0

    async def on_bar(self, context: BacktestContext, bar_value: Bar) -> None:
        self.seen += 1
        if self.seen == 2:
            emit_intent(context, self.version, bar_value)


class SellWithoutPosition(NoOpStrategy):
    def __init__(self, version: StrategyVersion) -> None:
        self.version = version

    async def on_bar(self, context: BacktestContext, bar_value: Bar) -> None:
        if bar_value.timestamp == FIRST_BAR_TIME:
            emit_intent(context, self.version, bar_value, side=Side.SELL)


class UnsupportedIntent(NoOpStrategy):
    def __init__(self, version: StrategyVersion, *, limit: bool = False) -> None:
        self.version = version
        self.limit = limit

    async def on_bar(self, context: BacktestContext, bar_value: Bar) -> None:
        if bar_value.timestamp != FIRST_BAR_TIME:
            return
        emit_intent(
            context,
            self.version,
            bar_value,
            order_type=OrderType.LIMIT if self.limit else OrderType.MARKET,
            intent_type=(
                OrderIntentType.QUANTITY
                if self.limit
                else OrderIntentType.TARGET_POSITION
            ),
        )


class TwoBuys(NoOpStrategy):
    def __init__(self, version: StrategyVersion) -> None:
        self.version = version

    async def on_bar(self, context: BacktestContext, bar_value: Bar) -> None:
        if bar_value.timestamp == FIRST_BAR_TIME:
            emit_intent(context, self.version, bar_value, quantity=Decimal("6"))
            emit_intent(context, self.version, bar_value, quantity=Decimal("6"))


def execute(
    tmp_path: Path,
    strategy: NoOpStrategy,
    *,
    bars: tuple[Bar, ...],
    initial_cash: Decimal = Decimal("1000"),
) -> BacktestExecution:
    fixture = snapshot_fixture(tmp_path, bars=bars)
    version = make_strategy_version()
    config = make_config(initial_cash=initial_cash)
    return asyncio.run(
        BacktestEngine(fixture.provider).execute(
            run_input=make_run_input(version, fixture.snapshot, config),
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=strategy,
        )
    )


def two_bars() -> tuple[Bar, ...]:
    return (
        bar(FIRST_BAR_TIME, Decimal("100")),
        bar(SECOND_BAR_TIME, Decimal("120")),
    )


def test_noop_has_no_risk_orders_trades_or_positions(tmp_path: Path) -> None:
    result = execute(tmp_path, NoOpStrategy(), bars=two_bars())

    assert result.result.status is BacktestRunStatus.SUCCEEDED
    assert result.risk_decisions == ()
    assert result.orders == ()
    assert result.trades == ()
    assert result.final_portfolio.positions == ()


def test_t1_buy_fills_only_at_t2_close_120(tmp_path: Path) -> None:
    version = make_strategy_version()
    result = execute(tmp_path, BuyFirstBar(version), bars=two_bars())

    assert len(result.trades) == 1
    assert result.trades[0].trade.price == Decimal("120")
    assert result.trades[0].trade.timestamp == SECOND_BAR_TIME
    assert result.trades[0].trade.timestamp > result.orders[0].intent_created_at


def test_fill_precedes_strategy_and_context_sees_updated_portfolio(
    tmp_path: Path,
) -> None:
    version = make_strategy_version()
    strategy = BuyFirstBar(version)

    execute(tmp_path, strategy, bars=two_bars())

    assert strategy.second_bar_cash == Decimal("880")
    assert strategy.second_bar_position == Decimal("1")


def test_buy_then_sell_uses_next_bar_each_time_and_realizes_profit(
    tmp_path: Path,
) -> None:
    third = SECOND_BAR_TIME + timedelta(hours=1)
    bars = (*two_bars(), bar(third, Decimal("130")))
    result = execute(tmp_path, BuyThenSell(make_strategy_version()), bars=bars)

    assert [item.trade.side for item in result.trades] == [Side.BUY, Side.SELL]
    assert [item.trade.price for item in result.trades] == [
        Decimal("120"),
        Decimal("130"),
    ]
    assert result.final_portfolio.cash == Decimal("1010")
    assert result.final_portfolio.realized_pnl == Decimal("10")
    assert result.final_portfolio.positions == ()
    assert len(result.realized_pnl_events) == 1
    assert result.realized_pnl_events[0].realized_pnl == Decimal("10")
    assert result.realized_pnl_events[0].trade_id == result.trades[1].trade.trade_id


def test_last_bar_intent_becomes_cancelled_order(tmp_path: Path) -> None:
    result = execute(tmp_path, LastBarBuy(make_strategy_version()), bars=two_bars())

    assert result.result.orders_cancelled == 1
    assert result.orders[0].order.status is OrderStatus.CANCELLED
    assert result.trades == ()


def test_future_expensive_price_passes_risk_then_rejects_execution(
    tmp_path: Path,
) -> None:
    version = make_strategy_version()
    result = execute(
        tmp_path,
        BuyFirstBar(version),
        bars=(
            bar(FIRST_BAR_TIME, Decimal("1")),
            bar(SECOND_BAR_TIME, Decimal("1000")),
        ),
        initial_cash=Decimal("500"),
    )

    assert result.result.risk_passed_intents == 1
    assert result.result.orders_rejected == 1
    assert result.result.trades_count == 0
    assert result.final_portfolio.cash == Decimal("500")


def test_sell_without_position_is_risk_rejected_with_no_order(
    tmp_path: Path,
) -> None:
    result = execute(
        tmp_path, SellWithoutPosition(make_strategy_version()), bars=two_bars()
    )

    assert result.result.risk_rejected_intents == 1
    assert result.orders == ()
    assert result.trades == ()


def test_unsupported_target_intent_is_rejected_without_order(
    tmp_path: Path,
) -> None:
    result = execute(
        tmp_path, UnsupportedIntent(make_strategy_version()), bars=two_bars()
    )

    assert result.risk_decisions[0].reason == "UNSUPPORTED_INTENT_TYPE"
    assert result.orders == ()


def test_limit_intent_is_rejected_without_fake_matching(tmp_path: Path) -> None:
    result = execute(
        tmp_path,
        UnsupportedIntent(make_strategy_version(), limit=True),
        bars=two_bars(),
    )

    assert result.risk_decisions[0].reason == "UNSUPPORTED_ORDER_TYPE"
    assert result.orders == ()


def test_multiple_pending_orders_execute_in_sequence_against_current_cash(
    tmp_path: Path,
) -> None:
    result = execute(tmp_path, TwoBuys(make_strategy_version()), bars=two_bars())

    assert [item.sequence for item in result.orders] == [1, 2]
    assert [item.order.status for item in result.orders] == [
        OrderStatus.FILLED,
        OrderStatus.REJECTED,
    ]
    assert result.final_portfolio.cash == Decimal("280")


def test_other_symbol_bar_cannot_fill_pending_order(tmp_path: Path) -> None:
    middle = FIRST_BAR_TIME + timedelta(hours=1)
    bars = (
        bar(FIRST_BAR_TIME, Decimal("100"), symbol="TEST_A"),
        bar(middle, Decimal("50"), symbol="TEST_B"),
        bar(SECOND_BAR_TIME, Decimal("125"), symbol="TEST_A"),
    )
    result = execute(tmp_path, BuyFirstBar(make_strategy_version()), bars=bars)

    assert result.trades[0].trade.symbol == "TEST_A"
    assert result.trades[0].trade.timestamp == SECOND_BAR_TIME
    assert result.trades[0].trade.price == Decimal("125")


def test_same_timestamp_market_order_is_deterministic_by_feed_order(
    tmp_path: Path,
) -> None:
    bars = (
        bar(FIRST_BAR_TIME, Decimal("200"), symbol="TEST_B"),
        bar(FIRST_BAR_TIME, Decimal("100"), symbol="TEST_A"),
        bar(SECOND_BAR_TIME, Decimal("220"), symbol="TEST_B"),
        bar(SECOND_BAR_TIME, Decimal("120"), symbol="TEST_A"),
    )
    result = execute(tmp_path, BuyFirstBar(make_strategy_version()), bars=bars)

    bar_symbols = [item.symbol for item in result.trace if item.event_type == "bar"]
    assert bar_symbols == ["TEST_A", "TEST_B", "TEST_A", "TEST_B"]
    assert [item.timestamp for item in result.equity_points] == [
        FIRST_BAR_TIME,
        SECOND_BAR_TIME,
    ]
    assert len(result.equity_points) == 2


def test_trace_has_fixed_fill_mark_strategy_risk_order_sequence(
    tmp_path: Path,
) -> None:
    result = execute(tmp_path, BuyFirstBar(make_strategy_version()), bars=two_bars())

    assert [item.event_type for item in result.trace] == [
        "bar",
        "portfolio_mark",
        "order_intent",
        "risk_pass",
        "order_created",
        "bar",
        "order_filled",
        "trade",
        "portfolio_mark",
    ]


def behavioral_orders(result: BacktestExecution) -> list[tuple[object, ...]]:
    return [
        (
            item.sequence,
            item.order.symbol,
            item.order.side,
            item.order.quantity,
            item.order.status,
            item.order.created_at,
            item.order.updated_at,
        )
        for item in result.orders
    ]


def behavioral_trades(result: BacktestExecution) -> list[tuple[object, ...]]:
    return [
        (
            item.sequence,
            item.trade.symbol,
            item.trade.side,
            item.trade.quantity,
            item.trade.price,
            item.trade.timestamp,
        )
        for item in result.trades
    ]


def test_same_input_is_deterministic_but_random_execution_ids_differ(
    tmp_path: Path,
) -> None:
    fixture = snapshot_fixture(tmp_path, bars=two_bars())
    version = make_strategy_version()
    config = make_config(initial_cash=Decimal("1000"))
    first_input = make_run_input(version, fixture.snapshot, config)
    second_input = make_run_input(version, fixture.snapshot, config)
    engine = BacktestEngine(fixture.provider)
    first = asyncio.run(
        engine.execute(
            run_input=first_input,
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=BuyFirstBar(version),
        )
    )
    second = asyncio.run(
        engine.execute(
            run_input=second_input,
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=BuyFirstBar(version),
        )
    )

    assert first_input.run_id != second_input.run_id
    assert first_input.input_hash == second_input.input_hash
    assert first.result.result_hash == second.result.result_hash
    assert first.trace == second.trace
    assert behavioral_orders(first) == behavioral_orders(second)
    assert behavioral_trades(first) == behavioral_trades(second)
    assert first.final_portfolio == second.final_portfolio
    assert first.equity_points == second.equity_points
    assert first.orders[0].order.order_id != second.orders[0].order.order_id
    assert first.trades[0].trade.trade_id != second.trades[0].trade.trade_id


class DirectAccessProbe(NoOpStrategy):
    async def on_bar(self, context: BacktestContext, bar_value: Bar) -> None:
        assert not hasattr(context, "risk_gate")
        assert not hasattr(context, "execution_simulator")
        assert not hasattr(context, "portfolio_accounting")
        assert not hasattr(context, "create_order")
        assert not hasattr(context, "create_trade")


def test_strategy_cannot_bypass_risk_execution_or_accounting(tmp_path: Path) -> None:
    result = execute(tmp_path, DirectAccessProbe(), bars=two_bars())

    assert result.result.status is BacktestRunStatus.SUCCEEDED


class EmitOnStart(NoOpStrategy):
    def __init__(self, version: StrategyVersion) -> None:
        self.version = version

    async def on_start(self, context: BacktestContext) -> None:
        context.emit_order_intent(
            OrderIntent(
                strategy_id=str(self.version.strategy_id),
                symbol="TEST_A",
                side=Side.BUY,
                order_type=OrderType.MARKET,
                intent_type=OrderIntentType.QUANTITY,
                quantity=Decimal("1"),
                created_at=FIRST_BAR_TIME,
            )
        )


class EmitOnFinish(NoOpStrategy):
    async def on_finish(self, context: BacktestContext) -> None:
        context.emit_signal(Signal.model_construct())


def test_on_start_intent_is_forbidden_and_run_fails_safely(tmp_path: Path) -> None:
    result = execute(tmp_path, EmitOnStart(make_strategy_version()), bars=two_bars())

    assert result.result.status is BacktestRunStatus.FAILED
    assert result.result.result_hash is None
    assert result.orders == ()


def test_on_finish_signal_is_forbidden_and_run_fails_safely(tmp_path: Path) -> None:
    result = execute(tmp_path, EmitOnFinish(), bars=two_bars())

    assert result.result.status is BacktestRunStatus.FAILED
    assert result.result.result_hash is None
