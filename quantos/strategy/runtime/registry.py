"""Explicit, injectable registry for trusted strategy runtimes."""

from quantos.strategy.runtime.exceptions import (
    StrategyRuntimeNotFoundError,
    StrategyRuntimeRegistryError,
    StrategyRuntimeVersionError,
)
from quantos.strategy.runtime.models import StrategyRuntimeDefinition


class StrategyRuntimeRegistry:
    """Store definitions only; never scan files, import strings, or cache instances."""

    def __init__(self) -> None:
        self._definitions: dict[tuple[str, str], StrategyRuntimeDefinition] = {}
        self._frozen = False

    @property
    def is_frozen(self) -> bool:
        return self._frozen

    def register(self, definition: StrategyRuntimeDefinition) -> None:
        if self._frozen:
            raise StrategyRuntimeRegistryError("Runtime registry is frozen.")
        key = (definition.runtime_id, definition.runtime_version)
        if key in self._definitions:
            raise StrategyRuntimeRegistryError(
                "Runtime identity and version are already registered."
            )
        self._definitions[key] = definition

    def contains(self, runtime_id: str, runtime_version: str) -> bool:
        return (runtime_id, runtime_version) in self._definitions

    def get(self, runtime_id: str, runtime_version: str) -> StrategyRuntimeDefinition:
        definition = self._definitions.get((runtime_id, runtime_version))
        if definition is not None:
            return definition
        if any(key[0] == runtime_id for key in self._definitions):
            raise StrategyRuntimeVersionError(
                "The exact registered runtime version was not found."
            )
        raise StrategyRuntimeNotFoundError("The trusted runtime was not found.")

    def list_registered(self) -> tuple[StrategyRuntimeDefinition, ...]:
        return tuple(self._definitions[key] for key in sorted(self._definitions))

    def freeze(self) -> None:
        self._frozen = True
