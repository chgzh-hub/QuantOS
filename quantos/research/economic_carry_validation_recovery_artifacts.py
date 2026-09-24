"""Append-only storage for M1-45R failed-attempt governance evidence."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.economic_carry_validation_recovery_models import (
    EconomicCarryValidationExposureAudit,
    EconomicCarryValidationFailedAttempt,
    EconomicCarryValidationRecoveryDecision,
)
from quantos.research.exceptions import ResearchProtocolError

_Model = TypeVar("_Model", bound=BaseModel)


class EconomicCarryValidationRecoveryStore:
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
    def recovery_amendment_path(self) -> Path:
        return self._root / "recovery_amendment.json"

    def is_empty(self) -> bool:
        return not any(path.exists() for path in self._paths())

    def is_complete(self) -> bool:
        return all(path.is_file() for path in self._paths())

    def write_failed_attempt(self, value: EconomicCarryValidationFailedAttempt) -> Path:
        return self._write(self.failed_attempt_path, value)

    def write_exposure_audit(self, value: EconomicCarryValidationExposureAudit) -> Path:
        if not self.failed_attempt_path.is_file():
            raise ResearchProtocolError("Exposure audit requires failed attempt.")
        if value.failed_attempt_hash != self.load_failed_attempt().failed_attempt_hash:
            raise ResearchProtocolError("Exposure audit references another attempt.")
        return self._write(self.exposure_audit_path, value)

    def write_recovery_decision(
        self, value: EconomicCarryValidationRecoveryDecision
    ) -> Path:
        if not self.exposure_audit_path.is_file():
            raise ResearchProtocolError("Recovery decision requires exposure audit.")
        failed = self.load_failed_attempt()
        audit = self.load_exposure_audit()
        if (
            value.failed_attempt_hash != failed.failed_attempt_hash
            or value.exposure_audit_hash != audit.exposure_audit_hash
        ):
            raise ResearchProtocolError("Recovery decision authority differs.")
        if value.replacement_authorization_allowed:
            raise ResearchProtocolError("Case 2 cannot authorize a replacement.")
        return self._write(self.recovery_decision_path, value)

    def load_failed_attempt(self) -> EconomicCarryValidationFailedAttempt:
        return self._load(
            self.failed_attempt_path, EconomicCarryValidationFailedAttempt
        )

    def load_exposure_audit(self) -> EconomicCarryValidationExposureAudit:
        value = self._load(
            self.exposure_audit_path, EconomicCarryValidationExposureAudit
        )
        if value.failed_attempt_hash != self.load_failed_attempt().failed_attempt_hash:
            raise ResearchProtocolError("Stored exposure audit authority differs.")
        return value

    def load_recovery_decision(self) -> EconomicCarryValidationRecoveryDecision:
        value = self._load(
            self.recovery_decision_path, EconomicCarryValidationRecoveryDecision
        )
        if (
            value.failed_attempt_hash != self.load_failed_attempt().failed_attempt_hash
            or value.exposure_audit_hash
            != self.load_exposure_audit().exposure_audit_hash
        ):
            raise ResearchProtocolError("Stored recovery decision differs.")
        return value

    def _paths(self) -> tuple[Path, Path, Path]:
        return (
            self.failed_attempt_path,
            self.exposure_audit_path,
            self.recovery_decision_path,
        )

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe M1-45R artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError("M1-45R artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("M1-45R artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("M1-45R artifact write failed.") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("M1-45R artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "M1-45R artifact failed integrity validation."
            ) from error
