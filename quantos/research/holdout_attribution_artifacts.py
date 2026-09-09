"""Atomic immutable storage for the M1-15 attribution artifact."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holdout_attribution_models import StrictHoldoutAttributionResult

ATTRIBUTION_FILENAME = "attribution.json"


class HoldoutAttributionArtifactStore:
    """Read or atomically create one immutable attribution result."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def path(self) -> Path:
        return self._root / ATTRIBUTION_FILENAME

    def load(self) -> StrictHoldoutAttributionResult:
        path = self.path.resolve()
        if (
            not path.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError(
                "Holdout attribution artifact is absent or unsafe."
            )
        try:
            return StrictHoldoutAttributionResult.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "Holdout attribution artifact failed integrity validation."
            ) from error

    def write(self, result: StrictHoldoutAttributionResult) -> Path:
        path = self.path.resolve()
        if not path.is_relative_to(self._root):
            raise ResearchProtocolError("Unsafe holdout attribution artifact path.")
        content = result.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError(
                    "Holdout attribution artifact identity conflict."
                )
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("Holdout attribution staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError(
                "Holdout attribution artifact write failed."
            ) from error
        return path
