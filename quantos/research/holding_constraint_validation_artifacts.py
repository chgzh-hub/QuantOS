"""Atomic immutable storage for the M1-26 Validation Protocol and Seal."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holding_constraint_validation_models import (
    HoldingConstraintValidationProtocol,
    HoldingConstraintValidationSeal,
)

_Model = TypeVar("_Model", bound=BaseModel)


class HoldingConstraintValidationProtocolStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def protocol_path(self) -> Path:
        return self._root / "validation_protocol.json"

    @property
    def seal_path(self) -> Path:
        return self._root / "validation_seal.json"

    def write_protocol(self, value: HoldingConstraintValidationProtocol) -> Path:
        return self._write(self.protocol_path, value)

    def write_seal(self, value: HoldingConstraintValidationSeal) -> Path:
        if not self.protocol_path.is_file():
            raise ResearchProtocolError("Protocol must be durable before its Seal.")
        return self._write(self.seal_path, value)

    def load_protocol(self) -> HoldingConstraintValidationProtocol:
        return self._load(self.protocol_path, HoldingConstraintValidationProtocol)

    def load_seal(self) -> HoldingConstraintValidationSeal:
        seal = self._load(self.seal_path, HoldingConstraintValidationSeal)
        protocol = self.load_protocol()
        if (
            seal.protocol_hash != protocol.protocol_hash
            or seal.validation_snapshot_hash != protocol.validation_snapshot_hash
            or seal.selected_parameter_hash
            != protocol.selected_candidate.parameter_hash
            or seal.comparator_parameter_hash != protocol.comparator.parameter_hash
            or seal.strategy_version_id != protocol.strategy_version_id
            or seal.universe != protocol.universe
            or seal.validation_range != protocol.validation_range
        ):
            raise ResearchProtocolError("Validation Protocol and Seal differ.")
        return seal

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe Holding Validation artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError("Validation artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("Validation artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("Validation artifact write failed.") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("Validation artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "Validation artifact failed integrity validation."
            ) from error
