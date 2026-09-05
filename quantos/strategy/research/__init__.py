"""Reviewed research-only runtimes; none are approved for live trading."""

from quantos.strategy.research.benchmark import (
    BuyAndHoldBenchmark,
    BuyAndHoldParameters,
)
from quantos.strategy.research.registry import (
    BUY_AND_HOLD_CODE,
    RESEARCH_RUNTIME_VERSION,
    SIMPLE_TREND_FILTER_CODE,
    register_research_strategies,
)
from quantos.strategy.research.specifications import (
    BUY_AND_HOLD_HYPOTHESIS,
    SIMPLE_TREND_FILTER_HYPOTHESIS,
    buy_and_hold_specification,
    simple_trend_filter_specification,
)
from quantos.strategy.research.trend_filter import (
    SimpleTrendFilterParameters,
    SimpleTrendFilterResearch,
)

__all__ = [
    "BUY_AND_HOLD_CODE",
    "BUY_AND_HOLD_HYPOTHESIS",
    "RESEARCH_RUNTIME_VERSION",
    "SIMPLE_TREND_FILTER_CODE",
    "SIMPLE_TREND_FILTER_HYPOTHESIS",
    "BuyAndHoldBenchmark",
    "BuyAndHoldParameters",
    "SimpleTrendFilterParameters",
    "SimpleTrendFilterResearch",
    "buy_and_hold_specification",
    "register_research_strategies",
    "simple_trend_filter_specification",
]
