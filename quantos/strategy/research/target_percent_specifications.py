"""Governed specifications for M1-11 target-allocation runtimes."""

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
    FULLY_INVESTED_BUY_AND_HOLD_CODE,
    RESEARCH_RUNTIME_VERSION,
    TARGET_PERCENT_TREND_FILTER_CODE,
)

FULLY_INVESTED_BUY_AND_HOLD_HYPOTHESIS = (
    "A one-time 100% target-allocation buy-and-hold run provides a transparent "
    "cash-only portfolio benchmark without automatic dividend reinvestment."
)
TARGET_PERCENT_TREND_FILTER_HYPOTHESIS = (
    "The unchanged close-above-visible-SMA rule expressed through target allocation "
    "can be evaluated without fixed-quantity capital underdeployment."
)


def fully_invested_buy_and_hold_specification(
    *,
    strategy_id: UUID,
    version: str = "1.0.0",
    symbols: tuple[str, ...] = ("TEST_A",),
) -> StrategySpecification:
    return StrategySpecification(
        strategy_id=strategy_id,
        version=version,
        hypothesis=FULLY_INVESTED_BUY_AND_HOLD_HYPOTHESIS,
        universe=UniverseSpec(asset_types=(AssetType.ETF,), symbols=symbols),
        frequency=FrequencySpec(bar=Timeframe.ONE_DAY),
        runtime=StrategyRuntimeSpec(
            runtime_id=FULLY_INVESTED_BUY_AND_HOLD_CODE,
            runtime_version=RESEARCH_RUNTIME_VERSION,
            parameter_schema_version=1,
        ),
        parameters=(),
        entry_rules=(
            RuleSpec(
                rule_id="first_tradable_bar_target_full",
                description="Emit TARGET_PERCENT=1 once on first evaluation.",
            ),
        ),
        exit_rules=(
            RuleSpec(
                rule_id="hold_without_drip",
                description="Hold without automatic sell, rebalance, or DRIP.",
            ),
        ),
        position_rules=(
            PositionSpec(
                rule_id="target_full_cash_only",
                description="Target 100% but retain legal cash remainder after costs.",
            ),
        ),
        risk_requirements=(
            RiskRequirementSpec(
                requirement_id="execution_time_sizing",
                description="Risk first, then size at the eligible execution Bar.",
            ),
        ),
    )


def simple_trend_filter_target_percent_specification(
    *,
    strategy_id: UUID,
    sma_period: int = 5,
    target_percent: Decimal = Decimal("1"),
    version: str = "1.0.0",
    symbols: tuple[str, ...] = ("TEST_A",),
) -> StrategySpecification:
    return StrategySpecification(
        strategy_id=strategy_id,
        version=version,
        hypothesis=TARGET_PERCENT_TREND_FILTER_HYPOTHESIS,
        universe=UniverseSpec(asset_types=(AssetType.ETF,), symbols=symbols),
        frequency=FrequencySpec(bar=Timeframe.ONE_DAY),
        runtime=StrategyRuntimeSpec(
            runtime_id=TARGET_PERCENT_TREND_FILTER_CODE,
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
                name="target_percent",
                parameter_type=StrategyParameterType.DECIMAL,
                value=target_percent,
                minimum=Decimal("0"),
                maximum=Decimal("1"),
            ),
        ),
        entry_rules=(
            RuleSpec(
                rule_id="close_above_sma_target_percent",
                description="When flat and SMA ready, request target allocation.",
            ),
        ),
        exit_rules=(
            RuleSpec(
                rule_id="close_at_or_below_sma_target_flat",
                description="When long and close <= SMA, request TARGET_PERCENT=0.",
            ),
        ),
        position_rules=(
            PositionSpec(
                rule_id="target_percent_long_cash_only",
                description="Use only 0..1 allocation with no leverage or shorting.",
            ),
        ),
        risk_requirements=(
            RiskRequirementSpec(
                requirement_id="next_bar_exact_affordability",
                description="Size after Risk at next-Bar fill price and exact costs.",
            ),
        ),
    )
