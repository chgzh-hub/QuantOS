"""Fail-closed repository path and repository-owned configuration guard."""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

EXPECTED_LEGACY_PATH_REFERENCE = "EXPECTED_LEGACY_PATH_REFERENCE"

_CACHE_DIRECTORY_NAMES = frozenset(
    {
        ".git",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".venv",
        "__pycache__",
        "node_modules",
        "venv",
    }
)
_CONFIG_SUFFIXES = frozenset(
    {".cfg", ".env", ".ini", ".json", ".toml", ".yaml", ".yml"}
)
_ROOT_CONFIG_NAMES = frozenset(
    {
        ".dockerignore",
        ".env.example",
        ".gitignore",
        ".pre-commit-config.yaml",
        ".python-version",
        "Dockerfile",
        "Makefile",
        "pyproject.toml",
    }
)


class RepositoryPathError(RuntimeError):
    """Raised when repository path integrity cannot be established."""


@dataclass(frozen=True, slots=True)
class ConfigViolation:
    """A sanitized configuration finding that never contains file contents."""

    relative_path: Path
    code: str


def _legacy_repository_path() -> str:
    """Build the retired path without making it an active source reference."""

    return "/Users/" + "QuantOS" + " "


def _legacy_path_spellings() -> tuple[str, ...]:
    base = "/Users/" + "QuantOS"
    return (base + " ", base + "%20", base + "\\ ", base + r"\u0020")


def _has_trailing_whitespace_component(path: Path) -> bool:
    return any(component != component.rstrip() for component in path.parts)


def _validate_path_shape(path: Path) -> None:
    if str(path) == _legacy_repository_path():
        raise RepositoryPathError("the historical legacy repository path is invalid")
    if _has_trailing_whitespace_component(path):
        raise RepositoryPathError(
            "repository paths must not contain trailing-whitespace components"
        )


def resolve_project_root(project_root: str | Path) -> Path:
    """Resolve a project root while retaining checks on the caller's raw path."""

    supplied = Path(project_root).expanduser()
    absolute = supplied if supplied.is_absolute() else Path.cwd() / supplied
    _validate_path_shape(absolute)
    try:
        resolved = absolute.resolve(strict=True)
    except OSError as exc:
        raise RepositoryPathError(
            "repository root does not exist or is inaccessible"
        ) from exc
    _validate_path_shape(resolved)
    if not resolved.is_dir():
        raise RepositoryPathError("repository root is not a directory")
    return resolved


def resolve_git_root(project_root: Path) -> Path:
    """Return Git's resolved top-level directory without exposing command output."""

    completed = subprocess.run(
        ["git", "-C", str(project_root), "rev-parse", "--show-toplevel"],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise RepositoryPathError("unable to resolve the Git repository root")
    lines = completed.stdout.splitlines()
    if len(lines) != 1 or not lines[0]:
        raise RepositoryPathError("Git returned an invalid repository root")
    git_root = Path(lines[0])
    _validate_path_shape(git_root)
    try:
        resolved = git_root.resolve(strict=True)
    except OSError as exc:
        raise RepositoryPathError("Git repository root is inaccessible") from exc
    _validate_path_shape(resolved)
    return resolved


def _is_cache_path(relative_path: Path) -> bool:
    return any(part in _CACHE_DIRECTORY_NAMES for part in relative_path.parts)


def _is_controlled_legacy_reference(relative_path: Path, text: str) -> bool:
    parts = relative_path.parts
    allowed_location = (
        parts[:3] == ("tests", "fixtures", "path_guard")
        or parts[:2] == ("docs", "historical")
    )
    return allowed_location and EXPECTED_LEGACY_PATH_REFERENCE in text


def _is_repository_config(relative_path: Path) -> bool:
    if len(relative_path.parts) == 1 and relative_path.name in _ROOT_CONFIG_NAMES:
        return True
    if relative_path.parts and relative_path.parts[0] in {"config", ".github"}:
        return True
    return relative_path.suffix.lower() in _CONFIG_SUFFIXES


def find_config_violations(project_root: Path) -> tuple[ConfigViolation, ...]:
    """Scan authoritative configuration, excluding caches and controlled history."""

    violations: list[ConfigViolation] = []
    for candidate in sorted(project_root.rglob("*")):
        relative = candidate.relative_to(project_root)
        if _is_cache_path(relative) or not _is_repository_config(relative):
            continue
        if not candidate.is_file():
            continue
        try:
            resolved_candidate = candidate.resolve(strict=True)
            resolved_candidate.relative_to(project_root)
        except (OSError, ValueError):
            violations.append(ConfigViolation(relative, "CONFIG_PATH_ESCAPE"))
            continue
        try:
            text = candidate.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            violations.append(ConfigViolation(relative, "CONFIG_NOT_READABLE_TEXT"))
            continue
        normalized = text.casefold()
        contains_legacy_path = any(
            spelling.casefold() in normalized for spelling in _legacy_path_spellings()
        )
        if contains_legacy_path and not _is_controlled_legacy_reference(relative, text):
            violations.append(ConfigViolation(relative, "ACTIVE_LEGACY_PATH_REFERENCE"))
    return tuple(violations)


def check_repository_path(project_root: str | Path) -> Path:
    """Validate generic repository path invariants and return the resolved root."""

    resolved_project_root = resolve_project_root(project_root)
    resolved_git_root = resolve_git_root(resolved_project_root)
    if resolved_git_root != resolved_project_root:
        raise RepositoryPathError("resolved Git root does not match the project root")
    violations = find_config_violations(resolved_project_root)
    if violations:
        summary = ", ".join(
            f"{violation.relative_path.as_posix()} [{violation.code}]"
            for violation in violations
        )
        raise RepositoryPathError(
            f"repository-owned configuration is unsafe: {summary}"
        )
    return resolved_project_root


def resolve_repository_write_target(
    project_root: str | Path, relative_target: str | Path
) -> Path:
    """Resolve a prospective write target and reject path escape or whitespace."""

    resolved_root = resolve_project_root(project_root)
    supplied_target = Path(relative_target)
    if supplied_target.is_absolute():
        raise RepositoryPathError("repository write targets must be relative")
    _validate_path_shape(supplied_target)
    resolved_target = (resolved_root / supplied_target).resolve(strict=False)
    _validate_path_shape(resolved_target)
    try:
        resolved_target.relative_to(resolved_root)
    except ValueError as exc:
        raise RepositoryPathError(
            "repository write target escapes the project root"
        ) from exc
    return resolved_target


def _default_project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=_default_project_root())
    args = parser.parse_args(argv)
    try:
        check_repository_path(args.project_root)
    except RepositoryPathError as exc:
        print("PATH_GUARD = FAIL", file=sys.stderr)
        print(f"PATH_GUARD_ERROR = {exc}", file=sys.stderr)
        return 1
    print("PATH_GUARD = PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
