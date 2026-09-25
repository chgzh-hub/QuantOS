"""Append-only storage for M2-05 formal evaluation and replay evidence."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.strategy_assembly_development_evaluation_models import (
    StrategyAssemblyDevelopmentEvaluation,
    StrategyAssemblyReplayVerification,
)

_Model = TypeVar("_Model", bound=BaseModel)


class StrategyAssemblyDevelopmentEvaluationStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def evaluation_path(self) -> Path:
        return self._root / "strategy_assembly_development_evaluation.json"

    @property
    def replay_path(self) -> Path:
        return self._root / "strategy_assembly_development_replay.json"

    def is_empty(self) -> bool:
        return not self.evaluation_path.exists() and not self.replay_path.exists()

    def write_evaluation(self, value: StrategyAssemblyDevelopmentEvaluation) -> Path:
        return self._write(self.evaluation_path, value)

    def write_replay(
        self,
        evaluation: StrategyAssemblyDevelopmentEvaluation,
        value: StrategyAssemblyReplayVerification,
    ) -> Path:
        if not self.evaluation_path.is_file():
            raise ResearchProtocolError("Replay requires a durable evaluation.")
        if (
            value.evaluation_hash != evaluation.evaluation_hash
            or self.load_evaluation() != evaluation
        ):
            raise ResearchProtocolError("Replay references another evaluation.")
        return self._write(self.replay_path, value)

    def load_evaluation(self) -> StrategyAssemblyDevelopmentEvaluation:
        return self._load(self.evaluation_path, StrategyAssemblyDevelopmentEvaluation)

    def load_replay(
        self, evaluation: StrategyAssemblyDevelopmentEvaluation
    ) -> StrategyAssemblyReplayVerification:
        value = self._load(self.replay_path, StrategyAssemblyReplayVerification)
        if value.evaluation_hash != evaluation.evaluation_hash:
            raise ResearchProtocolError("Stored replay authority differs.")
        return value

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe M2-05 artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if not path.is_file() or path.read_bytes() != content:
                raise ResearchProtocolError("M2-05 artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("M2-05 artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("M2-05 artifact write failed.") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("M2-05 artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "M2-05 artifact failed integrity validation."
            ) from error
