"""Atomic immutable local artifacts for M1-14 sealed holdout execution."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holdout_execution_models import (
    BoundHoldoutExecutionAuthorization,
    HoldoutEvaluationAttempt,
    HoldoutEvaluationCompletion,
    HoldoutEvaluationLifecycle,
    StrictHoldoutEvaluationResult,
    StrictHoldoutExecutionSeal,
    StrictHoldoutObservationRecord,
)

_Model = TypeVar("_Model", bound=BaseModel)


class StrictHoldoutExecutionArtifactStore:
    """Fixed-name store that permits exactly one formal observation."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def authorization_path(self) -> Path:
        return self._root / "authorization.json"

    @property
    def seal_path(self) -> Path:
        return self._root / "execution-seal.json"

    @property
    def attempt_path(self) -> Path:
        return self._root / "lifecycle" / "attempt.json"

    @property
    def completion_path(self) -> Path:
        return self._root / "lifecycle" / "completion.json"

    @property
    def formal_result_path(self) -> Path:
        return self._root / "results" / "formal.json"

    @property
    def replay_result_path(self) -> Path:
        return self._root / "results" / "replay.json"

    @property
    def observation_path(self) -> Path:
        return self._root / "observations" / "first-observation.json"

    def is_empty(self) -> bool:
        return not any(
            path.exists()
            for path in (
                self.authorization_path,
                self.seal_path,
                self.attempt_path,
                self.completion_path,
                self.formal_result_path,
                self.replay_result_path,
                self.observation_path,
            )
        )

    def write_authorization(self, value: BoundHoldoutExecutionAuthorization) -> Path:
        return self._write(self.authorization_path, value)

    def write_seal(self, value: StrictHoldoutExecutionSeal) -> Path:
        return self._write(self.seal_path, value)

    def write_attempt(self, value: HoldoutEvaluationAttempt) -> Path:
        return self._write(self.attempt_path, value)

    def write_formal_result(self, value: StrictHoldoutEvaluationResult) -> Path:
        return self._write(self.formal_result_path, value)

    def write_replay_result(self, value: StrictHoldoutEvaluationResult) -> Path:
        return self._write(self.replay_result_path, value)

    def write_observation(self, value: StrictHoldoutObservationRecord) -> Path:
        if self.observation_count() != 0:
            existing = self.load_observation()
            if existing != value:
                raise ResearchProtocolError(
                    "A strict holdout first-observation already exists."
                )
        return self._write(self.observation_path, value)

    def write_completion(self, value: HoldoutEvaluationCompletion) -> Path:
        if not self.observation_path.is_file() or not self.formal_result_path.is_file():
            raise ResearchProtocolError(
                "Holdout completion requires result and observation artifacts."
            )
        return self._write(self.completion_path, value)

    def load_authorization(self) -> BoundHoldoutExecutionAuthorization:
        return self._load(self.authorization_path, BoundHoldoutExecutionAuthorization)

    def load_seal(self) -> StrictHoldoutExecutionSeal:
        return self._load(self.seal_path, StrictHoldoutExecutionSeal)

    def load_attempt(self) -> HoldoutEvaluationAttempt:
        return self._load(self.attempt_path, HoldoutEvaluationAttempt)

    def load_completion(self) -> HoldoutEvaluationCompletion:
        return self._load(self.completion_path, HoldoutEvaluationCompletion)

    def load_formal_result(self) -> StrictHoldoutEvaluationResult:
        return self._load(self.formal_result_path, StrictHoldoutEvaluationResult)

    def load_replay_result(self) -> StrictHoldoutEvaluationResult:
        return self._load(self.replay_result_path, StrictHoldoutEvaluationResult)

    def load_observation(self) -> StrictHoldoutObservationRecord:
        return self._load(self.observation_path, StrictHoldoutObservationRecord)

    def observation_count(self) -> int:
        directory = self.observation_path.parent
        return len(tuple(directory.glob("*.json"))) if directory.is_dir() else 0

    def lifecycle_state(self) -> HoldoutEvaluationLifecycle:
        if self.completion_path.is_file():
            self.load_completion()
            return HoldoutEvaluationLifecycle.EVALUATED
        if self.attempt_path.is_file():
            self.load_attempt()
            return HoldoutEvaluationLifecycle.EVALUATION_ATTEMPTED_INCOMPLETE
        return HoldoutEvaluationLifecycle.FETCHED_NOT_EVALUATED

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or not resolved.is_file():
            raise ResearchProtocolError("Holdout execution artifact is absent.")
        try:
            return model.model_validate_json(resolved.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "Holdout execution artifact failed integrity validation."
            ) from error

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root):
            raise ResearchProtocolError("Unsafe holdout execution artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        resolved.parent.mkdir(parents=True, exist_ok=True)
        if resolved.exists():
            if resolved.read_bytes() != content:
                raise ResearchProtocolError("Holdout artifact identity conflict.")
            return resolved
        temporary = resolved.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("Holdout artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, resolved)
        except OSError as error:
            raise ResearchProtocolError("Holdout artifact write failed.") from error
        return resolved
