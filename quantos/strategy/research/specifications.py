"""Typed M1-01 specifications matching the reviewed research runtimes."""

from decimal import Decimal
from uuid import UUID

from quantos.core.enums import AssetType, StrategyParameterType, Timeframe
from quantos.core.models import (
    FrequencySpec,
    ParameterSpec,
    PositionSpec,
    RiskRequirementSpec,
    RuleSpec,
    StrategyRuntimeSpec,
    StrategySpecification,
    UniverseSpec,
)
from quantos.strategy.research.registry import (
    BUY_AND_HOLD_CODE,
    RESEARCH_RUNTIME_VERSION,
    SIMPLE_TREND_FILTER_CODE,
)

BUY_AND_HOLD_HYPOTHESIS = (
    "A fixed-quantity first-entry-and-hold run provides a transparent mechanism "
    "benchmark under the same simulation assumptions."
)
SIMPLE_TREND_FILTER_HYPOTHESIS = (
    "Holding long when current close is above the visible N-Bar simple moving "
    "average, and exiting when close is at or below it, may reduce downside "
    "exposure in some trending markets."
)


def buy_and_hold_specification(
    *,
    strategy_id: UUID,
    quantity: Decimal = Decimal("1"),
    version: str = "1.0.0",
    symbols: tuple[str, ...] = ("TEST_A",),
) -> StrategySpecification:
    """Create the fixed, non-executable benchmark declaration."""
    return StrategySpecification(
        strategy_id=strategy_id,
        version=version,
        hypothesis=BUY_AND_HOLD_HYPOTHESIS,
        universe=UniverseSpec(asset_types=(AssetType.ETF,), symbols=symbols),
        frequency=FrequencySpec(bar=Timeframe.ONE_DAY),
        runtime=StrategyRuntimeSpec(
            runtime_id=BUY_AND_HOLD_CODE,
            runtime_version=RESEARCH_RUNTIME_VERSION,
            parameter_schema_version=1,
        ),
        parameters=(
            ParameterSpec(
                name="quantity",
                parameter_type=StrategyParameterType.DECIMAL,
                value=quantity,
                minimum=Decimal("0"),
            ),
        ),
        entry_rules=(
            RuleSpec(
                rule_id="first_tradable_bar",
                description="Emit one fixed-quantity BUY Intent on first evaluation.",
            ),
        ),
        exit_rules=(
            RuleSpec(
                rule_id="hold_to_end",
                description="Do not emit an automatic SELL Intent.",
            ),
        ),
        position_rules=(
            PositionSpec(
                rule_id="fixed_quantity_long_only",
                description="Use the declared quantity with no leverage or shorting.",
            ),
        ),
        risk_requirements=(
            RiskRequirementSpec(
                requirement_id="normal_backtest_risk",
                description="Use the standard BacktestRiskGate without bypass.",
            ),
        ),
    )


def simple_trend_filter_specification(
    *,
    strategy_id: UUID,
    sma_period: int = 3,
    quantity: Decimal = Decimal("1"),
    version: str = "1.0.0",
    symbols: tuple[str, ...] = ("TEST_A",),
) -> StrategySpecification:
    """Create the fixed price-above-SMA research declaration."""
    return StrategySpecification(
        strategy_id=strategy_id,
        version=version,
        hypothesis=SIMPLE_TREND_FILTER_HYPOTHESIS,
        universe=UniverseSpec(asset_types=(AssetType.ETF,), symbols=symbols),
        frequency=FrequencySpec(bar=Timeframe.ONE_DAY),
        runtime=StrategyRuntimeSpec(
            runtime_id=SIMPLE_TREND_FILTER_CODE,
            runtime_version=RESEARCH_RUNTIME_VERSION,
            parameter_schema_version=1,
        ),
        parameters=(
            ParameterSpec(
                name="sma_period",
                parameter_type=StrategyParameterType.INTEGER,
                value=sma_period,
                minimum=Decimal("2"),
            ),
            ParameterSpec(
                name="quantity",
                parameter_type=StrategyParameterType.DECIMAL,
                value=quantity,
                minimum=Decimal("0"),
            ),
        ),
        entry_rules=(
            RuleSpec(
                rule_id="close_above_sma",
                description="When flat and SMA ready, BUY if close is above SMA.",
            ),
        ),
        exit_rules=(
            RuleSpec(
                rule_id="close_at_or_below_sma",
                description="When long and SMA ready, SELL all if close <= SMA.",
            ),
        ),
        position_rules=(
            PositionSpec(
                rule_id="fixed_quantity_long_only",
                description="Enter the declared quantity and exit the full position.",
            ),
        ),
        risk_requirements=(
            RiskRequirementSpec(
                requirement_id="next_bar_close_unlevered",
                description="Use next-Bar close, cash-only, unlevered simulation.",
            ),
        ),
    )
