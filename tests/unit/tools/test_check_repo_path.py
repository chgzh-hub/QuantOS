from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tools.check_repo_path import (
    RepositoryPathError,
    check_repository_path,
    main,
    resolve_repository_write_target,
)

LEGACY_PATH_REGRESSION_FIXTURE = "/Users/QuantOS "  # EXPECTED_LEGACY_PATH_REFERENCE


def _git_init(path: Path) -> Path:
    path.mkdir(parents=True)
    subprocess.run(
        ["git", "init", "--quiet", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    return path


def test_normal_repository_path_is_accepted(tmp_path: Path) -> None:
    repository = _git_init(tmp_path / "portable-repository")

    assert check_repository_path(repository) == repository.resolve()


def test_trailing_space_repository_component_is_rejected(tmp_path: Path) -> None:
    repository = _git_init(tmp_path / "repository ")

    with pytest.raises(RepositoryPathError, match="trailing-whitespace"):
        check_repository_path(repository)


def test_exact_historical_repository_path_is_rejected() -> None:
    with pytest.raises(RepositoryPathError, match="historical legacy"):
        check_repository_path(LEGACY_PATH_REGRESSION_FIXTURE)


def test_relative_project_config_is_accepted(tmp_path: Path) -> None:
    repository = _git_init(tmp_path / "repository")
    config = repository / "config" / "settings.toml"
    config.parent.mkdir()
    config.write_text('data_root = "../data"\n', encoding="utf-8")

    assert check_repository_path(repository) == repository.resolve()


def test_stale_hard_coded_config_is_detected(tmp_path: Path) -> None:
    repository = _git_init(tmp_path / "repository")
    config = repository / "config" / "settings.toml"
    config.parent.mkdir()
    config.write_text(
        f'data_root = "{LEGACY_PATH_REGRESSION_FIXTURE}"\n', encoding="utf-8"
    )

    with pytest.raises(RepositoryPathError, match="ACTIVE_LEGACY_PATH_REFERENCE"):
        check_repository_path(repository)


def test_git_root_mismatch_is_rejected(tmp_path: Path) -> None:
    repository = _git_init(tmp_path / "repository")
    nested_project = repository / "nested-project"
    nested_project.mkdir()

    with pytest.raises(RepositoryPathError, match="Git root does not match"):
        check_repository_path(nested_project)


def test_symlink_to_repository_resolves_safely(tmp_path: Path) -> None:
    repository = _git_init(tmp_path / "repository")
    link = tmp_path / "repository-link"
    link.symlink_to(repository, target_is_directory=True)

    assert check_repository_path(link) == repository.resolve()


def test_cache_config_is_excluded_from_source_authority(tmp_path: Path) -> None:
    repository = _git_init(tmp_path / "repository")
    cache_config = repository / ".pytest_cache" / "settings.toml"
    cache_config.parent.mkdir()
    cache_config.write_text(
        f'data_root = "{LEGACY_PATH_REGRESSION_FIXTURE}"\n', encoding="utf-8"
    )

    assert check_repository_path(repository) == repository.resolve()


def test_failure_output_never_prints_config_secrets(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository = _git_init(tmp_path / "repository")
    config = repository / "config" / "settings.toml"
    config.parent.mkdir()
    secret = "super-secret-regression-value"
    config.write_text(
        f'api_key = "{secret}"\ndata_root = "{LEGACY_PATH_REGRESSION_FIXTURE}"\n',
        encoding="utf-8",
    )

    assert main(["--project-root", str(repository)]) == 1
    output = capsys.readouterr()
    assert secret not in output.out
    assert secret not in output.err
    assert "PATH_GUARD = FAIL" in output.err


def test_repository_write_target_is_confined_to_resolved_root(tmp_path: Path) -> None:
    repository = _git_init(tmp_path / "repository")

    target = resolve_repository_write_target(repository, "tools/probe.txt")

    assert target == repository.resolve() / "tools" / "probe.txt"
    with pytest.raises(RepositoryPathError, match="escapes"):
        resolve_repository_write_target(repository, "../outside.txt")
    with pytest.raises(RepositoryPathError, match="trailing-whitespace"):
        resolve_repository_write_target(repository, "tools /probe.txt")
