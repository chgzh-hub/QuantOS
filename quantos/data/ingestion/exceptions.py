"""Ingestion boundary errors with no raw vendor payload leakage."""

from quantos.data.exceptions import (
    DataError,
    DuplicateIngestionError,
    StagingCommitError,
)


class AdapterError(DataError):
    """Raised when a source adapter cannot safely provide raw records."""


class NormalizationError(DataError):
    """Raised internally when one raw record cannot become a domain Bar."""


class IngestionError(DataError):
    """Raised when an ingestion cannot be orchestrated safely."""


__all__ = [
    "AdapterError",
    "DuplicateIngestionError",
    "IngestionError",
    "NormalizationError",
    "StagingCommitError",
]
