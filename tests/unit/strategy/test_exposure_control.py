"""Synthetic-only exact-semantics tests for the M1-31 runtime."""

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
    EXPOSURE_CONTROL_CODE,
    EXPOSURE_CONTROL_VERSION,
    ExposureControlParameters,
    ExposureControlTrendFilterResearch,
    exposure_control_specification,
    register_research_strategies,
)
from quantos.strategy.runtime import StrategyRuntimeRegistry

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
        self.strategy_id = UUID(int=31)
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


def runtime(value: str) -> ExposureControlTrendFilterResearch:
    return ExposureControlTrendFilterResearch(
        ExposureControlParameters(
            sma_period=5,
            on_state_target_percent=Decimal("1"),
            off_state_target_percent=Decimal(value),
        )
    )


def callback(
    item: ExposureControlTrendFilterResearch,
    context: FakeContext,
    close: str,
    index: int,
    symbol: str = "SPY",
) -> None:
    asyncio.run(item.on_bar(cast(BacktestContext, context), bar(close, index, symbol)))


@pytest.mark.parametrize(
    "value", (Decimal("-0.01"), Decimal("1"), Decimal("1.01"), 0.25, "0.25")
)
def test_runtime_ratio_rejects_invalid_or_nondeterministic_types(value: object) -> None:
    with pytest.raises(ValidationError):
        ExposureControlParameters.model_validate(
            {
                "sma_period": 5,
                "on_state_target_percent": Decimal("1"),
                "off_state_target_percent": value,
            }
        )


def test_runtime_supports_legal_ratio_beyond_formal_protocol() -> None:
    parameters = ExposureControlParameters(
        sma_period=5,
        on_state_target_percent=Decimal("1"),
        off_state_target_percent=Decimal("0.33"),
    )
    assert parameters.off_state_target_percent == Decimal("0.33")


def test_frozen_sma_and_on_target_cannot_change() -> None:
    with pytest.raises(ValidationError):
        ExposureControlParameters(
            sma_period=10,
            on_state_target_percent=Decimal("1"),
            off_state_target_percent=Decimal("0.25"),
        )
    with pytest.raises(ValidationError):
        ExposureControlParameters(
            sma_period=5,
            on_state_target_percent=Decimal("0.9"),
            off_state_target_percent=Decimal("0.25"),
        )


@pytest.mark.parametrize(
    ("candidate", "expected_off"),
    (("0", "0"), ("0.25", "0.25"), ("0.50", "0.50")),
)
def test_exact_on_off_mapping(candidate: str, expected_off: str) -> None:
    item = runtime(candidate)
    assert item.target_for_regime(raw_on=True) == Decimal("1")
    assert item.target_for_regime(raw_on=False) == Decimal(expected_off)


@pytest.mark.parametrize("candidate", ("0", "0.25", "0.50"))
def test_initial_off_immediately_emits_candidate_target(candidate: str) -> None:
    item = runtime(candidate)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    callback(item, context, "99", 0)
    assert [intent.target_percent for intent in context.intents] == [Decimal(candidate)]


def test_off_to_off_and_on_to_on_are_idempotent() -> None:
    item = runtime("0.25")
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    callback(item, context, "99", 0)
    callback(item, context, "98", 1)
    callback(item, context, "101", 2)
    callback(item, context, "102", 3)
    assert [intent.target_percent for intent in context.intents] == [
        Decimal("0.25"),
        Decimal("1"),
    ]


def test_on_to_off_is_partial_and_off_to_on_restores_one() -> None:
    item = runtime("0.50")
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    callback(item, context, "101", 0)
    callback(item, context, "99", 1)
    callback(item, context, "101", 2)
    assert [intent.target_percent for intent in context.intents] == [
        Decimal("1"),
        Decimal("0.50"),
        Decimal("1"),
    ]
    assert [intent.side for intent in context.intents] == [
        Side.BUY,
        Side.SELL,
        Side.BUY,
    ]


def test_no_persistence_holding_or_dynamic_state_leakage() -> None:
    item = runtime("0.25")
    blocked = {
        "confirmation_bars",
        "minimum_holding_bars",
        "volatility",
        "drawdown",
        "pnl",
    }
    assert blocked.isdisjoint(ExposureControlParameters.model_fields)
    assert not any(
        token in name.lower()
        for name in vars(item)
        for token in ("confirmation", "holding", "volatility", "drawdown", "pnl")
    )


def test_target_mapping_is_path_independent() -> None:
    item = runtime("0.25")
    before = item.target_for_regime(raw_on=False)
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    callback(item, context, "101", 0)
    callback(item, context, "99", 1)
    assert item.target_for_regime(raw_on=False) == before == Decimal("0.25")


def test_multi_symbol_idempotency_state_is_isolated() -> None:
    item = runtime("0.25")
    context = FakeContext()
    asyncio.run(item.on_start(cast(BacktestContext, context)))
    callback(item, context, "99", 0, "SPY")
    callback(item, context, "101", 0, "QQQ")
    callback(item, context, "98", 1, "SPY")
    callback(item, context, "102", 1, "QQQ")
    assert [(intent.symbol, intent.target_percent) for intent in context.intents] == [
        ("SPY", Decimal("0.25")),
        ("QQQ", Decimal("1")),
    ]


def test_runtime_is_explicitly_registered_under_a_new_identity() -> None:
    registry = register_research_strategies(StrategyRuntimeRegistry())
    definition = registry.get(EXPOSURE_CONTROL_CODE, EXPOSURE_CONTROL_VERSION)
    assert definition.parameter_model is ExposureControlParameters
    assert EXPOSURE_CONTROL_CODE != "simple_trend_filter_target_percent"


def test_governed_specification_declares_only_three_parameters() -> None:
    specification = exposure_control_specification(strategy_id=UUID(int=3100))
    assert specification.runtime is not None
    assert specification.runtime.runtime_id == EXPOSURE_CONTROL_CODE
    assert {parameter.name for parameter in specification.parameters} == {
        "sma_period",
        "on_state_target_percent",
        "off_state_target_percent",
    }
