"""Safe application failures for governed research experiments."""

from quantos.core.exceptions import QuantOSError


class ResearchExperimentError(QuantOSError):
    """Base error without strategy parameters or internal paths."""


class ResearchExperimentValidationError(ResearchExperimentError):
    """Raised when an experiment declaration is not runnable."""


class ResearchExperimentExecutionError(ResearchExperimentError):
    """Raised when a benchmark or research run cannot complete safely."""


class ResearchProtocolError(ResearchExperimentError):
    """Raised when chronological validation protocol invariants change."""


class ResearchSplitError(ResearchProtocolError):
    """Raised when a split or child Snapshot crosses its allowed boundary."""


class ResearchWarmupInsufficientError(ResearchSplitError):
    """Raised when Base Snapshot history cannot satisfy fixed warmup needs."""


class WalkForwardContextInsufficientError(ResearchWarmupInsufficientError):
    """Raised when an explicit window lacks its declared historical context."""


class ParameterSensitivityPreflightError(ResearchProtocolError):
    """Raised before execution when sensitivity governance is inconsistent."""


class ResearchDatasetPlanError(ResearchProtocolError):
    """Raised when an immutable dataset plan does not match its Base Snapshot."""
