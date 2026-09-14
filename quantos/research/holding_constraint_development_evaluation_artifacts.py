"""Atomic immutable storage for the M1-25 Development evaluation."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holding_constraint_development_models import (
    HoldingConstraintDevelopmentEvaluation,
)


class HoldingConstraintDevelopmentEvaluationStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def path(self) -> Path:
        return self._root / "evaluation.json"

    def write(self, evaluation: HoldingConstraintDevelopmentEvaluation) -> Path:
        path = self.path.resolve()
        if not path.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe Holding evaluation artifact path.")
        content = evaluation.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError("Holding evaluation identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("Holding evaluation staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError(
                "Holding evaluation artifact write failed."
            ) from error
        return path

    def load(self) -> HoldingConstraintDevelopmentEvaluation:
        path = self.path.resolve()
        if (
            not path.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("Holding evaluation is absent or unsafe.")
        try:
            return HoldingConstraintDevelopmentEvaluation.model_validate_json(
                path.read_bytes()
            )
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "Holding evaluation failed integrity validation."
            ) from error
