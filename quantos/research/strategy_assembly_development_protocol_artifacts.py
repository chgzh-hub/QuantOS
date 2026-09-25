"""Append-only storage for the immutable M2-02 development protocol."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.strategy_assembly_development_protocol_models import (
    StrategyAssemblyDevelopmentProtocol,
)


class StrategyAssemblyDevelopmentProtocolStore:
    """Persist exactly one immutable M2-02 protocol."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def protocol_path(self) -> Path:
        return self._root / "strategy_assembly_development_protocol.json"

    def is_empty(self) -> bool:
        return not self.protocol_path.exists()

    def write(self, value: StrategyAssemblyDevelopmentProtocol) -> Path:
        path = self.protocol_path
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe M2-02 artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if not path.is_file() or path.read_bytes() != content:
                raise ResearchProtocolError("M2-02 artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("M2-02 artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("M2-02 artifact write failed.") from error
        return path

    def load(self) -> StrategyAssemblyDevelopmentProtocol:
        path = self.protocol_path
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("M2-02 artifact is absent or unsafe.")
        try:
            return StrategyAssemblyDevelopmentProtocol.model_validate_json(
                path.read_bytes()
            )
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "M2-02 artifact failed integrity validation."
            ) from error
