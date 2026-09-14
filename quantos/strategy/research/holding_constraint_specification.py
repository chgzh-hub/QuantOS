"""Governed specification for the independent M1-24 runtime."""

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

HOLDING_CONSTRAINT_CODE = "simple_trend_filter_min_holding_target_percent"
HOLDING_CONSTRAINT_VERSION = "1.0.0"
HOLDING_CONSTRAINT_HYPOTHESIS = (
    "Without changing SMA5 entry or using Signal Persistence, a finite minimum "
    "holding constraint on a filled LONG position may reduce premature exits, "
    "short round trips, turnover, and modeled execution cost, but may delay a "
    "valid exit and increase downside exposure."
)


def holding_constraint_specification(
    *, strategy_id: UUID, minimum_holding_bars: int = 0
) -> StrategySpecification:
    return StrategySpecification(
        strategy_id=strategy_id,
        version=HOLDING_CONSTRAINT_VERSION,
        hypothesis=HOLDING_CONSTRAINT_HYPOTHESIS,
        universe=UniverseSpec(
            asset_types=(AssetType.ETF,), symbols=("SPY", "QQQ", "IWM")
        ),
        frequency=FrequencySpec(bar=Timeframe.ONE_DAY),
        runtime=StrategyRuntimeSpec(
            runtime_id=HOLDING_CONSTRAINT_CODE,
            runtime_version=HOLDING_CONSTRAINT_VERSION,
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
                name="minimum_holding_bars",
                parameter_type=StrategyParameterType.INTEGER,
                value=minimum_holding_bars,
                minimum=Decimal("0"),
                maximum=Decimal("3"),
            ),
        ),
        entry_rules=(
            RuleSpec(
                rule_id="unchanged_close_above_sma_entry",
                description="When flat and close > visible SMA5, target 100%.",
            ),
        ),
        exit_rules=(
            RuleSpec(
                rule_id="minimum_holding_exit_eligibility_gate",
                description=(
                    "Discard raw OFF exits before the filled position reaches the "
                    "minimum formal post-entry evaluation-bar count."
                ),
            ),
        ),
        position_rules=(
            PositionSpec(
                rule_id="target_percent_long_cash_only",
                description="Use only target allocations 0 or 1 without leverage.",
            ),
        ),
        risk_requirements=(
            RiskRequirementSpec(
                requirement_id="next_bar_close",
                description=(
                    "An eligible intent remains executable only on a later Bar."
                ),
            ),
        ),
    )
