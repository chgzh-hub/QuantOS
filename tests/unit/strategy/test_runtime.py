"""Registry, parameter binder, hash, and factory tests for M0-21."""

from dataclasses import FrozenInstanceError
from decimal import Decimal
from typing import cast

import pytest
from pydantic import ValidationError

from quantos.core.enums import StrategyParameterType
from quantos.core.models import ParameterSpec, StrategyRuntimeSpec
from quantos.core.strategy_hashing import hash_strategy_specification
from quantos.strategy.runtime import (
    StrategyParameterBinder,
    StrategyParameterBindingError,
    StrategyRuntimeBindingError,
    StrategyRuntimeBindingMissingError,
    StrategyRuntimeFactory,
    StrategyRuntimeNotFoundError,
    StrategyRuntimeRegistry,
    StrategyRuntimeRegistryError,
    StrategyRuntimeVersionError,
)
from tests.fixtures.strategy_runtime import (
    CountingTestParameters,
    CountingTestRuntime,
    make_definition,
    make_parameters,
    make_specification,
    make_strategy,
    make_version,
)


def frozen_factory() -> tuple[StrategyRuntimeRegistry, StrategyRuntimeFactory]:
    registry = StrategyRuntimeRegistry()
    registry.register(make_definition())
    registry.freeze()
    return registry, StrategyRuntimeFactory(registry)


def test_registry_register_lookup_list_duplicate_and_freeze() -> None:
    registry = StrategyRuntimeRegistry()
    definition = make_definition()
    registry.register(definition)

    assert registry.contains(definition.runtime_id, definition.runtime_version)
    assert registry.get(definition.runtime_id, definition.runtime_version) is definition
    assert registry.list_registered() == (definition,)
    with pytest.raises(StrategyRuntimeRegistryError, match="already"):
        registry.register(definition)

    registry.freeze()
    assert registry.is_frozen is True
    with pytest.raises(StrategyRuntimeRegistryError, match="frozen"):
        registry.register(make_definition(runtime_version="1.0.1"))


def test_registry_unknown_version_and_registry_isolation() -> None:
    first = StrategyRuntimeRegistry()
    second = StrategyRuntimeRegistry()
    first.register(make_definition())

    with pytest.raises(StrategyRuntimeNotFoundError):
        second.get("synthetic_counter_runtime", "1.0.0")
    with pytest.raises(StrategyRuntimeVersionError):
        first.get("synthetic_counter_runtime", "2.0.0")
    with pytest.raises(StrategyRuntimeNotFoundError):
        first.get("unknown_runtime", "1.0.0")


def test_definition_is_immutable_and_factory_requires_frozen_registry() -> None:
    definition = make_definition()
    with pytest.raises(FrozenInstanceError):
        definition.runtime_version = "2.0.0"  # type: ignore[misc]
    registry = StrategyRuntimeRegistry()
    registry.register(definition)
    with pytest.raises(StrategyRuntimeBindingError, match="frozen"):
        StrategyRuntimeFactory(registry)


def test_parameter_binder_returns_exact_typed_frozen_values() -> None:
    bound = StrategyParameterBinder().bind(make_specification(), make_definition())
    parameters = cast(CountingTestParameters, bound.parameters)

    assert parameters.counter_limit == 3
    assert parameters.decimal_value == Decimal("1.2500")
    assert type(parameters.decimal_value) is Decimal
    assert parameters.enabled is True
    assert parameters.label == "synthetic"
    assert len(bound.parameter_hash) == 64
    with pytest.raises(ValidationError):
        parameters.counter_limit = 4


def test_parameter_hash_ignores_order_and_changes_with_value() -> None:
    binder = StrategyParameterBinder()
    definition = make_definition()
    ordered = make_parameters()
    first = binder.bind(make_specification(parameters=ordered), definition)
    second = binder.bind(
        make_specification(parameters=tuple(reversed(ordered))), definition
    )
    changed = binder.bind(
        make_specification(parameters=make_parameters(decimal_value="1.26")),
        definition,
    )

    assert first.parameter_hash == second.parameter_hash
    assert changed.parameter_hash != first.parameter_hash


def test_parameter_binder_rejects_missing_extra_and_sensitive_names() -> None:
    binder = StrategyParameterBinder()
    definition = make_definition()
    parameters = make_parameters()

    with pytest.raises(StrategyParameterBindingError, match="missing"):
        binder.bind(make_specification(parameters=parameters[:-1]), definition)
    with pytest.raises(StrategyParameterBindingError, match="unknown"):
        binder.bind(
            make_specification(
                parameters=parameters
                + (
                    ParameterSpec(
                        name="extra_value",
                        parameter_type=StrategyParameterType.STRING,
                        value="no",
                    ),
                )
            ),
            definition,
        )
    with pytest.raises(StrategyParameterBindingError, match="Credentials"):
        binder.bind(
            make_specification(
                parameters=parameters
                + (
                    ParameterSpec(
                        name="api_key",
                        parameter_type=StrategyParameterType.STRING,
                        value="forbidden",
                    ),
                )
            ),
            definition,
        )


@pytest.mark.parametrize(
    ("parameter_type", "value"),
    [
        (StrategyParameterType.INTEGER, "20.5"),
        (StrategyParameterType.INTEGER, True),
        (StrategyParameterType.BOOLEAN, 1),
        (StrategyParameterType.STRING, 1),
    ],
)
def test_parameter_spec_rejects_declared_type_mismatch(
    parameter_type: StrategyParameterType, value: object
) -> None:
    with pytest.raises(ValidationError):
        ParameterSpec.model_validate(
            {"name": "bad", "parameter_type": parameter_type, "value": value}
        )


def test_parameter_spec_rejects_float_and_constraints() -> None:
    with pytest.raises(ValidationError, match="float"):
        ParameterSpec.model_validate(
            {
                "name": "bad",
                "parameter_type": StrategyParameterType.DECIMAL,
                "value": 0.1,
            }
        )
    with pytest.raises(ValidationError, match="minimum"):
        ParameterSpec(
            name="bad",
            parameter_type=StrategyParameterType.INTEGER,
            value=0,
            minimum=Decimal("1"),
        )
    with pytest.raises(ValidationError, match="maximum"):
        ParameterSpec(
            name="bad",
            parameter_type=StrategyParameterType.INTEGER,
            value=101,
            maximum=Decimal("100"),
        )


def test_runtime_model_constraints_fail_closed() -> None:
    parameters = list(make_parameters())
    parameters[0] = ParameterSpec(
        name="counter_limit",
        parameter_type=StrategyParameterType.INTEGER,
        value=0,
    )
    with pytest.raises(StrategyParameterBindingError, match="validation"):
        StrategyParameterBinder().bind(
            make_specification(parameters=tuple(parameters)),
            make_definition(),
        )


def test_specification_hash_includes_runtime_and_is_canonical() -> None:
    baseline = make_specification()
    changed_runtime = baseline.model_copy(
        update={
            "runtime": StrategyRuntimeSpec(
                runtime_id="synthetic_counter_runtime",
                runtime_version="1.0.1",
                parameter_schema_version=1,
            )
        }
    )
    reordered = make_specification(parameters=tuple(reversed(make_parameters())))

    assert hash_strategy_specification(changed_runtime) != hash_strategy_specification(
        baseline
    )
    assert hash_strategy_specification(reordered) == hash_strategy_specification(
        baseline
    )


def test_factory_creates_fresh_instances_and_deterministic_provenance() -> None:
    _, factory = frozen_factory()
    strategy = make_strategy()
    specification = make_specification()
    version = make_version(specification)

    first = factory.create(
        strategy=strategy,
        strategy_version=version,
        specification=specification,
    )
    second = factory.create(
        strategy=strategy,
        strategy_version=version,
        specification=specification,
    )

    assert isinstance(first.strategy, CountingTestRuntime)
    assert first.strategy is not second.strategy
    assert first.parameters is not second.parameters
    assert first.provenance == second.provenance
    assert first.capabilities.supports_indicators is True
    assert first.history_requirement.minimum_history_bars == 0


def test_factory_rejects_missing_runtime_hash_and_identity_mismatch() -> None:
    _, factory = frozen_factory()
    strategy = make_strategy()
    specification = make_specification()
    version = make_version(specification)

    missing = specification.model_copy(update={"runtime": None})
    missing_version = make_version(missing)
    with pytest.raises(StrategyRuntimeBindingMissingError):
        factory.create(
            strategy=strategy,
            strategy_version=missing_version,
            specification=missing,
        )

    with pytest.raises(StrategyRuntimeBindingError, match="hash"):
        factory.create(
            strategy=strategy,
            strategy_version=version.model_copy(update={"spec_hash": "f" * 64}),
            specification=specification,
        )

    with pytest.raises(StrategyRuntimeBindingError, match="another strategy"):
        factory.create(
            strategy=strategy.model_copy(update={"strategy_code": "other_strategy"}),
            strategy_version=version,
            specification=specification,
        )


def test_factory_rejects_unknown_version_and_schema_mismatch() -> None:
    _, factory = frozen_factory()
    strategy = make_strategy()

    unknown = make_specification(runtime_id="unknown_runtime")
    with pytest.raises(StrategyRuntimeNotFoundError):
        factory.create(
            strategy=strategy,
            strategy_version=make_version(unknown),
            specification=unknown,
        )

    wrong_version = make_specification(runtime_version="2.0.0")
    with pytest.raises(StrategyRuntimeVersionError):
        factory.create(
            strategy=strategy,
            strategy_version=make_version(wrong_version),
            specification=wrong_version,
        )

    wrong_schema = make_specification(parameter_schema_version=2)
    with pytest.raises(StrategyRuntimeBindingError, match="schema"):
        factory.create(
            strategy=strategy,
            strategy_version=make_version(wrong_schema),
            specification=wrong_schema,
        )
