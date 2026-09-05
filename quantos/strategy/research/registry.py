"""Explicit registration of the two reviewed M1-01 research runtimes."""

from quantos.strategy.research.benchmark import (
    BuyAndHoldParameters,
    buy_and_hold_factory,
)
from quantos.strategy.research.trend_filter import (
    SimpleTrendFilterParameters,
    simple_trend_filter_factory,
)
from quantos.strategy.runtime import (
    StrategyHistoryRequirement,
    StrategyRuntimeCapabilities,
    StrategyRuntimeDefinition,
    StrategyRuntimeRegistry,
)

BUY_AND_HOLD_CODE = "buy_and_hold_benchmark"
SIMPLE_TREND_FILTER_CODE = "simple_trend_filter"
RESEARCH_RUNTIME_VERSION = "1.0.0"


def register_research_strategies(
    registry: StrategyRuntimeRegistry,
) -> StrategyRuntimeRegistry:
    """Register trusted code explicitly; callers decide when to freeze."""
    registry.register(
        StrategyRuntimeDefinition(
            strategy_code=BUY_AND_HOLD_CODE,
            runtime_id=BUY_AND_HOLD_CODE,
            runtime_version=RESEARCH_RUNTIME_VERSION,
            parameter_schema_version=1,
            parameter_model=BuyAndHoldParameters,
            factory=buy_and_hold_factory,
            capabilities=StrategyRuntimeCapabilities(
                supports_history=False,
                supports_indicators=False,
                emits_signals=True,
                emits_order_intents=True,
            ),
            history_requirement=StrategyHistoryRequirement(
                minimum_history_bars=0
            ),
        )
    )
    registry.register(
        StrategyRuntimeDefinition(
            strategy_code=SIMPLE_TREND_FILTER_CODE,
            runtime_id=SIMPLE_TREND_FILTER_CODE,
            runtime_version=RESEARCH_RUNTIME_VERSION,
            parameter_schema_version=1,
            parameter_model=SimpleTrendFilterParameters,
            factory=simple_trend_filter_factory,
            capabilities=StrategyRuntimeCapabilities(
                supports_history=True,
                supports_indicators=True,
                emits_signals=True,
                emits_order_intents=True,
            ),
            history_requirement=StrategyHistoryRequirement(
                minimum_history_bars=0
            ),
        )
    )
    return registry
