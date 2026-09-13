"""Atomic immutable stores for the two M1-23 freeze artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holding_constraint_readiness_models import (
    HoldingConstraintResearchReadiness,
    SignalPersistenceResearchClosure,
)

_Model = TypeVar("_Model", bound=BaseModel)


class HypothesisClosureReadinessStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def closure_path(self) -> Path:
        return self._root / "signal_persistence_closure.json"

    @property
    def readiness_path(self) -> Path:
        return self._root / "holding_constraint_readiness.json"

    def is_empty(self) -> bool:
        return not self.closure_path.exists() and not self.readiness_path.exists()

    def write_closure(self, value: SignalPersistenceResearchClosure) -> Path:
        return self._write(self.closure_path, value)

    def write_readiness(self, value: HoldingConstraintResearchReadiness) -> Path:
        if not self.closure_path.is_file():
            raise ResearchProtocolError(
                "Holding readiness requires Hypothesis 1 closure."
            )
        return self._write(self.readiness_path, value)

    def load_closure(self) -> SignalPersistenceResearchClosure:
        return self._load(self.closure_path, SignalPersistenceResearchClosure)

    def load_readiness(self) -> HoldingConstraintResearchReadiness:
        return self._load(self.readiness_path, HoldingConstraintResearchReadiness)

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe M1-23 artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError("M1-23 artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("M1-23 artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("M1-23 artifact write failed.") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("M1-23 artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "M1-23 artifact failed integrity validation."
            ) from error
