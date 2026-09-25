"""Formal M1-01 research Runtime, parameter, and YAML contract tests."""

from decimal import Decimal
from pathlib import Path
from typing import cast

import pytest
import yaml
from pydantic import ValidationError

from quantos.strategy.research import (
    ASSEMBLY_RUNTIME_CODE,
    ASSEMBLY_RUNTIME_VERSION,
    BUY_AND_HOLD_CODE,
    ECONOMIC_CARRY_CODE,
    ECONOMIC_CARRY_VERSION,
    EXPOSURE_CONTROL_CODE,
    PERSISTENT_TREND_FILTER_CODE,
    RESEARCH_RUNTIME_VERSION,
    SIMPLE_TREND_FILTER_CODE,
    TURNOVER_CONTROL_CODE,
    BuyAndHoldBenchmark,
    BuyAndHoldParameters,
    SimpleTrendFilterParameters,
    SimpleTrendFilterResearch,
    register_research_strategies,
)
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeRegistry
from tests.fixtures.research import research_governance


def test_research_registry_is_explicit_exact_and_freezable() -> None:
    registry = register_research_strategies(StrategyRuntimeRegistry())
    definitions = registry.list_registered()

    assert {(item.runtime_id, item.runtime_version) for item in definitions} == {
        (ASSEMBLY_RUNTIME_CODE, ASSEMBLY_RUNTIME_VERSION),
        (BUY_AND_HOLD_CODE, RESEARCH_RUNTIME_VERSION),
        (ECONOMIC_CARRY_CODE, ECONOMIC_CARRY_VERSION),
        (EXPOSURE_CONTROL_CODE, RESEARCH_RUNTIME_VERSION),
        (SIMPLE_TREND_FILTER_CODE, RESEARCH_RUNTIME_VERSION),
        (TURNOVER_CONTROL_CODE, RESEARCH_RUNTIME_VERSION),
        ("fully_invested_buy_and_hold", RESEARCH_RUNTIME_VERSION),
        (PERSISTENT_TREND_FILTER_CODE, RESEARCH_RUNTIME_VERSION),
        ("simple_trend_filter_target_percent", RESEARCH_RUNTIME_VERSION),
        ("simple_trend_filter_min_holding_target_percent", RESEARCH_RUNTIME_VERSION),
    }
    assert definitions[0].history_requirement.minimum_history_bars == 0
    registry.freeze()
    assert registry.is_frozen


def test_research_factories_bind_typed_parameters_and_create_fresh_state() -> None:
    governance = research_governance()
    registry = register_research_strategies(StrategyRuntimeRegistry())
    registry.freeze()
    factory = StrategyRuntimeFactory(registry)

    created = tuple(
        factory.create(
            strategy=strategy,
            strategy_version=version,
            specification=specification,
        )
        for strategy, version, specification in zip(
            governance.strategies,
            governance.versions,
            governance.specifications,
            strict=True,
        )
    )
    repeated = factory.create(
        strategy=governance.strategies[0],
        strategy_version=governance.versions[0],
        specification=governance.specifications[0],
    )

    assert isinstance(created[0].strategy, BuyAndHoldBenchmark)
    assert isinstance(created[0].parameters, BuyAndHoldParameters)
    assert created[0].parameters.quantity == Decimal("1")
    assert isinstance(created[1].strategy, SimpleTrendFilterResearch)
    assert isinstance(created[1].parameters, SimpleTrendFilterParameters)
    assert created[1].parameters.sma_period == 3
    assert created[1].parameters.quantity == Decimal("1")
    assert created[0].strategy is not repeated.strategy
    assert created[0].capabilities.supports_indicators is False
    assert created[1].capabilities.supports_indicators is True


@pytest.mark.parametrize(
    ("model", "payload"),
    [
        (BuyAndHoldParameters, {"quantity": Decimal("0")}),
        (BuyAndHoldParameters, {"quantity": 1.0}),
        (
            SimpleTrendFilterParameters,
            {"sma_period": 1, "quantity": Decimal("1")},
        ),
        (
            SimpleTrendFilterParameters,
            {"sma_period": True, "quantity": Decimal("1")},
        ),
    ],
)
def test_research_parameter_models_fail_closed(
    model: type[BuyAndHoldParameters] | type[SimpleTrendFilterParameters],
    payload: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        model.model_validate(payload)


@pytest.mark.parametrize(
    ("filename", "expected_code", "expected_fields"),
    [
        (
            "buy_and_hold_benchmark.yaml",
            BUY_AND_HOLD_CODE,
            {"quantity"},
        ),
        (
            "simple_trend_filter.yaml",
            SIMPLE_TREND_FILTER_CODE,
            {"sma_period", "quantity"},
        ),
    ],
)
def test_yaml_matches_registered_runtime_schema_without_executable_code(
    filename: str,
    expected_code: str,
    expected_fields: set[str],
) -> None:
    path = Path("strategy_specs") / filename
    raw = path.read_text(encoding="utf-8")
    document = cast(dict[str, object], yaml.safe_load(raw))
    strategy = cast(dict[str, object], document["strategy"])
    runtime = cast(dict[str, object], document["runtime"])
    parameters = cast(list[dict[str, object]], document["parameters"])
    registry = register_research_strategies(StrategyRuntimeRegistry())
    definition = registry.get(expected_code, RESEARCH_RUNTIME_VERSION)

    assert strategy["code"] == expected_code
    assert runtime == {
        "runtime_id": expected_code,
        "runtime_version": RESEARCH_RUNTIME_VERSION,
        "parameter_schema_version": 1,
    }
    assert {cast(str, item["name"]) for item in parameters} == expected_fields
    declared_types = {
        cast(str, item["name"]): cast(str, item["parameter_type"])
        for item in parameters
    }
    expected_types = (
        {"quantity": "DECIMAL"}
        if expected_code == BUY_AND_HOLD_CODE
        else {"sma_period": "INTEGER", "quantity": "DECIMAL"}
    )
    assert declared_types == expected_types
    assert set(definition.parameter_model.model_fields) == expected_fields
    assert "hypothesis" in document
    lowered = raw.lower()
    assert "eval(" not in lowered
    assert "exec(" not in lowered
    assert "python:" not in lowered
    assert "source_code" not in lowered
