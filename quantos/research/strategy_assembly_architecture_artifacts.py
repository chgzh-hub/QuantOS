"""Append-only storage for M2-01 architecture artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.strategy_assembly_architecture_models import (
    StrategyAssemblyArchitectureDecision,
    StrategyAssemblySemanticSpecification,
)

_Model = TypeVar("_Model", bound=BaseModel)


class StrategyAssemblyArchitectureStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def decision_path(self) -> Path:
        return self._root / "architecture_decision.json"

    @property
    def specification_path(self) -> Path:
        return self._root / "semantic_specification.json"

    def is_empty(self) -> bool:
        return not self.decision_path.exists() and not self.specification_path.exists()

    def is_complete(self) -> bool:
        return self.decision_path.is_file() and self.specification_path.is_file()

    def write_decision(self, value: StrategyAssemblyArchitectureDecision) -> Path:
        return self._write(self.decision_path, value)

    def write_specification(self, value: StrategyAssemblySemanticSpecification) -> Path:
        if not self.decision_path.is_file():
            raise ResearchProtocolError("Semantic specification requires a decision.")
        if value.architecture_decision_hash != self.load_decision().decision_hash:
            raise ResearchProtocolError("Specification references another decision.")
        return self._write(self.specification_path, value)

    def load_decision(self) -> StrategyAssemblyArchitectureDecision:
        return self._load(self.decision_path, StrategyAssemblyArchitectureDecision)

    def load_specification(self) -> StrategyAssemblySemanticSpecification:
        value = self._load(
            self.specification_path, StrategyAssemblySemanticSpecification
        )
        if value.architecture_decision_hash != self.load_decision().decision_hash:
            raise ResearchProtocolError("Stored specification authority differs.")
        return value

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe M2-01 artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError("M2-01 artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("M2-01 artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("M2-01 artifact write failed.") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("M2-01 artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "M2-01 artifact failed integrity validation."
            ) from error
