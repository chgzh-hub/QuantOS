"""Append-only storage for M1-47 program synthesis and closure artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.m1_program_closure_models import (
    M1ResearchProgramClosure,
    M1ResearchProgramSynthesis,
)

_Model = TypeVar("_Model", bound=BaseModel)


class M1ResearchProgramClosureStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def synthesis_path(self) -> Path:
        return self._root / "program_synthesis.json"

    @property
    def closure_path(self) -> Path:
        return self._root / "program_closure.json"

    def is_empty(self) -> bool:
        return not self.synthesis_path.exists() and not self.closure_path.exists()

    def is_complete(self) -> bool:
        return self.synthesis_path.is_file() and self.closure_path.is_file()

    def write_synthesis(self, value: M1ResearchProgramSynthesis) -> Path:
        return self._write(self.synthesis_path, value)

    def write_closure(self, value: M1ResearchProgramClosure) -> Path:
        if not self.synthesis_path.is_file():
            raise ResearchProtocolError("M1 closure requires durable synthesis.")
        if value.synthesis_hash != self.load_synthesis().synthesis_hash:
            raise ResearchProtocolError("M1 closure references another synthesis.")
        return self._write(self.closure_path, value)

    def load_synthesis(self) -> M1ResearchProgramSynthesis:
        return self._load(self.synthesis_path, M1ResearchProgramSynthesis)

    def load_closure(self) -> M1ResearchProgramClosure:
        value = self._load(self.closure_path, M1ResearchProgramClosure)
        if value.synthesis_hash != self.load_synthesis().synthesis_hash:
            raise ResearchProtocolError("Stored M1 closure authority differs.")
        return value

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe M1-47 artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError("M1-47 artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("M1-47 artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("M1-47 artifact write failed.") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("M1-47 artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "M1-47 artifact failed integrity validation."
            ) from error
