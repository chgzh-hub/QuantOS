"""Append-only M2-05R failed-attempt governance storage."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.strategy_assembly_development_failure_models import (
    StrategyAssemblyDevelopmentExposureAudit,
    StrategyAssemblyDevelopmentFailedAttempt,
    StrategyAssemblyDevelopmentRecoveryDecision,
)

_Model = TypeVar("_Model", bound=BaseModel)


class StrategyAssemblyDevelopmentFailureStore:
    """Store the three actual Case-3 artifacts without recovery authority."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def failed_attempt_path(self) -> Path:
        return self._root / "failed_attempt.json"

    @property
    def exposure_audit_path(self) -> Path:
        return self._root / "exposure_audit.json"

    @property
    def recovery_decision_path(self) -> Path:
        return self._root / "recovery_decision.json"

    @property
    def recovery_eligibility_path(self) -> Path:
        return self._root / "recovery_eligibility.json"

    def is_empty(self) -> bool:
        return not any(path.exists() for path in self._all_paths())

    def is_complete(self) -> bool:
        return all(path.is_file() for path in self._required_paths()) and not (
            self.recovery_eligibility_path.exists()
        )

    def write_failed_attempt(
        self, value: StrategyAssemblyDevelopmentFailedAttempt
    ) -> Path:
        return self._write(self.failed_attempt_path, value)

    def write_exposure_audit(
        self, value: StrategyAssemblyDevelopmentExposureAudit
    ) -> Path:
        if not self.failed_attempt_path.is_file():
            raise ResearchProtocolError("Exposure audit requires failed attempt.")
        if value.failed_attempt_hash != self.load_failed_attempt().failed_attempt_hash:
            raise ResearchProtocolError("Exposure audit references another attempt.")
        return self._write(self.exposure_audit_path, value)

    def write_recovery_decision(
        self, value: StrategyAssemblyDevelopmentRecoveryDecision
    ) -> Path:
        if not self.exposure_audit_path.is_file():
            raise ResearchProtocolError("Recovery decision requires exposure audit.")
        failed = self.load_failed_attempt()
        audit = self.load_exposure_audit()
        if (
            value.failed_attempt_hash != failed.failed_attempt_hash
            or value.exposure_audit_hash != audit.exposure_audit_hash
            or value.controlled_recovery_authorized
            or value.recovery_eligibility_artifact != "NONE"
        ):
            raise ResearchProtocolError("Case 3 cannot authorize clean recovery.")
        return self._write(self.recovery_decision_path, value)

    def load_failed_attempt(self) -> StrategyAssemblyDevelopmentFailedAttempt:
        return self._load(
            self.failed_attempt_path, StrategyAssemblyDevelopmentFailedAttempt
        )

    def load_exposure_audit(self) -> StrategyAssemblyDevelopmentExposureAudit:
        value = self._load(
            self.exposure_audit_path, StrategyAssemblyDevelopmentExposureAudit
        )
        if value.failed_attempt_hash != self.load_failed_attempt().failed_attempt_hash:
            raise ResearchProtocolError("Stored exposure audit authority differs.")
        return value

    def load_recovery_decision(
        self,
    ) -> StrategyAssemblyDevelopmentRecoveryDecision:
        value = self._load(
            self.recovery_decision_path,
            StrategyAssemblyDevelopmentRecoveryDecision,
        )
        if (
            value.failed_attempt_hash != self.load_failed_attempt().failed_attempt_hash
            or value.exposure_audit_hash
            != self.load_exposure_audit().exposure_audit_hash
        ):
            raise ResearchProtocolError("Stored recovery decision authority differs.")
        return value

    def _required_paths(self) -> tuple[Path, Path, Path]:
        return (
            self.failed_attempt_path,
            self.exposure_audit_path,
            self.recovery_decision_path,
        )

    def _all_paths(self) -> tuple[Path, Path, Path, Path]:
        return (*self._required_paths(), self.recovery_eligibility_path)

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe M2-05R artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if not path.is_file() or path.read_bytes() != content:
                raise ResearchProtocolError("M2-05R artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("M2-05R artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("M2-05R artifact write failed.") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("M2-05R artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "M2-05R artifact failed integrity validation."
            ) from error
