"""Append-only immutable storage for the single M1-45 observation."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.economic_carry_validation_execution_models import (
    EconomicCarryValidationAuthorization,
    EconomicCarryValidationAuthorizationConsumption,
    EconomicCarryValidationEvaluation,
    EconomicCarryValidationObservation,
    EconomicCarryValidationReplay,
)
from quantos.research.exceptions import ResearchProtocolError

_Model = TypeVar("_Model", bound=BaseModel)


class EconomicCarryValidationExecutionStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def authorization_path(self) -> Path:
        return self._root / "authorization.json"

    @property
    def consumption_path(self) -> Path:
        return self._root / "authorization_consumption.json"

    @property
    def evaluation_path(self) -> Path:
        return self._root / "evaluation.json"

    @property
    def observation_path(self) -> Path:
        return self._root / "observation.json"

    @property
    def replay_path(self) -> Path:
        return self._root / "replay_verification.json"

    def is_empty(self) -> bool:
        return not any(path.exists() for path in self._paths())

    def is_complete(self) -> bool:
        return all(path.is_file() for path in self._paths())

    def write_authorization(
        self,
        value: EconomicCarryValidationAuthorization,
    ) -> Path:
        return self._write(self.authorization_path, value)

    def write_consumption(
        self,
        value: EconomicCarryValidationAuthorizationConsumption,
    ) -> Path:
        if not self.authorization_path.is_file():
            raise ResearchProtocolError("Consumption requires its Authorization.")
        if self.load_authorization().authorization_hash != value.authorization_hash:
            raise ResearchProtocolError("Consumption references another Authorization.")
        return self._write(self.consumption_path, value)

    def write_evaluation(self, value: EconomicCarryValidationEvaluation) -> Path:
        if not self.consumption_path.is_file():
            raise ResearchProtocolError("Evaluation requires consumed Authorization.")
        consumption = self.load_consumption()
        if (
            value.authorization_hash != consumption.authorization_hash
            or value.authorization_consumption_hash != consumption.consumption_hash
        ):
            raise ResearchProtocolError("Evaluation authority differs.")
        return self._write(self.evaluation_path, value)

    def write_observation(self, value: EconomicCarryValidationObservation) -> Path:
        if not self.evaluation_path.is_file():
            raise ResearchProtocolError("Observation requires its frozen Evaluation.")
        evaluation = self.load_evaluation()
        if value.evaluation_hash != evaluation.evaluation_hash:
            raise ResearchProtocolError("Observation references another Evaluation.")
        return self._write(self.observation_path, value)

    def write_replay(self, value: EconomicCarryValidationReplay) -> Path:
        if not self.observation_path.is_file():
            raise ResearchProtocolError("Replay requires the formal Observation.")
        if value.formal_evaluation_hash != self.load_evaluation().evaluation_hash:
            raise ResearchProtocolError("Replay references another Evaluation.")
        return self._write(self.replay_path, value)

    def load_authorization(self) -> EconomicCarryValidationAuthorization:
        return self._load(
            self.authorization_path,
            EconomicCarryValidationAuthorization,
        )

    def load_consumption(
        self,
    ) -> EconomicCarryValidationAuthorizationConsumption:
        value = self._load(
            self.consumption_path,
            EconomicCarryValidationAuthorizationConsumption,
        )
        if value.authorization_hash != self.load_authorization().authorization_hash:
            raise ResearchProtocolError("Stored consumption authority differs.")
        return value

    def load_evaluation(self) -> EconomicCarryValidationEvaluation:
        value = self._load(
            self.evaluation_path,
            EconomicCarryValidationEvaluation,
        )
        consumption = self.load_consumption()
        if (
            value.authorization_hash != consumption.authorization_hash
            or value.authorization_consumption_hash != consumption.consumption_hash
        ):
            raise ResearchProtocolError("Stored Evaluation authority differs.")
        return value

    def load_observation(self) -> EconomicCarryValidationObservation:
        value = self._load(
            self.observation_path,
            EconomicCarryValidationObservation,
        )
        if value.evaluation_hash != self.load_evaluation().evaluation_hash:
            raise ResearchProtocolError("Stored Observation differs.")
        return value

    def load_replay(self) -> EconomicCarryValidationReplay:
        value = self._load(self.replay_path, EconomicCarryValidationReplay)
        if value.formal_evaluation_hash != self.load_evaluation().evaluation_hash:
            raise ResearchProtocolError("Stored Replay differs.")
        return value

    def observation_count(self) -> int:
        return int(self.observation_path.is_file())

    def _paths(self) -> tuple[Path, Path, Path, Path, Path]:
        return (
            self.authorization_path,
            self.consumption_path,
            self.evaluation_path,
            self.observation_path,
            self.replay_path,
        )

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe Economic Carry artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError(
                    "Economic Carry artifact identity conflict."
                )
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError(
                "Economic Carry artifact staging conflict."
            )
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError(
                "Economic Carry artifact write failed."
            ) from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("Economic Carry artifact is absent.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "Economic Carry artifact failed integrity validation."
            ) from error
