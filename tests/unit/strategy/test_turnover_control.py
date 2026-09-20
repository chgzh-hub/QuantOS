"""Synthetic-only exact-semantics tests for the M1-35 runtime."""

from __future__ import annotations

import asyncio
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
    TURNOVER_CONTROL_CODE,
    TURNOVER_CONTROL_VERSION,
    TurnoverControlParameters,
    TurnoverControlTrendFilterResearch,
    register_research_strategies,
    turnover_control_specification,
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
        self.strategy_id = UUID(int=35)
        self.strategy_version = "1.0.0"
        self.indicators = FixedIndicators()
        self.signals: list[Signal] = []
        self.intents: list[OrderIntent] = []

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


def runtime(value: int) -> TurnoverControlTrendFilterResearch:
    return TurnoverControlTrendFilterResearch(
        TurnoverControlParameters(
            sma_period=5,
            turnover_hysteresis_band_bps=value,
        )
    )


def callback(
    item: TurnoverControlTrendFilterResearch,
    context: FakeContext,
    close: str,
    index: int,
    symbol: str = "SPY",
) -> None:
    asyncio.run(
        item.on_bar(
            cast(BacktestContext, context),
            bar(close, index, symbol),
        )
    )


@pytest.mark.parametrize("value", (-1, 0.5, Decimal("25"), "25", True))
def test_runtime_rejects_negative_fractional_or_nonstrict_bps(value: object) -> None:
    with pytest.raises(ValidationError):
        TurnoverControlParameters.model_validate(
            {
                "sma_period": 5,
                "turnover_hysteresis_band_bps": value,
            }
        )


def test_runtime_supports_nonnegative_integer_beyond_formal_protocol() -> None:
    parameters = TurnoverControlParameters(
        sma_period=5,
        turnover_hysteresis_band_bps=75,
    )
    assert parameters.turnover_hysteresis_band_bps == 75


def test_sma_period_is_frozen_to_five() -> None:
    with pytest.raises(ValidationError, match="must remain five"):
        TurnoverControlParameters(
            sma_period=10,
            turnover_hysteresis_band_bps=25,
        )


@pytest.mark.parametrize(
    ("candidate", "upper", "lower"),
    (
        (0, "100", "100"),
        (25, "100.2500", "99.7500"),
        (50, "100.500", "99.500"),
    ),
)
def test_candidate_thresholds_use_exact_decimal(
    candidate: int,
    upper: str,
    lower: str,
) -> None:
    assert runtime(candidate).thresholds(Decimal("100")) == (
        Decimal(upper),
        Decimal(lower),
    )


def test_zero_band_complete_sequence_matches_baseline() -> None:
    item = runtime(0)
    rows = (
        Decimal("100"),
        Decimal("101"),
        Decimal("100"),
        Decimal("99"),
        Decimal("100.01"),
        Decimal("100"),
        Decimal("101"),
    )
    previous = "OFF"
    actual = []
    expected = []
    for close in rows:
        previous = item.next_regime(
            previous_regime=previous,  # type: ignore[arg-type]
            close=close,
            visible_sma5=Decimal("100"),
        )
        actual.append(previous)
        expected.append("ON" if close > Decimal("100") else "OFF")
    assert actual == expected
    assert actual[-1] == expected[-1]


def test_upper_equality_keeps_off_and_requires_strict_break() -> None:
    item = runtime(25)
    assert (
        item.next_regime(
            previous_regime="OFF",
            close=Decimal("100.2500"),
            visible_sma5=Decimal("100"),
        )
        == "OFF"
    )
    assert (
        item.next_regime(
            previous_regime="OFF",
            close=Decimal("100.2501"),
            visible_sma5=Decimal("100"),
        )
        == "ON"
    )


def test_lower_equality_turns_on_state_off() -> None:
    assert (
        runtime(25).next_regime(
            previous_regime="ON",
            close=Decimal("99.7500"),
            visible_sma5=Decimal("100"),
        )
        == "OFF"
    )


def test_deadband_preserves_previous_regime() -> None:
    item = runtime(50)
    assert (
        item.next_regime(
            previous_regime="OFF",
            close=Decimal("100"),
            visible_sma5=Decimal("100"),
        )
        == "OFF"
    )
    assert (
        item.next_regime(
            previous_regime="ON",
            close=Decimal("100"),
            visible_sma5=Decimal("100"),
        )
        == "ON"
    )


def test_warmup_does_not_advance_initial_off_state() -> None:
    item = runtime(25)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    context.indicators.ready = False
    callback(item, context, "101", 0)
    assert item.regime_for("SPY", "ARCX") == "OFF"
    context.indicators.ready = True
    callback(item, context, "101", 1)
    assert item.regime_for("SPY", "ARCX") == "ON"


def test_target_mapping_is_on_one_and_off_zero() -> None:
    item = runtime(25)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    callback(item, context, "101", 0)
    callback(item, context, "99", 1)
    assert [intent.target_percent for intent in context.intents] == [
        Decimal("1"),
        Decimal("0"),
    ]
    assert [intent.side for intent in context.intents] == [Side.BUY, Side.SELL]


def test_no_counters_holding_exposure_cost_or_portfolio_state() -> None:
    item = runtime(25)
    blocked = {
        "confirmation_bars",
        "minimum_holding_bars",
        "cooldown",
        "turnover_counter",
        "cost",
        "volatility",
        "exposure",
        "pnl",
        "equity",
    }
    assert blocked.isdisjoint(TurnoverControlParameters.model_fields)
    assert not any(
        token in name.lower()
        for name in vars(item)
        for token in (
            "confirmation",
            "holding",
            "cooldown",
            "cost",
            "volatility",
            "exposure",
            "pnl",
            "equity",
        )
    )


def test_multi_symbol_regime_state_is_isolated() -> None:
    item = runtime(50)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    callback(item, context, "101", 0, "SPY")
    callback(item, context, "100", 0, "QQQ")
    assert item.regime_for("SPY", "ARCX") == "ON"
    assert item.regime_for("QQQ", "XNAS") == "OFF"
    callback(item, context, "100", 1, "SPY")
    callback(item, context, "101", 1, "QQQ")
    assert item.regime_for("SPY", "ARCX") == "ON"
    assert item.regime_for("QQQ", "XNAS") == "ON"


def test_runtime_is_registered_under_independent_identity() -> None:
    registry = register_research_strategies(StrategyRuntimeRegistry())
    definition = registry.get(TURNOVER_CONTROL_CODE, TURNOVER_CONTROL_VERSION)
    assert definition.parameter_model is TurnoverControlParameters
    assert TURNOVER_CONTROL_CODE != "simple_trend_filter_target_percent"


def test_governed_specification_declares_only_two_parameters() -> None:
    specification = turnover_control_specification(strategy_id=UUID(int=3500))
    assert specification.runtime is not None
    assert specification.runtime.runtime_id == TURNOVER_CONTROL_CODE
    assert {parameter.name for parameter in specification.parameters} == {
        "sma_period",
        "turnover_hysteresis_band_bps",
    }
