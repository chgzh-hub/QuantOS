"""Reuse the isolated temporary PostgreSQL fixture for research tests."""

from tests.integration.persistence.conftest import test_database_settings

__all__ = ["test_database_settings"]
