"""Explicit registration of reviewed research-only runtimes."""

from quantos.strategy.research.assembly import (
    ASSEMBLY_RUNTIME_CODE,
    ASSEMBLY_RUNTIME_VERSION,
    StrategyAssemblyParameters,
    strategy_assembly_factory,
)
from quantos.strategy.research.benchmark import (
    BuyAndHoldParameters,
    buy_and_hold_factory,
)
from quantos.strategy.research.economic_carry import (
    EconomicCarryParameters,
    economic_carry_factory,
)
from quantos.strategy.research.economic_carry_specification import (
    ECONOMIC_CARRY_CODE,
    ECONOMIC_CARRY_VERSION,
)
from quantos.strategy.research.exposure_control import (
    ExposureControlParameters,
    exposure_control_factory,
)
from quantos.strategy.research.exposure_control_specification import (
    EXPOSURE_CONTROL_CODE,
    EXPOSURE_CONTROL_VERSION,
)
from quantos.strategy.research.holding_constraint import (
    HoldingConstraintParameters,
    holding_constraint_factory,
)
from quantos.strategy.research.holding_constraint_specification import (
    HOLDING_CONSTRAINT_CODE,
    HOLDING_CONSTRAINT_VERSION,
)
from quantos.strategy.research.signal_persistence import (
    PersistentTrendFilterParameters,
    persistent_trend_filter_factory,
)
from quantos.strategy.research.signal_persistence_specification import (
    PERSISTENT_TREND_FILTER_CODE,
    PERSISTENT_TREND_FILTER_VERSION,
)
from quantos.strategy.research.target_percent import (
    FullyInvestedBuyAndHoldParameters,
    SimpleTrendFilterTargetPercentParameters,
    fully_invested_buy_and_hold_factory,
    simple_trend_filter_target_percent_factory,
)
from quantos.strategy.research.trend_filter import (
    SimpleTrendFilterParameters,
    simple_trend_filter_factory,
)
from quantos.strategy.research.turnover_control import (
    TurnoverControlParameters,
    turnover_control_factory,
)
from quantos.strategy.research.turnover_control_specification import (
    TURNOVER_CONTROL_CODE,
    TURNOVER_CONTROL_VERSION,
)
from quantos.strategy.runtime import (
    StrategyHistoryRequirement,
    StrategyRuntimeCapabilities,
    StrategyRuntimeDefinition,
    StrategyRuntimeRegistry,
)

BUY_AND_HOLD_CODE = "buy_and_hold_benchmark"
FULLY_INVESTED_BUY_AND_HOLD_CODE = "fully_invested_buy_and_hold"
TARGET_PERCENT_TREND_FILTER_CODE = "simple_trend_filter_target_percent"
SIMPLE_TREND_FILTER_CODE = "simple_trend_filter"
RESEARCH_RUNTIME_VERSION = "1.0.0"


def register_research_strategies(
    registry: StrategyRuntimeRegistry,
) -> StrategyRuntimeRegistry:
    """Register trusted code explicitly; callers decide when to freeze."""
    registry.register(
        StrategyRuntimeDefinition(
            strategy_code=ASSEMBLY_RUNTIME_CODE,
            runtime_id=ASSEMBLY_RUNTIME_CODE,
            runtime_version=ASSEMBLY_RUNTIME_VERSION,
            parameter_schema_version=1,
            parameter_model=StrategyAssemblyParameters,
            factory=strategy_assembly_factory,
            capabilities=StrategyRuntimeCapabilities(
                supports_history=True,
                supports_indicators=True,
                emits_signals=True,
                emits_order_intents=True,
            ),
            history_requirement=StrategyHistoryRequirement(minimum_history_bars=0),
        )
    )
    registry.register(
        StrategyRuntimeDefinition(
            strategy_code=ECONOMIC_CARRY_CODE,
            runtime_id=ECONOMIC_CARRY_CODE,
            runtime_version=ECONOMIC_CARRY_VERSION,
            parameter_schema_version=1,
            parameter_model=EconomicCarryParameters,
            factory=economic_carry_factory,
            capabilities=StrategyRuntimeCapabilities(
                supports_history=True,
                supports_indicators=True,
                emits_signals=True,
                emits_order_intents=True,
            ),
            history_requirement=StrategyHistoryRequirement(minimum_history_bars=0),
        )
    )
    registry.register(
        StrategyRuntimeDefinition(
            strategy_code=TURNOVER_CONTROL_CODE,
            runtime_id=TURNOVER_CONTROL_CODE,
            runtime_version=TURNOVER_CONTROL_VERSION,
            parameter_schema_version=1,
            parameter_model=TurnoverControlParameters,
            factory=turnover_control_factory,
            capabilities=StrategyRuntimeCapabilities(
                supports_history=True,
                supports_indicators=True,
                emits_signals=True,
                emits_order_intents=True,
            ),
            history_requirement=StrategyHistoryRequirement(minimum_history_bars=0),
        )
    )
    registry.register(
        StrategyRuntimeDefinition(
            strategy_code=EXPOSURE_CONTROL_CODE,
            runtime_id=EXPOSURE_CONTROL_CODE,
            runtime_version=EXPOSURE_CONTROL_VERSION,
            parameter_schema_version=1,
            parameter_model=ExposureControlParameters,
            factory=exposure_control_factory,
            capabilities=StrategyRuntimeCapabilities(
                supports_history=True,
                supports_indicators=True,
                emits_signals=True,
                emits_order_intents=True,
            ),
            history_requirement=StrategyHistoryRequirement(minimum_history_bars=0),
        )
    )
    registry.register(
        StrategyRuntimeDefinition(
            strategy_code=HOLDING_CONSTRAINT_CODE,
            runtime_id=HOLDING_CONSTRAINT_CODE,
            runtime_version=HOLDING_CONSTRAINT_VERSION,
            parameter_schema_version=1,
            parameter_model=HoldingConstraintParameters,
            factory=holding_constraint_factory,
            capabilities=StrategyRuntimeCapabilities(
                supports_history=True,
                supports_indicators=True,
                emits_signals=True,
                emits_order_intents=True,
            ),
            history_requirement=StrategyHistoryRequirement(minimum_history_bars=0),
        )
    )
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
            history_requirement=StrategyHistoryRequirement(minimum_history_bars=0),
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
            history_requirement=StrategyHistoryRequirement(minimum_history_bars=0),
        )
    )
    registry.register(
        StrategyRuntimeDefinition(
            strategy_code=FULLY_INVESTED_BUY_AND_HOLD_CODE,
            runtime_id=FULLY_INVESTED_BUY_AND_HOLD_CODE,
            runtime_version=RESEARCH_RUNTIME_VERSION,
            parameter_schema_version=1,
            parameter_model=FullyInvestedBuyAndHoldParameters,
            factory=fully_invested_buy_and_hold_factory,
            capabilities=StrategyRuntimeCapabilities(
                supports_history=False,
                supports_indicators=False,
                emits_signals=True,
                emits_order_intents=True,
            ),
            history_requirement=StrategyHistoryRequirement(minimum_history_bars=0),
        )
    )
    registry.register(
        StrategyRuntimeDefinition(
            strategy_code=TARGET_PERCENT_TREND_FILTER_CODE,
            runtime_id=TARGET_PERCENT_TREND_FILTER_CODE,
            runtime_version=RESEARCH_RUNTIME_VERSION,
            parameter_schema_version=1,
            parameter_model=SimpleTrendFilterTargetPercentParameters,
            factory=simple_trend_filter_target_percent_factory,
            capabilities=StrategyRuntimeCapabilities(
                supports_history=True,
                supports_indicators=True,
                emits_signals=True,
                emits_order_intents=True,
            ),
            history_requirement=StrategyHistoryRequirement(minimum_history_bars=0),
        )
    )
    registry.register(
        StrategyRuntimeDefinition(
            strategy_code=PERSISTENT_TREND_FILTER_CODE,
            runtime_id=PERSISTENT_TREND_FILTER_CODE,
            runtime_version=PERSISTENT_TREND_FILTER_VERSION,
            parameter_schema_version=1,
            parameter_model=PersistentTrendFilterParameters,
            factory=persistent_trend_filter_factory,
            capabilities=StrategyRuntimeCapabilities(
                supports_history=True,
                supports_indicators=True,
                emits_signals=True,
                emits_order_intents=True,
            ),
            history_requirement=StrategyHistoryRequirement(minimum_history_bars=0),
        )
    )
    return registry
