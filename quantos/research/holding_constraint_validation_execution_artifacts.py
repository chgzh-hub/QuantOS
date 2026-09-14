"""Immutable lifecycle store for one logical M1-27 Validation observation."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holding_constraint_validation_execution_models import (
    HoldingConstraintValidationEvaluation,
    HoldingConstraintValidationReplay,
    HoldingValidationEvaluationAttempt,
    HoldingValidationObservationRecord,
)
from quantos.research.holding_constraint_validation_models import (
    HoldingConstraintValidationExecutionAuthorization,
)

_Model = TypeVar("_Model", bound=BaseModel)


class HoldingConstraintValidationExecutionStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def authorization_path(self) -> Path:
        return self._root / "authorization.json"

    @property
    def attempt_path(self) -> Path:
        return self._root / "attempt.json"

    @property
    def evaluation_path(self) -> Path:
        return self._root / "evaluation.json"

    @property
    def observation_path(self) -> Path:
        return self._root / "observation.json"

    @property
    def replay_path(self) -> Path:
        return self._root / "replay.json"

    def is_empty(self) -> bool:
        return not any(path.exists() for path in self._paths())

    def is_complete(self) -> bool:
        return all(path.is_file() for path in self._paths())

    def write_authorization(
        self, value: HoldingConstraintValidationExecutionAuthorization
    ) -> Path:
        return self._write(self.authorization_path, value)

    def write_attempt(self, value: HoldingValidationEvaluationAttempt) -> Path:
        if not self.authorization_path.is_file():
            raise ResearchProtocolError(
                "Holding Validation attempt requires persisted authorization."
            )
        return self._write(self.attempt_path, value)

    def write_evaluation(
        self, value: HoldingConstraintValidationEvaluation
    ) -> Path:
        if not self.attempt_path.is_file():
            raise ResearchProtocolError(
                "Holding Validation evaluation requires an attempt."
            )
        return self._write(self.evaluation_path, value)

    def write_observation(self, value: HoldingValidationObservationRecord) -> Path:
        if not self.evaluation_path.is_file():
            raise ResearchProtocolError(
                "Holding Validation observation requires a frozen evaluation."
            )
        return self._write(self.observation_path, value)

    def write_replay(self, value: HoldingConstraintValidationReplay) -> Path:
        if not self.observation_path.is_file():
            raise ResearchProtocolError(
                "Holding Validation replay requires the logical observation."
            )
        return self._write(self.replay_path, value)

    def load_authorization(
        self,
    ) -> HoldingConstraintValidationExecutionAuthorization:
        return self._load(
            self.authorization_path, HoldingConstraintValidationExecutionAuthorization
        )

    def load_attempt(self) -> HoldingValidationEvaluationAttempt:
        return self._load(self.attempt_path, HoldingValidationEvaluationAttempt)

    def load_evaluation(self) -> HoldingConstraintValidationEvaluation:
        return self._load(self.evaluation_path, HoldingConstraintValidationEvaluation)

    def load_observation(self) -> HoldingValidationObservationRecord:
        observation = self._load(
            self.observation_path, HoldingValidationObservationRecord
        )
        if observation.evaluation_hash != self.load_evaluation().evaluation_hash:
            raise ResearchProtocolError(
                "Holding Validation observation and evaluation differ."
            )
        return observation

    def load_replay(self) -> HoldingConstraintValidationReplay:
        replay = self._load(self.replay_path, HoldingConstraintValidationReplay)
        if replay.formal_evaluation_hash != self.load_evaluation().evaluation_hash:
            raise ResearchProtocolError(
                "Holding Validation replay and evaluation differ."
            )
        return replay

    def observation_count(self) -> int:
        return int(self.observation_path.is_file())

    def _paths(self) -> tuple[Path, Path, Path, Path, Path]:
        return (
            self.authorization_path,
            self.attempt_path,
            self.evaluation_path,
            self.observation_path,
            self.replay_path,
        )

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe Holding Validation artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError(
                    "Holding Validation artifact identity conflict."
                )
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError(
                "Holding Validation artifact staging conflict."
            )
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError(
                "Holding Validation artifact write failed."
            ) from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError(
                "Holding Validation artifact is absent or unsafe."
            )
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "Holding Validation artifact failed integrity validation."
            ) from error
