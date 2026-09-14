"""Atomic immutable storage for the M1-24 protocol."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holding_constraint_development_protocol import (
    HoldingConstraintDevelopmentProtocol,
)


class HoldingConstraintDevelopmentProtocolStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def path(self) -> Path:
        return self._root / "protocol.json"

    def write(self, protocol: HoldingConstraintDevelopmentProtocol) -> Path:
        path = self.path.resolve()
        if not path.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe Holding Constraint protocol path.")
        content = protocol.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError(
                    "Holding Constraint protocol identity conflict."
                )
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError(
                "Holding Constraint protocol staging conflict."
            )
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError(
                "Holding Constraint protocol write failed."
            ) from error
        return path

    def load(self) -> HoldingConstraintDevelopmentProtocol:
        path = self.path.resolve()
        if (
            not path.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError(
                "Holding Constraint protocol is absent or unsafe."
            )
        try:
            return HoldingConstraintDevelopmentProtocol.model_validate_json(
                path.read_bytes()
            )
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "Holding Constraint protocol failed integrity validation."
            ) from error
