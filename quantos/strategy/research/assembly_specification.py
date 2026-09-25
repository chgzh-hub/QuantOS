"""Governed specification for the M2 assembled target-percent runtime."""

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
from quantos.strategy.research.assembly import (
    ASSEMBLY_RUNTIME_CODE,
    ASSEMBLY_RUNTIME_VERSION,
)

ASSEMBLY_HYPOTHESIS = (
    "Under frozen H4 then H1 then H2 semantics, independently replicated "
    "mechanisms may form an integrity-safe and explainable assembled state machine."
)


def strategy_assembly_specification(*, strategy_id: UUID) -> StrategySpecification:
    return StrategySpecification(
        strategy_id=strategy_id,
        version=ASSEMBLY_RUNTIME_VERSION,
        hypothesis=ASSEMBLY_HYPOTHESIS,
        universe=UniverseSpec(
            asset_types=(AssetType.ETF,), symbols=("SPY", "QQQ", "IWM")
        ),
        frequency=FrequencySpec(bar=Timeframe.ONE_DAY),
        runtime=StrategyRuntimeSpec(
            runtime_id=ASSEMBLY_RUNTIME_CODE,
            runtime_version=ASSEMBLY_RUNTIME_VERSION,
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
                name="configuration_code",
                parameter_type=StrategyParameterType.STRING,
                value="C0",
                description="Exactly one frozen configuration from C0 through C4.",
            ),
        ),
        entry_rules=(
            RuleSpec(
                rule_id="h4_then_h1_entry",
                description=(
                    "H4 filters the raw SMA5 regime and H1 optionally confirms "
                    "the filtered OFF-to-ON request; H2 never delays entry."
                ),
            ),
        ),
        exit_rules=(
            RuleSpec(
                rule_id="h4_then_h1_then_h2_exit",
                description=(
                    "H4 filters, H1 optionally confirms, and H2 optionally gates "
                    "ON-to-OFF with a cancellable exit latch."
                ),
            ),
        ),
        position_rules=(
            PositionSpec(
                rule_id="final_state_binary_target",
                description="Final ON maps to 100% and final OFF maps to 0%.",
            ),
        ),
        risk_requirements=(
            RiskRequirementSpec(
                requirement_id="next_bar_close_cash_only",
                description=(
                    "Use NEXT_BAR_CLOSE, long-only cash-only execution without "
                    "leverage or shorting."
                ),
            ),
        ),
    )
