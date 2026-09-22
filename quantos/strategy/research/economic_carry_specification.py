"""Governed specification for the M1-42 Economic Carry research runtime."""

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

ECONOMIC_CARRY_CODE = "simple_trend_filter_exit_continuity_grace_target_percent"
ECONOMIC_CARRY_VERSION = "1.0.0"
ECONOMIC_CARRY_HYPOTHESIS = (
    "Holding continuity may increase incidental dividend entitlement, but "
    "economic carry should remain an accounting outcome rather than a "
    "return-optimization target."
)


def economic_carry_specification(
    *, strategy_id: UUID, exit_continuity_grace_bars: int = 0
) -> StrategySpecification:
    return StrategySpecification(
        strategy_id=strategy_id,
        version=ECONOMIC_CARRY_VERSION,
        hypothesis=ECONOMIC_CARRY_HYPOTHESIS,
        universe=UniverseSpec(
            asset_types=(AssetType.ETF,), symbols=("SPY", "QQQ", "IWM")
        ),
        frequency=FrequencySpec(bar=Timeframe.ONE_DAY),
        runtime=StrategyRuntimeSpec(
            runtime_id=ECONOMIC_CARRY_CODE,
            runtime_version=ECONOMIC_CARRY_VERSION,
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
                name="exit_continuity_grace_bars",
                parameter_type=StrategyParameterType.INTEGER,
                value=exit_continuity_grace_bars,
                minimum=Decimal("0"),
                maximum=Decimal("2"),
                description=(
                    "Exit-only consecutive RAW_OFF grace. The M1-42 Protocol "
                    "freezes exactly 0, 1, and 2."
                ),
            ),
        ),
        entry_rules=(
            RuleSpec(
                rule_id="unchanged_immediate_raw_on_entry",
                description=(
                    "From OFF, close strictly above visible SMA5 enters ON "
                    "immediately without grace or confirmation."
                ),
            ),
        ),
        exit_rules=(
            RuleSpec(
                rule_id="exit_after_consecutive_raw_off_count_exceeds_grace",
                description=(
                    "From ON, exit only after the consecutive close-at-or-below-"
                    "SMA5 count strictly exceeds the frozen grace."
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
                requirement_id="corporate_action_blind_next_bar_close",
                description=(
                    "Runtime uses only visible price/SMA state and emits targets "
                    "for NEXT_BAR_CLOSE; Corporate Action facts are unavailable."
                ),
            ),
        ),
    )
