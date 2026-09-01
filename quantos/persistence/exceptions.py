"""Safe exceptions for the persistence boundary."""

from quantos.core.exceptions import QuantOSError


class PersistenceError(QuantOSError):
    """Base exception for persistence operations."""


class DuplicateEntityError(PersistenceError):
    """Raised when a database uniqueness rule rejects an entity."""


class RepositoryError(PersistenceError):
    """Raised when a repository operation cannot complete safely."""


class DuplicateStrategyCodeError(PersistenceError):
    """Raised when a stable strategy code already exists."""


class DuplicateStrategyVersionError(PersistenceError):
    """Raised when one strategy already has the requested semantic version."""


class DuplicateStrategySpecificationError(PersistenceError):
    """Raised when an immutable version already has its formal specification."""
