"""Synthetic-only exact-semantics tests for the M1-24 runtime."""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import cast
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.backtest import BacktestContext, BacktestPositionSnapshot, IndicatorResult
from quantos.core.enums import Side, Timeframe
from quantos.core.models import Bar, OrderIntent, Signal
from quantos.data.snapshot import InstrumentKey
from quantos.strategy.research import (
    HoldingConstraintParameters,
    HoldingConstraintTrendFilterResearch,
    SimpleTrendFilterTargetPercentParameters,
    SimpleTrendFilterTargetPercentResearch,
)

NOW = datetime(2020, 1, 1, tzinfo=timezone.utc)


class FixedIndicators:
    def __init__(self) -> None:
        self.ready = True

    def sma(self, instrument: InstrumentKey, period: int) -> IndicatorResult:
        return IndicatorResult(
            name="sma",
            value=Decimal("100") if self.ready else None,
            ready=self.ready,
            required_periods=period,
            available_periods=period if self.ready else period - 1,
            timestamp=NOW,
        )


class FakeContext:
    def __init__(self) -> None:
        self.strategy_id = UUID(int=24)
        self.strategy_version = "1.0.0"
        self.indicators = FixedIndicators()
        self.signals: list[Signal] = []
        self.intents: list[OrderIntent] = []
        self.invested: set[tuple[str, str]] = set()

    def set_filled_position(
        self, present: bool, symbol: str = "SPY", exchange: str = "ARCX"
    ) -> None:
        identity = (symbol, exchange)
        if present:
            self.invested.add(identity)
        else:
            self.invested.discard(identity)

    def get_position(
        self, symbol: str, exchange: str | None = None
    ) -> BacktestPositionSnapshot | None:
        identity = (symbol, exchange or "")
        if identity not in self.invested:
            return None
        return BacktestPositionSnapshot(
            symbol=symbol,
            exchange=exchange or "",
            quantity=Decimal("1"),
            average_price=Decimal("100"),
            market_price=Decimal("100"),
            unrealized_pnl=Decimal("0"),
            realized_pnl=Decimal("0"),
        )

    def emit_signal(self, signal: Signal) -> None:
        self.signals.append(signal)

    def emit_order_intent(self, intent: OrderIntent) -> None:
        self.intents.append(intent)


def bar(close: str, index: int, symbol: str = "SPY") -> Bar:
    price = Decimal(close)
    return Bar(
        symbol=symbol,
        exchange="XNAS" if symbol == "QQQ" else "ARCX",
        timestamp=NOW + timedelta(days=index),
        open=price,
        high=price,
        low=price,
        close=price,
        volume=Decimal("100"),
        timeframe=Timeframe.ONE_DAY,
    )


def runtime(minimum: int) -> HoldingConstraintTrendFilterResearch:
    return HoldingConstraintTrendFilterResearch(
        HoldingConstraintParameters(
            sma_period=5,
            target_percent=Decimal("1"),
            minimum_holding_bars=minimum,
        )
    )


def callback(
    item: HoldingConstraintTrendFilterResearch,
    context: FakeContext,
    close: str,
    index: int,
    symbol: str = "SPY",
) -> None:
    asyncio.run(
        item.on_bar(cast(BacktestContext, context), bar(close, index, symbol))
    )


@pytest.mark.parametrize("value", (-1, 1, 4, 5, 20, 2.0, "2"))
def test_candidate_boundary_rejects_everything_outside_zero_two_three(
    value: object,
) -> None:
    with pytest.raises(ValidationError):
        HoldingConstraintParameters.model_validate(
            {
                "sma_period": 5,
                "target_percent": Decimal("1"),
                "minimum_holding_bars": value,
            }
        )


def test_minimum_zero_reproduces_baseline_transition_semantics() -> None:
    holding = runtime(0)
    baseline = SimpleTrendFilterTargetPercentResearch(
        SimpleTrendFilterTargetPercentParameters(
            sma_period=5, target_percent=Decimal("1")
        )
    )
    holding_context = FakeContext()
    baseline_context = FakeContext()
    asyncio.run(holding.on_start(cast(BacktestContext, holding_context)))
    asyncio.run(baseline.on_start(cast(BacktestContext, baseline_context)))

    callback(holding, holding_context, "101", 0)
    asyncio.run(
        baseline.on_bar(cast(BacktestContext, baseline_context), bar("101", 0))
    )
    holding_context.set_filled_position(True)
    baseline_context.set_filled_position(True)
    callback(holding, holding_context, "99", 1)
    asyncio.run(
        baseline.on_bar(cast(BacktestContext, baseline_context), bar("99", 1))
    )

    assert [item.side for item in holding_context.intents] == [
        item.side for item in baseline_context.intents
    ] == [Side.BUY, Side.SELL]
    assert [item.target_percent for item in holding_context.intents] == [
        item.target_percent for item in baseline_context.intents
    ]


def test_minimum_two_suppresses_e1_and_allows_e2() -> None:
    item = runtime(2)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    context.set_filled_position(True)
    callback(item, context, "101", 0)
    assert item.formal_post_entry_bars("SPY", "ARCX") == 0
    callback(item, context, "99", 1)
    assert item.formal_post_entry_bars("SPY", "ARCX") == 1
    assert context.intents == []
    callback(item, context, "99", 2)
    assert item.formal_post_entry_bars("SPY", "ARCX") == 2
    assert [intent.side for intent in context.intents] == [Side.SELL]


def test_minimum_three_suppresses_e1_e2_and_allows_e3() -> None:
    item = runtime(3)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    context.set_filled_position(True)
    callback(item, context, "101", 0)
    callback(item, context, "99", 1)
    callback(item, context, "99", 2)
    assert context.intents == []
    callback(item, context, "99", 3)
    assert [intent.side for intent in context.intents] == [Side.SELL]


def test_off_then_on_does_not_queue_a_pending_exit() -> None:
    item = runtime(3)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    context.set_filled_position(True)
    callback(item, context, "101", 0)
    callback(item, context, "99", 1)
    callback(item, context, "101", 2)
    callback(item, context, "101", 3)
    assert context.intents == []
    callback(item, context, "99", 4)
    assert [intent.side for intent in context.intents] == [Side.SELL]


def test_repeated_off_counts_each_suppressed_callback() -> None:
    item = runtime(3)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    context.set_filled_position(True)
    callback(item, context, "101", 0)
    callback(item, context, "99", 1)
    callback(item, context, "99", 2)
    assert item.suppressed_exit_count("SPY", "ARCX") == 2


def test_exit_completion_resets_and_reentry_starts_a_new_cycle() -> None:
    item = runtime(2)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    context.set_filled_position(True)
    callback(item, context, "101", 0)
    callback(item, context, "101", 1)
    callback(item, context, "99", 2)
    assert item.formal_post_entry_bars("SPY", "ARCX") == 2

    context.set_filled_position(False)
    callback(item, context, "99", 3)
    assert item.formal_post_entry_bars("SPY", "ARCX") == 0
    callback(item, context, "101", 4)
    assert context.intents[-1].side is Side.BUY
    context.set_filled_position(True)
    callback(item, context, "101", 5)
    assert item.formal_post_entry_bars("SPY", "ARCX") == 0


def test_unready_warmup_and_entry_execution_bar_do_not_count() -> None:
    item = runtime(2)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    context.set_filled_position(True)
    context.indicators.ready = False
    callback(item, context, "99", 0)
    assert item.formal_post_entry_bars("SPY", "ARCX") == 0
    assert item.suppressed_exit_count("SPY", "ARCX") == 0
    context.indicators.ready = True
    callback(item, context, "101", 1)
    assert item.formal_post_entry_bars("SPY", "ARCX") == 0


def test_multi_instrument_state_is_isolated() -> None:
    item = runtime(3)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    context.set_filled_position(True, "SPY", "ARCX")
    context.set_filled_position(True, "QQQ", "XNAS")
    callback(item, context, "101", 0, "SPY")
    callback(item, context, "101", 0, "QQQ")
    callback(item, context, "99", 1, "SPY")
    callback(item, context, "101", 1, "QQQ")
    assert item.formal_post_entry_bars("SPY", "ARCX") == 1
    assert item.formal_post_entry_bars("QQQ", "XNAS") == 1
    assert item.suppressed_exit_count("SPY", "ARCX") == 1
    assert item.suppressed_exit_count("QQQ", "XNAS") == 0


def test_no_persistence_state_or_immediate_execution_leakage() -> None:
    item = runtime(2)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    callback(item, context, "101", 0)
    assert "confirmation_bars" not in HoldingConstraintParameters.model_fields
    assert not hasattr(item, "pending_on")
    assert context.get_position("SPY", "ARCX") is None
    assert context.intents[0].side is Side.BUY
