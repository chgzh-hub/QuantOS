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


class AdjustmentPrecisionError(DataValidationError):
    """Raised when adjustment math cannot preserve an exact Decimal result."""


class UnsupportedDataCapabilityError(DataProviderError):
    """Raised when a provider does not implement a requested capability."""


class DataStorageError(DataError):
    """Raised when local standardized data cannot be stored safely."""


class DataConflictError(DataStorageError):
    """Raised when an existing Bar identity has different market facts."""


class CorruptDataFileError(DataStorageError):
    """Raised when a stored file or its manifest entry is inconsistent."""


class UnsupportedSchemaVersionError(DataStorageError):
    """Raised when stored data uses an unknown schema version."""


class DuplicateIngestionError(DataStorageError):
    """Raised when a completed ingestion ID is reused."""


class StagingCommitError(DataStorageError):
    """Raised when a staged ingestion cannot commit atomically."""
