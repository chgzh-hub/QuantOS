"""Reviewed research-only runtimes; none are approved for live trading."""

from quantos.strategy.research.assembly import (
    ASSEMBLY_RUNTIME_CODE,
    ASSEMBLY_RUNTIME_VERSION,
    StrategyAssemblyParameters,
    StrategyAssemblyTrendFilterResearch,
)
from quantos.strategy.research.assembly_specification import (
    ASSEMBLY_HYPOTHESIS,
    strategy_assembly_specification,
)
from quantos.strategy.research.benchmark import (
    BuyAndHoldBenchmark,
    BuyAndHoldParameters,
)
from quantos.strategy.research.economic_carry import (
    FORMAL_ECONOMIC_CARRY_CANDIDATES,
    EconomicCarryParameters,
    EconomicCarryTrendFilterResearch,
)
from quantos.strategy.research.economic_carry_specification import (
    ECONOMIC_CARRY_CODE,
    ECONOMIC_CARRY_HYPOTHESIS,
    ECONOMIC_CARRY_VERSION,
    economic_carry_specification,
)
from quantos.strategy.research.exposure_control import (
    FORMAL_EXPOSURE_CONTROL_CANDIDATES,
    ExposureControlParameters,
    ExposureControlTrendFilterResearch,
)
from quantos.strategy.research.exposure_control_specification import (
    EXPOSURE_CONTROL_CODE,
    EXPOSURE_CONTROL_HYPOTHESIS,
    EXPOSURE_CONTROL_VERSION,
    exposure_control_specification,
)
from quantos.strategy.research.holding_constraint import (
    HoldingConstraintParameters,
    HoldingConstraintTrendFilterResearch,
)
from quantos.strategy.research.holding_constraint_specification import (
    HOLDING_CONSTRAINT_CODE,
    HOLDING_CONSTRAINT_HYPOTHESIS,
    HOLDING_CONSTRAINT_VERSION,
    holding_constraint_specification,
)
from quantos.strategy.research.registry import (
    BUY_AND_HOLD_CODE,
    FULLY_INVESTED_BUY_AND_HOLD_CODE,
    RESEARCH_RUNTIME_VERSION,
    SIMPLE_TREND_FILTER_CODE,
    TARGET_PERCENT_TREND_FILTER_CODE,
    register_research_strategies,
)
from quantos.strategy.research.signal_persistence import (
    PersistentTrendFilterParameters,
    PersistentTrendFilterResearch,
)
from quantos.strategy.research.signal_persistence_specification import (
    PERSISTENT_TREND_FILTER_CODE,
    PERSISTENT_TREND_FILTER_VERSION,
    persistent_trend_filter_specification,
)
from quantos.strategy.research.specifications import (
    BUY_AND_HOLD_HYPOTHESIS,
    SIMPLE_TREND_FILTER_HYPOTHESIS,
    buy_and_hold_specification,
    simple_trend_filter_specification,
)
from quantos.strategy.research.target_percent import (
    FullyInvestedBuyAndHoldBenchmark,
    FullyInvestedBuyAndHoldParameters,
    SimpleTrendFilterTargetPercentParameters,
    SimpleTrendFilterTargetPercentResearch,
)
from quantos.strategy.research.target_percent_specifications import (
    FULLY_INVESTED_BUY_AND_HOLD_HYPOTHESIS,
    TARGET_PERCENT_TREND_FILTER_HYPOTHESIS,
    fully_invested_buy_and_hold_specification,
    simple_trend_filter_target_percent_specification,
)
from quantos.strategy.research.trend_filter import (
    SimpleTrendFilterParameters,
    SimpleTrendFilterResearch,
)
from quantos.strategy.research.turnover_control import (
    FORMAL_TURNOVER_CONTROL_CANDIDATES,
    TurnoverControlParameters,
    TurnoverControlTrendFilterResearch,
)
from quantos.strategy.research.turnover_control_specification import (
    TURNOVER_CONTROL_CODE,
    TURNOVER_CONTROL_HYPOTHESIS,
    TURNOVER_CONTROL_VERSION,
    turnover_control_specification,
)

__all__ = [
    "ASSEMBLY_HYPOTHESIS",
    "ASSEMBLY_RUNTIME_CODE",
    "ASSEMBLY_RUNTIME_VERSION",
    "BUY_AND_HOLD_CODE",
    "BUY_AND_HOLD_HYPOTHESIS",
    "ECONOMIC_CARRY_CODE",
    "ECONOMIC_CARRY_HYPOTHESIS",
    "ECONOMIC_CARRY_VERSION",
    "EconomicCarryParameters",
    "EconomicCarryTrendFilterResearch",
    "EXPOSURE_CONTROL_CODE",
    "EXPOSURE_CONTROL_HYPOTHESIS",
    "EXPOSURE_CONTROL_VERSION",
    "FORMAL_ECONOMIC_CARRY_CANDIDATES",
    "FORMAL_EXPOSURE_CONTROL_CANDIDATES",
    "FULLY_INVESTED_BUY_AND_HOLD_CODE",
    "FULLY_INVESTED_BUY_AND_HOLD_HYPOTHESIS",
    "HOLDING_CONSTRAINT_CODE",
    "HOLDING_CONSTRAINT_HYPOTHESIS",
    "HOLDING_CONSTRAINT_VERSION",
    "RESEARCH_RUNTIME_VERSION",
    "SIMPLE_TREND_FILTER_CODE",
    "SIMPLE_TREND_FILTER_HYPOTHESIS",
    "TARGET_PERCENT_TREND_FILTER_CODE",
    "TARGET_PERCENT_TREND_FILTER_HYPOTHESIS",
    "BuyAndHoldBenchmark",
    "BuyAndHoldParameters",
    "ExposureControlParameters",
    "ExposureControlTrendFilterResearch",
    "FullyInvestedBuyAndHoldBenchmark",
    "FullyInvestedBuyAndHoldParameters",
    "FORMAL_TURNOVER_CONTROL_CANDIDATES",
    "TURNOVER_CONTROL_CODE",
    "TURNOVER_CONTROL_HYPOTHESIS",
    "TURNOVER_CONTROL_VERSION",
    "TurnoverControlParameters",
    "TurnoverControlTrendFilterResearch",
    "turnover_control_specification",
    "HoldingConstraintParameters",
    "HoldingConstraintTrendFilterResearch",
    "StrategyAssemblyParameters",
    "StrategyAssemblyTrendFilterResearch",
    "SimpleTrendFilterParameters",
    "SimpleTrendFilterResearch",
    "PersistentTrendFilterParameters",
    "PersistentTrendFilterResearch",
    "PERSISTENT_TREND_FILTER_CODE",
    "PERSISTENT_TREND_FILTER_VERSION",
    "persistent_trend_filter_specification",
    "SimpleTrendFilterTargetPercentParameters",
    "SimpleTrendFilterTargetPercentResearch",
    "buy_and_hold_specification",
    "economic_carry_specification",
    "exposure_control_specification",
    "fully_invested_buy_and_hold_specification",
    "holding_constraint_specification",
    "register_research_strategies",
    "strategy_assembly_specification",
    "simple_trend_filter_specification",
    "simple_trend_filter_target_percent_specification",
]
