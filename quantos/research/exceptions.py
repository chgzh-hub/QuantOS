"""Safe application failures for governed research experiments."""

from quantos.core.exceptions import QuantOSError


class ResearchExperimentError(QuantOSError):
    """Base error without strategy parameters or internal paths."""


class ResearchExperimentValidationError(ResearchExperimentError):
    """Raised when an experiment declaration is not runnable."""


class ResearchExperimentExecutionError(ResearchExperimentError):
    """Raised when a benchmark or research run cannot complete safely."""
