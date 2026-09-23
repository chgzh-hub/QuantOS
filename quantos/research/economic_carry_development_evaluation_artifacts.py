"""Atomic immutable storage for M1-43 evaluation and replay evidence."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.economic_carry_development_evaluation_models import (
    EconomicCarryDevelopmentEvaluation,
    EconomicCarryReplayVerification,
)
from quantos.research.exceptions import ResearchProtocolError

_Model = TypeVar("_Model", bound=BaseModel)


class EconomicCarryDevelopmentEvaluationStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def evaluation_path(self) -> Path:
        return self._root / "evaluation.json"

    @property
    def replay_path(self) -> Path:
        return self._root / "replay_verification.json"

    def write_evaluation(self, evaluation: EconomicCarryDevelopmentEvaluation) -> Path:
        return self._write(self.evaluation_path, evaluation)

    def load_evaluation(self) -> EconomicCarryDevelopmentEvaluation:
        return self._load(self.evaluation_path, EconomicCarryDevelopmentEvaluation)

    def write_replay(
        self,
        evaluation: EconomicCarryDevelopmentEvaluation,
        replay: EconomicCarryReplayVerification,
    ) -> Path:
        if not self.evaluation_path.is_file():
            raise ResearchProtocolError(
                "Replay evidence requires its frozen formal evaluation."
            )
        if replay.evaluation_hash != evaluation.evaluation_hash:
            raise ResearchProtocolError("Replay references another evaluation.")
        if self.load_evaluation() != evaluation:
            raise ResearchProtocolError("Frozen evaluation identity differs.")
        return self._write(self.replay_path, replay)

    def load_replay(
        self, evaluation: EconomicCarryDevelopmentEvaluation
    ) -> EconomicCarryReplayVerification:
        replay = self._load(self.replay_path, EconomicCarryReplayVerification)
        if replay.evaluation_hash != evaluation.evaluation_hash:
            raise ResearchProtocolError("Replay references another evaluation.")
        if self.load_evaluation() != evaluation:
            raise ResearchProtocolError("Frozen evaluation identity differs.")
        return replay

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe Economic Carry evidence path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError(
                    "Economic Carry evidence identity conflict."
                )
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("Economic Carry evidence staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError(
                "Economic Carry evidence write failed."
            ) from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("Economic Carry evidence is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "Economic Carry evidence failed integrity validation."
            ) from error
