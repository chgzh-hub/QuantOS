"""Atomic immutable storage for the M1-20 Validation protocol and seal."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.signal_persistence_validation_models import (
    SignalPersistenceValidationProtocol,
    ValidationProtocolSeal,
)

_Model = TypeVar("_Model", bound=BaseModel)


class SignalPersistenceValidationProtocolStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def protocol_path(self) -> Path:
        return self._root / "validation_protocol.json"

    @property
    def seal_path(self) -> Path:
        return self._root / "validation_seal.json"

    def write_protocol(
        self, protocol: SignalPersistenceValidationProtocol
    ) -> Path:
        return self._write(self.protocol_path, protocol)

    def write_seal(self, seal: ValidationProtocolSeal) -> Path:
        return self._write(self.seal_path, seal)

    def load_protocol(self) -> SignalPersistenceValidationProtocol:
        return self._load(self.protocol_path, SignalPersistenceValidationProtocol)

    def load_seal(self) -> ValidationProtocolSeal:
        seal = self._load(self.seal_path, ValidationProtocolSeal)
        protocol = self.load_protocol()
        if (
            seal.protocol_hash != protocol.protocol_hash
            or seal.validation_snapshot_hash != protocol.validation_snapshot_hash
        ):
            raise ResearchProtocolError(
                "Validation protocol and seal identities differ."
            )
        return seal

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe Validation artifact path.")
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
            raise ResearchProtocolError(
                "Validation artifact write failed."
            ) from error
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
