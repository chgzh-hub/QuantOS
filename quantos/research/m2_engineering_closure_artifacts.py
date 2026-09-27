"""Append-only storage for M2-08 engineering closure and M3 handoff."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.m2_engineering_closure_models import (
    M2ToM3PortfolioRiskHandoff,
    StrategyAssemblyEngineeringClosure,
)

_Model = TypeVar("_Model", bound=BaseModel)


class M2EngineeringClosureStore:
    """Persist one immutable closure followed by its bound handoff."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def closure_path(self) -> Path:
        return self._root / "strategy_assembly_engineering_closure.json"

    @property
    def handoff_path(self) -> Path:
        return self._root / "m2_to_m3_portfolio_risk_handoff.json"

    def is_empty(self) -> bool:
        return not self.closure_path.exists() and not self.handoff_path.exists()

    def is_complete(self) -> bool:
        return self.closure_path.is_file() and self.handoff_path.is_file()

    def write_closure(self, value: StrategyAssemblyEngineeringClosure) -> Path:
        return self._write(self.closure_path, value)

    def write_handoff(self, value: M2ToM3PortfolioRiskHandoff) -> Path:
        if not self.closure_path.is_file():
            raise ResearchProtocolError("M3 handoff requires durable M2 closure.")
        if value.source_m2_closure_hash != self.load_closure().closure_hash:
            raise ResearchProtocolError("M3 handoff references another M2 closure.")
        return self._write(self.handoff_path, value)

    def load_closure(self) -> StrategyAssemblyEngineeringClosure:
        return self._load(self.closure_path, StrategyAssemblyEngineeringClosure)

    def load_handoff(self) -> M2ToM3PortfolioRiskHandoff:
        value = self._load(self.handoff_path, M2ToM3PortfolioRiskHandoff)
        if value.source_m2_closure_hash != self.load_closure().closure_hash:
            raise ResearchProtocolError("Stored M3 handoff authority differs.")
        return value

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe M2-08 artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if not path.is_file() or path.read_bytes() != content:
                raise ResearchProtocolError("M2-08 artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("M2-08 artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("M2-08 artifact write failed.") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("M2-08 artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "M2-08 artifact failed integrity validation."
            ) from error
