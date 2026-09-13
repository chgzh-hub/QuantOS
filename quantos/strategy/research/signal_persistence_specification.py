"""Governed specification for the M1-18 parameterized runtime."""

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

PERSISTENT_TREND_FILTER_CODE = "simple_trend_filter_persistent_target_percent"
PERSISTENT_TREND_FILTER_VERSION = "1.0.0"


def persistent_trend_filter_specification(
    *, strategy_id: UUID, confirmation_bars: int = 1
) -> StrategySpecification:
    return StrategySpecification(
        strategy_id=strategy_id,
        version=PERSISTENT_TREND_FILTER_VERSION,
        hypothesis=(
            "Requiring a changed SMA5 raw regime to persist for a small fixed number "
            "of evaluation callbacks may reduce whipsaw and execution cost, while "
            "possibly delaying entry or exit."
        ),
        universe=UniverseSpec(
            asset_types=(AssetType.ETF,), symbols=("SPY", "QQQ", "IWM")
        ),
        frequency=FrequencySpec(bar=Timeframe.ONE_DAY),
        runtime=StrategyRuntimeSpec(
            runtime_id=PERSISTENT_TREND_FILTER_CODE,
            runtime_version=PERSISTENT_TREND_FILTER_VERSION,
            parameter_schema_version=1,
        ),
        parameters=(
            ParameterSpec(
                name="sma_period",
                parameter_type=StrategyParameterType.INTEGER,
                value=5,
                minimum=Decimal("5"),
                maximum=Decimal("5"),
            ),
            ParameterSpec(
                name="target_percent",
                parameter_type=StrategyParameterType.DECIMAL,
                value=Decimal("1"),
                minimum=Decimal("1"),
                maximum=Decimal("1"),
            ),
            ParameterSpec(
                name="confirmation_bars",
                parameter_type=StrategyParameterType.INTEGER,
                value=confirmation_bars,
                minimum=Decimal("1"),
                maximum=Decimal("3"),
            ),
        ),
        entry_rules=(
            RuleSpec(
                rule_id="persistent_close_above_sma",
                description="Confirm ON for N consecutive evaluation callbacks.",
            ),
        ),
        exit_rules=(
            RuleSpec(
                rule_id="persistent_close_at_or_below_sma",
                description="Confirm OFF for N consecutive evaluation callbacks.",
            ),
        ),
        position_rules=(
            PositionSpec(
                rule_id="target_percent_long_cash_only",
                description="Request only target allocations 0 or 1.",
            ),
        ),
        risk_requirements=(
            RiskRequirementSpec(
                requirement_id="next_bar_close",
                description="Intent remains eligible no earlier than next Bar close.",
            ),
        ),
    )
