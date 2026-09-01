"""Correlation identifiers for tracing one explicit business chain."""

from uuid import UUID, uuid4


def new_correlation_id() -> UUID:
    """Return a new UUID without replacing any business entity identifier."""
    return uuid4()
