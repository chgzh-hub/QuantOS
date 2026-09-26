"""Append-only storage for M2-07 engineering-only Assembly artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.strategy_assembly_runtime_engineering_models import (
    StrategyAssemblyRuntimeEngineeringRepair,
    StrategyAssemblyRuntimeHardeningEvaluation,
)

_Model = TypeVar("_Model", bound=BaseModel)


class StrategyAssemblyRuntimeEngineeringStore:
    """Persist deterministic M2-07 facts without replacing an existing identity."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def repair_path(self) -> Path:
        return self._root / "strategy_assembly_runtime_engineering_repair.json"

    @property
    def hardening_path(self) -> Path:
        return self._root / "strategy_assembly_runtime_hardening_evaluation.json"

    def is_empty(self) -> bool:
        return not self.repair_path.exists() and not self.hardening_path.exists()

    def is_complete(self) -> bool:
        return self.repair_path.is_file() and self.hardening_path.is_file()

    def write_repair(self, value: StrategyAssemblyRuntimeEngineeringRepair) -> Path:
        return self._write(self.repair_path, value)

    def write_hardening(
        self,
        repair: StrategyAssemblyRuntimeEngineeringRepair,
        value: StrategyAssemblyRuntimeHardeningEvaluation,
    ) -> Path:
        if not self.repair_path.is_file() or value.repair_hash != repair.repair_hash:
            raise ResearchProtocolError("M2-07 hardening requires its durable repair.")
        if self.load_repair() != repair:
            raise ResearchProtocolError("M2-07 repair authority differs.")
        return self._write(self.hardening_path, value)

    def load_repair(self) -> StrategyAssemblyRuntimeEngineeringRepair:
        return self._load(self.repair_path, StrategyAssemblyRuntimeEngineeringRepair)

    def load_hardening(self) -> StrategyAssemblyRuntimeHardeningEvaluation:
        value = self._load(
            self.hardening_path, StrategyAssemblyRuntimeHardeningEvaluation
        )
        if value.repair_hash != self.load_repair().repair_hash:
            raise ResearchProtocolError("Stored M2-07 hardening authority differs.")
        return value

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe M2-07 artifact path.")
        content = value.model_dump_json(indent=2).encode()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if not path.is_file() or path.read_bytes() != content:
                raise ResearchProtocolError("M2-07 artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("M2-07 artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("M2-07 artifact write failed.") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("M2-07 artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "M2-07 artifact failed integrity validation."
            ) from error
