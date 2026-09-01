"""Base exception hierarchy for QuantOS."""


class QuantOSError(Exception):
    """Base class for errors raised by QuantOS."""


class ConfigurationError(QuantOSError):
    """Raised when application configuration is invalid."""


class ValidationError(QuantOSError):
    """Raised when QuantOS domain input fails validation."""
