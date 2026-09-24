"""Append-only storage for M1-46 Economic Carry synthesis and closure."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.economic_carry_failed_validation_closure_models import (
    EconomicCarryFailedValidationEvidenceSynthesis,
    EconomicCarryResearchClosure,
)
from quantos.research.exceptions import ResearchProtocolError

_Model = TypeVar("_Model", bound=BaseModel)


class EconomicCarryFailedValidationClosureStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def synthesis_path(self) -> Path:
        return self._root / "evidence_synthesis.json"

    @property
    def closure_path(self) -> Path:
        return self._root / "research_closure.json"

    def is_empty(self) -> bool:
        return not self.synthesis_path.exists() and not self.closure_path.exists()

    def is_complete(self) -> bool:
        return self.synthesis_path.is_file() and self.closure_path.is_file()

    def write_synthesis(
        self, value: EconomicCarryFailedValidationEvidenceSynthesis
    ) -> Path:
        return self._write(self.synthesis_path, value)

    def write_closure(self, value: EconomicCarryResearchClosure) -> Path:
        if not self.synthesis_path.is_file():
            raise ResearchProtocolError("H5 closure requires durable synthesis.")
        if value.synthesis_hash != self.load_synthesis().synthesis_hash:
            raise ResearchProtocolError("H5 closure references another synthesis.")
        return self._write(self.closure_path, value)

    def load_synthesis(self) -> EconomicCarryFailedValidationEvidenceSynthesis:
        return self._load(
            self.synthesis_path, EconomicCarryFailedValidationEvidenceSynthesis
        )

    def load_closure(self) -> EconomicCarryResearchClosure:
        value = self._load(self.closure_path, EconomicCarryResearchClosure)
        if value.synthesis_hash != self.load_synthesis().synthesis_hash:
            raise ResearchProtocolError("Stored H5 closure authority differs.")
        return value

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe M1-46 artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError("M1-46 artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("M1-46 artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("M1-46 artifact write failed.") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("M1-46 artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "M1-46 artifact failed integrity validation."
            ) from error
