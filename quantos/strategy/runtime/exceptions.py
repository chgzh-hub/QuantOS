"""Safe failures for governed strategy runtime construction."""

from quantos.core.exceptions import QuantOSError


class StrategyRuntimeError(QuantOSError):
    """Base failure for trusted runtime registration and creation."""


class StrategyRuntimeNotFoundError(StrategyRuntimeError):
    """Raised when no trusted runtime identity is registered."""


class StrategyRuntimeVersionError(StrategyRuntimeError):
    """Raised when a runtime exists but the exact version is unavailable."""


class StrategyRuntimeBindingError(StrategyRuntimeError):
    """Raised when governance provenance and runtime binding disagree."""


class StrategyRuntimeBindingMissingError(StrategyRuntimeBindingError):
    """Raised when a specification has no explicit runtime binding."""


class StrategyParameterBindingError(StrategyRuntimeError):
    """Raised when declared parameters cannot bind exactly and safely."""


class StrategyHistoryRequirementError(StrategyRuntimeError):
    """Raised before strategy startup when frozen history is insufficient."""


class StrategyCapabilityError(StrategyRuntimeError):
    """Raised when runtime code uses a capability it did not declare."""


class StrategyRuntimeRegistryError(StrategyRuntimeError):
    """Raised for duplicate registration or mutation after freeze."""
