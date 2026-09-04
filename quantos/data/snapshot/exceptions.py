"""Fail-closed errors for immutable Dataset Snapshot operations."""

from quantos.data.exceptions import DataNotAvailableError, DataStorageError


class DatasetSnapshotError(DataStorageError):
    """Base error for snapshot storage and validation."""


class SnapshotDataNotAvailableError(DataNotAvailableError):
    """Required data is absent from the requested snapshot scope."""


class SnapshotScopeError(DatasetSnapshotError):
    """A query attempts to escape an immutable snapshot's scope."""


class SnapshotValidationError(DatasetSnapshotError):
    """A snapshot failed integrity validation and cannot be used."""


class SnapshotAlreadyExistsError(DatasetSnapshotError):
    """The UUID-named immutable snapshot directory already exists."""
