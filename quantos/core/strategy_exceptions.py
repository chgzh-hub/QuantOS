"""Safe strategy-governance exceptions shared by services and persistence."""

from quantos.core.exceptions import QuantOSError


class StrategyGovernanceError(QuantOSError):
    """Base error for strategy metadata and approval governance."""


class InvalidStrategyTransitionError(StrategyGovernanceError):
    """Raised when a requested lifecycle transition is not allowed."""


class HumanApprovalRequiredError(StrategyGovernanceError):
    """Raised when a non-human actor attempts a protected approval action."""


class StrategyVersionNotFoundError(StrategyGovernanceError):
    """Raised when governance targets an unknown strategy version."""


class ImmutableStrategyVersionError(StrategyGovernanceError):
    """Raised when immutable version behavior would be overwritten."""


class ConcurrentStrategyVersionChangeError(StrategyGovernanceError):
    """Raised when state changed after a service validated its transition."""
