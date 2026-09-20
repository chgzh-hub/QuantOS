"""Atomic immutable storage for M1-33 closure and readiness artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.hypothesis3_closure_hypothesis4_readiness_models import (
    ExposureControlResearchClosure,
    TurnoverControlResearchReadiness,
)

_Model = TypeVar("_Model", bound=BaseModel)


class Hypothesis3ClosureHypothesis4ReadinessStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def closure_path(self) -> Path:
        return self._root / "exposure_control_closure.json"

    @property
    def readiness_path(self) -> Path:
        return self._root / "turnover_control_readiness.json"

    def is_empty(self) -> bool:
        return not self.closure_path.exists() and not self.readiness_path.exists()

    def write_closure(self, value: ExposureControlResearchClosure) -> Path:
        return self._write(self.closure_path, value)

    def write_readiness(self, value: TurnoverControlResearchReadiness) -> Path:
        if not self.closure_path.is_file():
            raise ResearchProtocolError(
                "Hypothesis 4 readiness requires Hypothesis 3 closure."
            )
        closure = self.load_closure()
        if value.hypothesis_3_closure_hash != closure.closure_hash:
            raise ResearchProtocolError(
                "Hypothesis 4 readiness references a different closure."
            )
        return self._write(self.readiness_path, value)

    def load_closure(self) -> ExposureControlResearchClosure:
        return self._load(self.closure_path, ExposureControlResearchClosure)

    def load_readiness(self) -> TurnoverControlResearchReadiness:
        readiness = self._load(self.readiness_path, TurnoverControlResearchReadiness)
        closure = self.load_closure()
        if readiness.hypothesis_3_closure_hash != closure.closure_hash:
            raise ResearchProtocolError(
                "M1-33 readiness and closure identities differ."
            )
        return readiness

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe M1-33 artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError("M1-33 artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("M1-33 artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("M1-33 artifact write failed.") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("M1-33 artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "M1-33 artifact failed integrity validation."
            ) from error
