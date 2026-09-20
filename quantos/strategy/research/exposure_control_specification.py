"""Governed specification for the independent M1-31 Exposure Control runtime."""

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

EXPOSURE_CONTROL_CODE = "simple_trend_filter_exposure_control_target_percent"
EXPOSURE_CONTROL_VERSION = "1.0.0"
EXPOSURE_CONTROL_HYPOTHESIS = (
    "A predeclared exposure-control mechanism may preserve some risk reduction "
    "while making the opportunity cost of cash explicit."
)


def exposure_control_specification(
    *, strategy_id: UUID, off_state_target_percent: Decimal = Decimal("0")
) -> StrategySpecification:
    return StrategySpecification(
        strategy_id=strategy_id,
        version=EXPOSURE_CONTROL_VERSION,
        hypothesis=EXPOSURE_CONTROL_HYPOTHESIS,
        universe=UniverseSpec(
            asset_types=(AssetType.ETF,), symbols=("SPY", "QQQ", "IWM")
        ),
        frequency=FrequencySpec(bar=Timeframe.ONE_DAY),
        runtime=StrategyRuntimeSpec(
            runtime_id=EXPOSURE_CONTROL_CODE,
            runtime_version=EXPOSURE_CONTROL_VERSION,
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
                name="on_state_target_percent",
                parameter_type=StrategyParameterType.DECIMAL,
                value=Decimal("1"),
                minimum=Decimal("1"),
                maximum=Decimal("1"),
            ),
            ParameterSpec(
                name="off_state_target_percent",
                parameter_type=StrategyParameterType.DECIMAL,
                value=off_state_target_percent,
                minimum=Decimal("0"),
                maximum=Decimal("1"),
                description="Runtime requires 0 <= value < 1.",
            ),
        ),
        entry_rules=(
            RuleSpec(
                rule_id="raw_sma5_regime_to_target",
                description=("Map close > visible SMA5 to target 1 and OFF otherwise."),
            ),
        ),
        exit_rules=(
            RuleSpec(
                rule_id="off_regime_fixed_exposure_floor",
                description=("Map every raw OFF state to the fixed off-state target."),
            ),
        ),
        position_rules=(
            PositionSpec(
                rule_id="fixed_two_state_target_percent",
                description=(
                    "Use fixed 0..1 target allocation without leverage or shorting."
                ),
            ),
        ),
        risk_requirements=(
            RiskRequirementSpec(
                requirement_id="next_bar_close",
                description="Every emitted target remains executable only later.",
            ),
        ),
    )
