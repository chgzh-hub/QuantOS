"""Append-only storage for M1-48 closure and handoff artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.m1_engineering_closure_models import (
    M1EngineeringClosure,
    M1ToM2Handoff,
)

_Model = TypeVar("_Model", bound=BaseModel)


class M1EngineeringClosureStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def handoff_path(self) -> Path:
        return self._root / "m1_to_m2_handoff.json"

    @property
    def closure_path(self) -> Path:
        return self._root / "m1_engineering_closure.json"

    def is_empty(self) -> bool:
        return not self.handoff_path.exists() and not self.closure_path.exists()

    def is_complete(self) -> bool:
        return self.handoff_path.is_file() and self.closure_path.is_file()

    def write_handoff(self, value: M1ToM2Handoff) -> Path:
        return self._write(self.handoff_path, value)

    def write_closure(self, value: M1EngineeringClosure) -> Path:
        if not self.handoff_path.is_file():
            raise ResearchProtocolError("Engineering closure requires durable handoff.")
        if value.m2_handoff_hash != self.load_handoff().handoff_hash:
            raise ResearchProtocolError(
                "Engineering closure references another handoff."
            )
        return self._write(self.closure_path, value)

    def load_handoff(self) -> M1ToM2Handoff:
        return self._load(self.handoff_path, M1ToM2Handoff)

    def load_closure(self) -> M1EngineeringClosure:
        value = self._load(self.closure_path, M1EngineeringClosure)
        if value.m2_handoff_hash != self.load_handoff().handoff_hash:
            raise ResearchProtocolError("Stored engineering closure authority differs.")
        return value

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe M1-48 artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError("M1-48 artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("M1-48 artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("M1-48 artifact write failed.") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("M1-48 artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "M1-48 artifact failed integrity validation."
            ) from error
