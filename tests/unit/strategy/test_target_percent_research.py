"""Governed identity and parameter tests for M1-11 research runtimes."""

from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from quantos.strategy.research import (
    BUY_AND_HOLD_CODE,
    FULLY_INVESTED_BUY_AND_HOLD_CODE,
    SIMPLE_TREND_FILTER_CODE,
    TARGET_PERCENT_TREND_FILTER_CODE,
    FullyInvestedBuyAndHoldParameters,
    SimpleTrendFilterTargetPercentParameters,
    fully_invested_buy_and_hold_specification,
    register_research_strategies,
    simple_trend_filter_target_percent_specification,
)
from quantos.strategy.runtime import StrategyRuntimeRegistry


def test_new_runtime_identities_do_not_replace_historical_runtimes() -> None:
    registry = register_research_strategies(StrategyRuntimeRegistry())

    assert registry.get(BUY_AND_HOLD_CODE, "1.0.0").runtime_id == (
        "buy_and_hold_benchmark"
    )
    assert registry.get(SIMPLE_TREND_FILTER_CODE, "1.0.0").runtime_id == (
        "simple_trend_filter"
    )
    assert (
        registry.get(FULLY_INVESTED_BUY_AND_HOLD_CODE, "1.0.0").runtime_id
        == "fully_invested_buy_and_hold"
    )
    assert registry.get(TARGET_PERCENT_TREND_FILTER_CODE, "1.0.0").runtime_id == (
        "simple_trend_filter_target_percent"
    )


def test_target_runtime_parameters_are_strict_and_have_no_quantity_ambiguity() -> None:
    parameters = SimpleTrendFilterTargetPercentParameters(
        sma_period=5,
        target_percent=Decimal("1"),
    )
    assert parameters.target_percent == Decimal("1")
    assert "quantity" not in SimpleTrendFilterTargetPercentParameters.model_fields
    assert FullyInvestedBuyAndHoldParameters().model_dump() == {}

    with pytest.raises(ValidationError):
        SimpleTrendFilterTargetPercentParameters(
            sma_period=5,
            target_percent=Decimal("1.01"),
        )
    with pytest.raises(ValidationError):
        SimpleTrendFilterTargetPercentParameters.model_validate(
            {"sma_period": 5, "target_percent": 1.0}
        )


def test_target_specifications_lock_range_and_distinct_runtime_identity() -> None:
    benchmark = fully_invested_buy_and_hold_specification(strategy_id=uuid4())
    trend = simple_trend_filter_target_percent_specification(
        strategy_id=uuid4(),
        sma_period=5,
        target_percent=Decimal("1"),
    )

    assert benchmark.runtime is not None
    assert trend.runtime is not None
    assert benchmark.runtime.runtime_id == FULLY_INVESTED_BUY_AND_HOLD_CODE
    assert benchmark.parameters == ()
    assert trend.runtime.runtime_id == TARGET_PERCENT_TREND_FILTER_CODE
    assert {item.name for item in trend.parameters} == {
        "sma_period",
        "target_percent",
    }
    target = next(item for item in trend.parameters if item.name == "target_percent")
    assert target.minimum == Decimal("0")
    assert target.maximum == Decimal("1")
