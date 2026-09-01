"""Safe exceptions for the persistence boundary."""

from quantos.core.exceptions import QuantOSError


class PersistenceError(QuantOSError):
    """Base exception for persistence operations."""


class DuplicateEntityError(PersistenceError):
    """Raised when a database uniqueness rule rejects an entity."""


class RepositoryError(PersistenceError):
    """Raised when a repository operation cannot complete safely."""
