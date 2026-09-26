"""Append-only storage for M2-06 synthesis and research redesign."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.strategy_assembly_failure_synthesis_models import (
    StrategyAssemblyDevelopmentFailureSynthesis,
    StrategyAssemblyNewResearchDesign,
)

_Model = TypeVar("_Model", bound=BaseModel)


class StrategyAssemblyFailureSynthesisStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def synthesis_path(self) -> Path:
        return self._root / "assembly_development_failure_synthesis.json"

    @property
    def design_path(self) -> Path:
        return self._root / "assembly_new_research_design.json"

    def is_empty(self) -> bool:
        return not self.synthesis_path.exists() and not self.design_path.exists()

    def is_complete(self) -> bool:
        return self.synthesis_path.is_file() and self.design_path.is_file()

    def write_synthesis(
        self, value: StrategyAssemblyDevelopmentFailureSynthesis
    ) -> Path:
        return self._write(self.synthesis_path, value)

    def write_design(self, value: StrategyAssemblyNewResearchDesign) -> Path:
        if not self.synthesis_path.is_file():
            raise ResearchProtocolError("New research design requires synthesis.")
        if value.synthesis_hash != self.load_synthesis().synthesis_hash:
            raise ResearchProtocolError("Research design references another synthesis.")
        return self._write(self.design_path, value)

    def load_synthesis(self) -> StrategyAssemblyDevelopmentFailureSynthesis:
        return self._load(
            self.synthesis_path, StrategyAssemblyDevelopmentFailureSynthesis
        )

    def load_design(self) -> StrategyAssemblyNewResearchDesign:
        value = self._load(self.design_path, StrategyAssemblyNewResearchDesign)
        if value.synthesis_hash != self.load_synthesis().synthesis_hash:
            raise ResearchProtocolError("Stored research design authority differs.")
        return value

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe M2-06 artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if not path.is_file() or path.read_bytes() != content:
                raise ResearchProtocolError("M2-06 artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("M2-06 artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("M2-06 artifact write failed.") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("M2-06 artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "M2-06 artifact failed integrity validation."
            ) from error
