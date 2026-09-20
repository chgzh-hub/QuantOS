"""Atomic immutable storage for M1-34 semantic and amendment artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.turnover_control_semantic_models import (
    TurnoverControlReadinessAmendment,
    TurnoverControlSemanticSpecification,
)

_Model = TypeVar("_Model", bound=BaseModel)


class TurnoverControlSemanticArtifactStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def specification_path(self) -> Path:
        return self._root / "turnover_control_semantic_specification.json"

    @property
    def amendment_path(self) -> Path:
        return self._root / "turnover_control_readiness_amendment.json"

    def is_empty(self) -> bool:
        return not self.specification_path.exists() and not self.amendment_path.exists()

    def write_specification(self, value: TurnoverControlSemanticSpecification) -> Path:
        return self._write(self.specification_path, value)

    def write_amendment(self, value: TurnoverControlReadinessAmendment) -> Path:
        if not self.specification_path.is_file():
            raise ResearchProtocolError(
                "Turnover Control amendment requires its semantic specification."
            )
        specification = self.load_specification()
        if value.semantic_specification_hash != specification.specification_hash:
            raise ResearchProtocolError(
                "Turnover Control amendment references a different specification."
            )
        return self._write(self.amendment_path, value)

    def load_specification(self) -> TurnoverControlSemanticSpecification:
        return self._load(self.specification_path, TurnoverControlSemanticSpecification)

    def load_amendment(self) -> TurnoverControlReadinessAmendment:
        amendment = self._load(self.amendment_path, TurnoverControlReadinessAmendment)
        specification = self.load_specification()
        if amendment.semantic_specification_hash != specification.specification_hash:
            raise ResearchProtocolError(
                "Turnover Control amendment references a different specification."
            )
        return amendment

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe M1-34 artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError("M1-34 artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("M1-34 artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("M1-34 artifact write failed.") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("M1-34 artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "M1-34 artifact failed integrity validation."
            ) from error
