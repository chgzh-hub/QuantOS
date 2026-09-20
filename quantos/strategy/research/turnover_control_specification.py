"""Governed specification for the independent M1-35 Turnover Control runtime."""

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

TURNOVER_CONTROL_CODE = "simple_trend_filter_turnover_hysteresis_target_percent"
TURNOVER_CONTROL_VERSION = "1.0.0"
TURNOVER_CONTROL_HYPOTHESIS = (
    "A structural turnover-control mechanism may reduce the economic drag of "
    "repeated transitions under unchanged cost assumptions."
)


def turnover_control_specification(
    *,
    strategy_id: UUID,
    turnover_hysteresis_band_bps: int = 0,
) -> StrategySpecification:
    return StrategySpecification(
        strategy_id=strategy_id,
        version=TURNOVER_CONTROL_VERSION,
        hypothesis=TURNOVER_CONTROL_HYPOTHESIS,
        universe=UniverseSpec(
            asset_types=(AssetType.ETF,),
            symbols=("SPY", "QQQ", "IWM"),
        ),
        frequency=FrequencySpec(bar=Timeframe.ONE_DAY),
        runtime=StrategyRuntimeSpec(
            runtime_id=TURNOVER_CONTROL_CODE,
            runtime_version=TURNOVER_CONTROL_VERSION,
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
                name="turnover_hysteresis_band_bps",
                parameter_type=StrategyParameterType.INTEGER,
                value=turnover_hysteresis_band_bps,
                minimum=Decimal("0"),
                description=(
                    "Runtime accepts non-negative integer bps; the formal M1-35 "
                    "Protocol freezes exactly 0, 25, and 50."
                ),
            ),
        ),
        entry_rules=(
            RuleSpec(
                rule_id="off_to_on_above_upper_sma5_hysteresis_threshold",
                description=(
                    "From OFF, enter ON only when close is strictly above the "
                    "Decimal upper threshold."
                ),
            ),
        ),
        exit_rules=(
            RuleSpec(
                rule_id="on_to_off_at_or_below_lower_sma5_hysteresis_threshold",
                description=(
                    "From ON, exit to OFF when close is at or below the Decimal "
                    "lower threshold."
                ),
            ),
        ),
        position_rules=(
            PositionSpec(
                rule_id="binary_target_percent_long_cash_only",
                description=(
                    "Map ON to TARGET_PERCENT=1 and OFF to 0 without partial "
                    "exposure, leverage, or shorting."
                ),
            ),
        ),
        risk_requirements=(
            RiskRequirementSpec(
                requirement_id="next_bar_close_execution_unchanged",
                description=(
                    "Every emitted target remains executable only at the next "
                    "eligible Bar close."
                ),
            ),
        ),
    )
