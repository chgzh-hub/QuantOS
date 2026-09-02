"""Reference-data storage failures without raw payload leakage."""

from quantos.data.exceptions import (
    CorruptDataFileError,
    DataConflictError,
    DataStorageError,
)


class ReferenceDataStorageError(DataStorageError):
    """Raised when local Reference Data cannot be stored safely."""


class ReferenceDataConflictError(DataConflictError):
    """Raised when existing Reference facts would be silently overwritten."""


class ReferenceDataCorruptionError(CorruptDataFileError):
    """Raised when a Reference file or manifest is inconsistent."""


class ReferenceDataRecoveryRequiredError(ReferenceDataStorageError):
    """Raised when rollback is incomplete and staging must be preserved."""
