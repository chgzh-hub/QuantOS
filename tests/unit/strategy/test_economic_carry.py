"""Synthetic-only exact-semantics tests for the M1-42 runtime."""

from __future__ import annotations

import asyncio
import inspect
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import cast
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.backtest import BacktestContext, IndicatorResult
from quantos.core.enums import Side, Timeframe
from quantos.core.models import Bar, OrderIntent, Signal
from quantos.data.snapshot import InstrumentKey
from quantos.strategy.research import (
    ECONOMIC_CARRY_CODE,
    ECONOMIC_CARRY_VERSION,
    EconomicCarryParameters,
    EconomicCarryTrendFilterResearch,
    economic_carry_specification,
    register_research_strategies,
)
from quantos.strategy.runtime import StrategyRuntimeRegistry

NOW = datetime(2020, 1, 1, tzinfo=timezone.utc)


class FixedIndicators:
    def __init__(self) -> None:
        self.ready = True
        self.value = Decimal("100")

    def sma(self, instrument: InstrumentKey, period: int) -> IndicatorResult:
        return IndicatorResult(
            name="sma",
            value=self.value if self.ready else None,
            ready=self.ready,
            required_periods=period,
            available_periods=period if self.ready else period - 1,
            timestamp=NOW,
        )


class FakeContext:
    def __init__(self) -> None:
        self.strategy_id = UUID(int=42)
        self.strategy_version = "1.0.0"
        self.indicators = FixedIndicators()
        self.signals: list[Signal] = []
        self.intents: list[OrderIntent] = []

    def emit_signal(self, signal: Signal) -> None:
        self.signals.append(signal)

    def emit_order_intent(self, intent: OrderIntent) -> None:
        self.intents.append(intent)

    def get_position(self, symbol: str, exchange: str) -> None:
        raise AssertionError("Economic Carry must not read position state.")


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


def runtime(value: int) -> EconomicCarryTrendFilterResearch:
    return EconomicCarryTrendFilterResearch(
        EconomicCarryParameters(sma_period=5, exit_continuity_grace_bars=value)
    )


def callback(
    item: EconomicCarryTrendFilterResearch,
    context: FakeContext,
    close: str,
    index: int,
    symbol: str = "SPY",
) -> None:
    asyncio.run(item.on_bar(cast(BacktestContext, context), bar(close, index, symbol)))


def sequence(value: int, raw_on: tuple[bool, ...]) -> tuple[str, ...]:
    item = runtime(value)
    state = "OFF"
    count = 0
    result = []
    for raw in raw_on:
        state, count, _ = item.next_state(
            state=state,  # type: ignore[arg-type]
            consecutive_raw_off_count=count,
            raw_on=raw,
        )
        result.append(state)
    return tuple(result)


@pytest.mark.parametrize("value", (-1, 0.5, Decimal("1"), "1", True))
def test_runtime_rejects_negative_fractional_or_nonstrict_grace(
    value: object,
) -> None:
    with pytest.raises(ValidationError):
        EconomicCarryParameters.model_validate(
            {"sma_period": 5, "exit_continuity_grace_bars": value}
        )


def test_runtime_parameter_contract_has_only_sma_and_exit_grace() -> None:
    assert set(EconomicCarryParameters.model_fields) == {
        "sma_period",
        "exit_continuity_grace_bars",
    }
    with pytest.raises(ValidationError, match="must remain five"):
        EconomicCarryParameters(sma_period=10, exit_continuity_grace_bars=1)


def test_grace_zero_exactly_matches_complete_raw_regime_sequence() -> None:
    raw = (False, True, True, False, False, True, False, True)
    expected = tuple("ON" if value else "OFF" for value in raw)
    assert sequence(0, raw) == expected


def test_grace_one_delays_exit_by_exactly_one_consecutive_raw_off() -> None:
    assert sequence(1, (True, False, False)) == ("ON", "ON", "OFF")


def test_grace_two_delays_exit_by_exactly_two_consecutive_raw_offs() -> None:
    assert sequence(2, (True, False, False, False)) == (
        "ON",
        "ON",
        "ON",
        "OFF",
    )


def test_entry_is_immediate_for_every_grace() -> None:
    for value in (0, 1, 2, 100):
        assert sequence(value, (False, True)) == ("OFF", "ON")


def test_raw_on_resets_pending_exit_counter() -> None:
    item = runtime(2)
    state, count, _ = item.next_state(
        state="ON", consecutive_raw_off_count=0, raw_on=False
    )
    state, count, _ = item.next_state(
        state=state, consecutive_raw_off_count=count, raw_on=False
    )
    assert count == 2
    state, count, deferred = item.next_state(
        state=state, consecutive_raw_off_count=count, raw_on=True
    )
    assert (state, count, deferred) == ("ON", 0, False)


def test_exit_occurs_only_when_count_is_strictly_greater_than_grace() -> None:
    item = runtime(1)
    assert item.next_state(
        state="ON", consecutive_raw_off_count=0, raw_on=False
    ) == ("ON", 1, True)
    assert item.next_state(
        state="ON", consecutive_raw_off_count=1, raw_on=False
    ) == ("OFF", 0, False)


def test_sma_equality_is_raw_off_and_follows_grace() -> None:
    item = runtime(1)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    callback(item, context, "101", 0)
    callback(item, context, "100", 1)
    assert item.state_for("SPY", "ARCX") == "ON"
    assert item.consecutive_raw_off_count("SPY", "ARCX") == 1
    callback(item, context, "100", 2)
    assert item.state_for("SPY", "ARCX") == "OFF"


def test_target_mapping_emits_one_then_zero() -> None:
    item = runtime(1)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    callback(item, context, "101", 0)
    callback(item, context, "99", 1)
    callback(item, context, "99", 2)
    assert [intent.target_percent for intent in context.intents] == [
        Decimal("1"),
        Decimal("0"),
    ]
    assert [intent.side for intent in context.intents] == [Side.BUY, Side.SELL]


def test_deferral_diagnostics_count_episode_and_bars() -> None:
    item = runtime(2)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    callback(item, context, "101", 0)
    callback(item, context, "99", 1)
    callback(item, context, "99", 2)
    callback(item, context, "101", 3)
    callback(item, context, "99", 4)
    assert item.exit_deferral_count("SPY", "ARCX") == 2
    assert item.deferred_exit_bar_count("SPY", "ARCX") == 3


def test_warmup_does_not_advance_strategy_state() -> None:
    item = runtime(2)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    context.indicators.ready = False
    callback(item, context, "101", 0)
    assert item.state_for("SPY", "ARCX") == "OFF"
    context.indicators.ready = True
    callback(item, context, "101", 1)
    assert item.state_for("SPY", "ARCX") == "ON"


def test_symbol_state_and_counters_are_isolated() -> None:
    item = runtime(2)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    callback(item, context, "101", 0, "SPY")
    callback(item, context, "99", 1, "SPY")
    callback(item, context, "101", 0, "QQQ")
    assert item.consecutive_raw_off_count("SPY", "ARCX") == 1
    assert item.consecutive_raw_off_count("QQQ", "XNAS") == 0


def test_runtime_does_not_read_position_age_or_portfolio_state() -> None:
    item = runtime(1)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    callback(item, context, "101", 0)
    blocked = {
        "position_age",
        "entry_timestamp",
        "bars_since_entry",
        "pnl",
        "drawdown",
        "equity",
        "cost_state",
    }
    assert blocked.isdisjoint(EconomicCarryParameters.model_fields)


def test_runtime_api_cannot_consume_corporate_action_facts() -> None:
    signature = inspect.signature(EconomicCarryTrendFilterResearch.on_bar)
    assert tuple(signature.parameters) == ("self", "context", "bar")
    forbidden = {
        "ex_date",
        "record_date",
        "payment_date",
        "dividend_amount",
        "dividend_yield",
        "dividend_event_identity",
        "future_corporate_actions",
        "prior_dividend_profitability",
    }
    assert forbidden.isdisjoint(EconomicCarryParameters.model_fields)


def test_runtime_is_registered_under_independent_identity() -> None:
    registry = register_research_strategies(StrategyRuntimeRegistry())
    definition = registry.get(ECONOMIC_CARRY_CODE, ECONOMIC_CARRY_VERSION)
    assert definition.parameter_model is EconomicCarryParameters
    assert ECONOMIC_CARRY_CODE != "simple_trend_filter_target_percent"


def test_governed_specification_declares_only_two_parameters() -> None:
    specification = economic_carry_specification(strategy_id=UUID(int=4200))
    assert specification.runtime is not None
    assert specification.runtime.runtime_id == ECONOMIC_CARRY_CODE
    assert {parameter.name for parameter in specification.parameters} == {
        "sma_period",
        "exit_continuity_grace_bars",
    }
