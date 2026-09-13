"""Governed deterministic construction of fresh strategy instances."""

from collections.abc import Mapping

from quantos.core.models import Strategy, StrategySpecification, StrategyVersion
from quantos.core.strategy_hashing import hash_strategy_specification
from quantos.strategy.runtime.exceptions import (
    StrategyRuntimeBindingError,
    StrategyRuntimeBindingMissingError,
)
from quantos.strategy.runtime.models import (
    CreatedStrategyRuntime,
    StrategyRuntimeBinding,
    StrategyRuntimeProvenance,
)
from quantos.strategy.runtime.parameters import StrategyParameterBinder
from quantos.strategy.runtime.registry import StrategyRuntimeRegistry


class StrategyRuntimeFactory:
    """Create trusted strategies only from authoritative governance facts."""

    def __init__(
        self,
        registry: StrategyRuntimeRegistry,
        binder: StrategyParameterBinder | None = None,
    ) -> None:
        if not registry.is_frozen:
            raise StrategyRuntimeBindingError(
                "Strategy Runtime Registry must be frozen before use."
            )
        self._registry = registry
        self._binder = binder or StrategyParameterBinder()

    def create(
        self,
        *,
        strategy: Strategy,
        strategy_version: StrategyVersion,
        specification: StrategySpecification,
        parameter_overrides: Mapping[str, object] | None = None,
    ) -> CreatedStrategyRuntime:
        if strategy.strategy_id != strategy_version.strategy_id:
            raise StrategyRuntimeBindingError(
                "Strategy and StrategyVersion identities differ."
            )
        if (
            specification.strategy_id != strategy.strategy_id
            or specification.version != strategy_version.version
        ):
            raise StrategyRuntimeBindingError(
                "StrategySpecification provenance differs from StrategyVersion."
            )
        if strategy_version.spec_hash is None:
            raise StrategyRuntimeBindingError("StrategyVersion spec hash is missing.")
        if hash_strategy_specification(specification) != strategy_version.spec_hash:
            raise StrategyRuntimeBindingError(
                "StrategySpecification hash differs from StrategyVersion."
            )
        if strategy_version.code_hash is None or strategy_version.git_commit is None:
            raise StrategyRuntimeBindingError(
                "StrategyVersion code provenance is incomplete."
            )
        runtime = specification.runtime
        if runtime is None:
            raise StrategyRuntimeBindingMissingError(
                "StrategySpecification has no runtime binding."
            )
        definition = self._registry.get(runtime.runtime_id, runtime.runtime_version)
        binding = StrategyRuntimeBinding(
            strategy_code=strategy.strategy_code,
            strategy_version=strategy_version.version,
            runtime_id=runtime.runtime_id,
            runtime_version=runtime.runtime_version,
            parameter_schema_version=runtime.parameter_schema_version,
        )
        if definition.strategy_code != binding.strategy_code:
            raise StrategyRuntimeBindingError(
                "Registered runtime belongs to another strategy code."
            )
        if definition.parameter_schema_version != binding.parameter_schema_version:
            raise StrategyRuntimeBindingError(
                "Runtime parameter schema version does not match the specification."
            )
        bound = self._binder.bind(
            specification, definition, overrides=parameter_overrides
        )
        instance = definition.factory(bound.parameters)
        for callback in ("on_start", "on_bar", "on_finish"):
            if not callable(getattr(instance, callback, None)):
                raise StrategyRuntimeBindingError(
                    "Registered factory returned an invalid strategy runtime."
                )
        provenance = StrategyRuntimeProvenance(
            strategy_id=strategy.strategy_id,
            strategy_code=strategy.strategy_code,
            strategy_version=strategy_version.version,
            strategy_spec_hash=strategy_version.spec_hash,
            strategy_code_hash=strategy_version.code_hash,
            git_commit=strategy_version.git_commit,
            runtime_id=runtime.runtime_id,
            runtime_version=runtime.runtime_version,
            parameter_schema_version=runtime.parameter_schema_version,
            runtime_parameter_hash=bound.parameter_hash,
        )
        return CreatedStrategyRuntime(
            strategy=instance,
            parameters=bound.parameters,
            provenance=provenance,
            capabilities=definition.capabilities,
            history_requirement=definition.history_requirement,
        )
