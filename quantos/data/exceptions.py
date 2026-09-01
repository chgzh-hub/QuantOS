"""Safe market-data boundary exceptions without vendor response leakage."""

from quantos.core.exceptions import QuantOSError


class DataError(QuantOSError):
    """Base error for standardized QuantOS market-data operations."""


class DataProviderError(DataError):
    """Raised when a provider cannot complete a request safely."""


class DataNotAvailableError(DataProviderError):
    """Raised when explicitly required data is unavailable."""


class DataValidationError(DataError):
    """Raised when data cannot be normalized into a valid contract."""


class UnsupportedDataCapabilityError(DataProviderError):
    """Raised when a provider does not implement a requested capability."""
