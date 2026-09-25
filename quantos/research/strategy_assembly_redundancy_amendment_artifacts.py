"""Append-only storage for M2-03 evidence and M2-04 amendment artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.strategy_assembly_redundancy_amendment_models import (
    StrategyAssemblyDevelopmentBlockedAttempt,
    StrategyAssemblyDevelopmentEffectiveProtocol,
    StrategyAssemblyDevelopmentProtocolAmendment,
)

_Model = TypeVar("_Model", bound=BaseModel)


class StrategyAssemblyRedundancyAmendmentStore:
    """Persist the three M2-04 artifacts in authority order."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def blocked_attempt_path(self) -> Path:
        return self._root / "m2_03_blocked_attempt.json"

    @property
    def amendment_path(self) -> Path:
        return self._root / "redundancy_protocol_amendment.json"

    @property
    def effective_protocol_path(self) -> Path:
        return self._root / "effective_development_protocol.json"

    def is_empty(self) -> bool:
        return not any(
            path.exists()
            for path in (
                self.blocked_attempt_path,
                self.amendment_path,
                self.effective_protocol_path,
            )
        )

    def is_complete(self) -> bool:
        return all(
            path.is_file()
            for path in (
                self.blocked_attempt_path,
                self.amendment_path,
                self.effective_protocol_path,
            )
        )

    def write_blocked_attempt(
        self, value: StrategyAssemblyDevelopmentBlockedAttempt
    ) -> Path:
        return self._write(self.blocked_attempt_path, value)

    def write_amendment(
        self, value: StrategyAssemblyDevelopmentProtocolAmendment
    ) -> Path:
        if not self.blocked_attempt_path.is_file():
            raise ResearchProtocolError("Amendment requires blocked-attempt evidence.")
        blocked = self.load_blocked_attempt()
        if value.blocked_attempt_hash != blocked.blocked_attempt_hash:
            raise ResearchProtocolError("Amendment references another blocked attempt.")
        return self._write(self.amendment_path, value)

    def write_effective_protocol(
        self, value: StrategyAssemblyDevelopmentEffectiveProtocol
    ) -> Path:
        if not self.amendment_path.is_file():
            raise ResearchProtocolError("Effective protocol requires an amendment.")
        amendment = self.load_amendment()
        if (
            value.original_protocol_hash != amendment.original_protocol_hash
            or value.amendment_hash != amendment.amendment_hash
        ):
            raise ResearchProtocolError("Effective protocol authority differs.")
        return self._write(self.effective_protocol_path, value)

    def load_blocked_attempt(self) -> StrategyAssemblyDevelopmentBlockedAttempt:
        return self._load(
            self.blocked_attempt_path,
            StrategyAssemblyDevelopmentBlockedAttempt,
        )

    def load_amendment(self) -> StrategyAssemblyDevelopmentProtocolAmendment:
        value = self._load(
            self.amendment_path,
            StrategyAssemblyDevelopmentProtocolAmendment,
        )
        if (
            value.blocked_attempt_hash
            != self.load_blocked_attempt().blocked_attempt_hash
        ):
            raise ResearchProtocolError("Stored amendment authority differs.")
        return value

    def load_effective_protocol(
        self,
    ) -> StrategyAssemblyDevelopmentEffectiveProtocol:
        value = self._load(
            self.effective_protocol_path,
            StrategyAssemblyDevelopmentEffectiveProtocol,
        )
        amendment = self.load_amendment()
        if (
            value.original_protocol_hash != amendment.original_protocol_hash
            or value.amendment_hash != amendment.amendment_hash
        ):
            raise ResearchProtocolError("Stored effective protocol authority differs.")
        return value

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe M2-04 artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if not path.is_file() or path.read_bytes() != content:
                raise ResearchProtocolError("M2-04 artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("M2-04 artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("M2-04 artifact write failed.") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("M2-04 artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "M2-04 artifact failed integrity validation."
            ) from error
