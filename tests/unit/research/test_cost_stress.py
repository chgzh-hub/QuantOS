"""Predeclared immutable transaction-cost stress protocol tests."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from quantos.backtest import (
    CommissionModelType,
    CommissionSpec,
    ExecutionCostConfig,
    SlippageModelType,
    SlippageSpec,
)
from quantos.research import (
    ResearchCostScenario,
    ResearchCostScenarioSet,
    ResearchCostScenarioType,
)


def cost(rate: str, bps: str) -> ExecutionCostConfig:
    return ExecutionCostConfig(
        commission=CommissionSpec(
            model_type=CommissionModelType.PROPORTIONAL,
            rate=Decimal(rate),
        ),
        slippage=SlippageSpec(
            model_type=SlippageModelType.BPS,
            bps=Decimal(bps),
        ),
    )


def scenario_set() -> ResearchCostScenarioSet:
    return ResearchCostScenarioSet(
        zero=ResearchCostScenario.create(
            ResearchCostScenarioType.ZERO, ExecutionCostConfig.zero()
        ),
        base=ResearchCostScenario.create(
            ResearchCostScenarioType.BASE, cost("0.001", "5")
        ),
        adverse=ResearchCostScenario.create(
            ResearchCostScenarioType.ADVERSE, cost("0.002", "20")
        ),
    )


def test_valid_scenarios_have_fixed_order_and_deterministic_hashes() -> None:
    first = scenario_set()
    second = scenario_set()
    assert tuple(item.scenario_type for item in first.ordered) == (
        ResearchCostScenarioType.ZERO,
        ResearchCostScenarioType.BASE,
        ResearchCostScenarioType.ADVERSE,
    )
    assert tuple(item.scenario_hash for item in first.ordered) == tuple(
        item.scenario_hash for item in second.ordered
    )


def test_zero_alias_with_nonzero_cost_is_rejected() -> None:
    with pytest.raises(ValidationError, match="ZERO scenario"):
        ResearchCostScenario.create(ResearchCostScenarioType.ZERO, cost("0.001", "0"))


def test_adverse_below_base_is_rejected() -> None:
    original = scenario_set()
    with pytest.raises(ValidationError, match="ADVERSE costs"):
        ResearchCostScenarioSet(
            zero=original.zero,
            base=original.base,
            adverse=ResearchCostScenario.create(
                ResearchCostScenarioType.ADVERSE, cost("0.0005", "20")
            ),
        )


def test_scenario_hash_changes_with_cost_and_is_immutable() -> None:
    original = ResearchCostScenario.create(
        ResearchCostScenarioType.BASE, cost("0.001", "5")
    )
    changed = ResearchCostScenario.create(
        ResearchCostScenarioType.BASE, cost("0.001", "6")
    )
    assert original.scenario_hash != changed.scenario_hash
    with pytest.raises(ValidationError, match="frozen"):
        original.scenario_hash = "0" * 64
