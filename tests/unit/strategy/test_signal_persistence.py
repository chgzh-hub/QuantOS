"""Synthetic-only contract tests for the M1-18 persistence runtime."""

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
    PersistentTrendFilterParameters,
    PersistentTrendFilterResearch,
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
        self.strategy_id = UUID(int=18)
        self.strategy_version = "1.0.0"
        self.indicators = FixedIndicators()
        self.signals: list[Signal] = []
        self.intents: list[OrderIntent] = []
        self.invested: set[tuple[str, str]] = set()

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
        identity = (intent.symbol, "ARCX" if intent.symbol != "QQQ" else "XNAS")
        if intent.side is Side.BUY:
            self.invested.add(identity)
        else:
            self.invested.discard(identity)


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


async def drive(runtime: object, context: FakeContext, closes: tuple[str, ...]) -> None:
    await runtime.on_start(cast(BacktestContext, context))  # type: ignore[attr-defined]
    for index, close in enumerate(closes):
        await runtime.on_bar(cast(BacktestContext, context), bar(close, index))  # type: ignore[attr-defined]


def persistent(count: int) -> PersistentTrendFilterResearch:
    return PersistentTrendFilterResearch(
        PersistentTrendFilterParameters(
            sma_period=5, target_percent=Decimal("1"), confirmation_bars=count
        )
    )


def test_candidate_set_is_strictly_bounded() -> None:
    with pytest.raises(ValidationError):
        PersistentTrendFilterParameters(
            sma_period=5, target_percent=Decimal("1"), confirmation_bars=4
        )


def test_confirmation_one_reproduces_frozen_baseline_transitions() -> None:
    closes = ("101", "102", "99", "98", "101")
    candidate_context = FakeContext()
    baseline_context = FakeContext()
    asyncio.run(drive(persistent(1), candidate_context, closes))
    asyncio.run(
        drive(
            SimpleTrendFilterTargetPercentResearch(
                SimpleTrendFilterTargetPercentParameters(
                    sma_period=5, target_percent=Decimal("1")
                )
            ),
            baseline_context,
            closes,
        )
    )
    assert [item.side for item in candidate_context.intents] == [
        item.side for item in baseline_context.intents
    ]


@pytest.mark.parametrize(
    ("confirmation", "closes", "expected"),
    [
        (2, ("101", "102", "99", "98"), [Side.BUY, Side.SELL]),
        (3, ("101", "102", "103", "99", "98", "97"), [Side.BUY, Side.SELL]),
    ],
)
def test_symmetric_confirmation(
    confirmation: int, closes: tuple[str, ...], expected: list[Side]
) -> None:
    context = FakeContext()
    asyncio.run(drive(persistent(confirmation), context, closes))
    assert [item.side for item in context.intents] == expected


def test_interrupted_pending_regime_resets_counter() -> None:
    context = FakeContext()
    asyncio.run(drive(persistent(3), context, ("101", "102", "99", "101", "102")))
    assert context.intents == []


def test_unready_warmup_does_not_advance_confirmation() -> None:
    context = FakeContext()
    runtime = persistent(2)
    asyncio.run(runtime.on_start(cast(BacktestContext, context)))
    context.indicators.ready = False
    asyncio.run(runtime.on_bar(cast(BacktestContext, context), bar("101", 0)))
    context.indicators.ready = True
    asyncio.run(runtime.on_bar(cast(BacktestContext, context), bar("101", 1)))
    assert context.intents == []


def test_symbol_state_is_isolated_and_deterministic() -> None:
    async def scenario() -> tuple[tuple[str, Side], ...]:
        context = FakeContext()
        runtime = persistent(2)
        await runtime.on_start(cast(BacktestContext, context))
        sequence = (
            bar("101", 0, "SPY"),
            bar("101", 0, "QQQ"),
            bar("102", 1, "SPY"),
            bar("99", 1, "QQQ"),
        )
        for item in sequence:
            await runtime.on_bar(cast(BacktestContext, context), item)
        return tuple((item.symbol, item.side) for item in context.intents)

    assert asyncio.run(scenario()) == (("SPY", Side.BUY),)
    assert asyncio.run(scenario()) == asyncio.run(scenario())
