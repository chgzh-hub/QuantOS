"""Repository-wide pytest preflight checks."""

from pathlib import Path

import pytest

from tools.check_repo_path import RepositoryPathError, check_repository_path


def pytest_sessionstart(session: pytest.Session) -> None:
    """Fail before tests run when repository path integrity is not established."""

    del session
    project_root = Path(__file__).resolve().parents[1]
    try:
        check_repository_path(project_root)
    except RepositoryPathError as exc:
        raise pytest.UsageError(f"Repository path preflight failed: {exc}") from None
