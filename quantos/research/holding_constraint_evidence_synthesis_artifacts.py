"""Atomic immutable storage for the M1-28 evidence synthesis."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holding_constraint_evidence_synthesis_models import (
    HoldingConstraintEvidenceSynthesis,
)


class HoldingConstraintEvidenceSynthesisStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def path(self) -> Path:
        return self._root / "synthesis.json"

    def write(self, synthesis: HoldingConstraintEvidenceSynthesis) -> Path:
        path = self.path.resolve()
        if not path.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe Holding synthesis artifact path.")
        content = synthesis.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError("Holding synthesis identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("Holding synthesis staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("Holding synthesis write failed.") from error
        return path

    def load(self) -> HoldingConstraintEvidenceSynthesis:
        path = self.path.resolve()
        if (
            not path.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("Holding synthesis is absent or unsafe.")
        try:
            return HoldingConstraintEvidenceSynthesis.model_validate_json(
                path.read_bytes()
            )
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "Holding synthesis failed integrity validation."
            ) from error
