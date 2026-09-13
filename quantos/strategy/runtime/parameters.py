"""Exact typed binding and deterministic hashing of strategy parameters."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from pydantic import ValidationError

from quantos.core.enums import StrategyParameterType
from quantos.core.models import ParameterSpec, StrategySpecification
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.strategy.runtime.exceptions import StrategyParameterBindingError
from quantos.strategy.runtime.models import (
    StrategyParameters,
    StrategyRuntimeDefinition,
)

_SENSITIVE_NAMES = frozenset(
    {"password", "token", "secret", "api_key", "private_key", "authorization"}
)


@dataclass(frozen=True, slots=True)
class BoundStrategyParameters:
    """Typed immutable parameters plus their stable runtime identity."""

    parameters: StrategyParameters
    parameter_hash: str


def _is_sensitive(name: str) -> bool:
    normalized = name.lower()
    return any(
        normalized == blocked
        or normalized.startswith(f"{blocked}_")
        or normalized.endswith(f"_{blocked}")
        for blocked in _SENSITIVE_NAMES
    )


def _typed_value(parameter: ParameterSpec) -> str | int | bool | Decimal:
    kind = parameter.parameter_type
    if kind is None:
        raise StrategyParameterBindingError(
            "Runtime parameters require an explicit safe scalar type."
        )
    value = parameter.value
    if kind is StrategyParameterType.INTEGER:
        if type(value) is not int:
            raise StrategyParameterBindingError("INTEGER parameter type mismatch.")
        typed: str | int | bool | Decimal = value
    elif kind is StrategyParameterType.DECIMAL:
        if isinstance(value, float) or isinstance(value, bool):
            raise StrategyParameterBindingError("DECIMAL parameters cannot use float.")
        if not isinstance(value, (str, Decimal)):
            raise StrategyParameterBindingError("DECIMAL parameter type mismatch.")
        try:
            decimal_value = Decimal(value)
        except (InvalidOperation, ValueError):
            raise StrategyParameterBindingError(
                "DECIMAL parameter value is invalid."
            ) from None
        if not decimal_value.is_finite():
            raise StrategyParameterBindingError(
                "DECIMAL parameter value must be finite."
            )
        typed = decimal_value
    elif kind is StrategyParameterType.BOOLEAN:
        if type(value) is not bool:
            raise StrategyParameterBindingError("BOOLEAN parameter type mismatch.")
        typed = value
    else:
        if type(value) is not str:
            raise StrategyParameterBindingError("STRING parameter type mismatch.")
        typed = value
    if isinstance(typed, (int, Decimal)) and not isinstance(typed, bool):
        numeric = Decimal(typed)
        if parameter.minimum is not None and numeric < parameter.minimum:
            raise StrategyParameterBindingError(
                "Parameter violates its declared minimum."
            )
        if parameter.maximum is not None and numeric > parameter.maximum:
            raise StrategyParameterBindingError(
                "Parameter violates its declared maximum."
            )
    return typed


def _canonical_value(value: str | int | bool | Decimal) -> str | int | bool:
    return str(value) if isinstance(value, Decimal) else value


class StrategyParameterBinder:
    """Bind a specification one-to-one to a strict runtime parameter model."""

    def bind(
        self,
        specification: StrategySpecification,
        definition: StrategyRuntimeDefinition,
        overrides: Mapping[str, object] | None = None,
    ) -> BoundStrategyParameters:
        declared = {item.name: item for item in specification.parameters}
        requested = dict(overrides or {})
        if any(_is_sensitive(name) for name in requested):
            raise StrategyParameterBindingError(
                "Credentials and secrets are forbidden as strategy parameters."
            )
        if set(requested) - set(declared):
            raise StrategyParameterBindingError(
                "A runtime override targets an undeclared parameter."
            )
        try:
            declared = {
                name: ParameterSpec.model_validate(
                    {
                        **parameter.model_dump(),
                        "value": requested.get(name, parameter.value),
                    }
                )
                for name, parameter in declared.items()
            }
        except ValidationError:
            raise StrategyParameterBindingError(
                "Runtime parameter override violates the frozen specification."
            ) from None
        expected = set(definition.parameter_model.model_fields)
        supplied = set(declared)
        if any(_is_sensitive(name) for name in supplied):
            raise StrategyParameterBindingError(
                "Credentials and secrets are forbidden as strategy parameters."
            )
        if expected - supplied:
            raise StrategyParameterBindingError(
                "A required runtime parameter is missing from the specification."
            )
        if supplied - expected:
            raise StrategyParameterBindingError(
                "The specification contains an unknown runtime parameter."
            )
        values = {name: _typed_value(declared[name]) for name in sorted(declared)}
        try:
            parameters = definition.parameter_model.model_validate(values)
        except ValidationError:
            raise StrategyParameterBindingError(
                "Runtime parameter validation failed."
            ) from None
        canonical_parameters: list[dict[str, str | int | bool]] = []
        for name in sorted(values):
            parameter_type = declared[name].parameter_type
            if parameter_type is None:
                raise StrategyParameterBindingError(
                    "Runtime parameters require an explicit safe scalar type."
                )
            canonical_parameters.append(
                {
                    "name": name,
                    "type": parameter_type.value,
                    "value": _canonical_value(values[name]),
                }
            )
        payload = {
            "parameter_schema_version": definition.parameter_schema_version,
            "parameters": canonical_parameters,
            "runtime_id": definition.runtime_id,
            "runtime_version": definition.runtime_version,
        }
        parameter_hash = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
        return BoundStrategyParameters(parameters, parameter_hash)
