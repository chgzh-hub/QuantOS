"""Atomic immutable storage for the M1-42 Development protocol."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import ValidationError

from quantos.research.economic_carry_development_protocol import (
    EconomicCarryDevelopmentProtocol,
)
from quantos.research.exceptions import ResearchProtocolError


class EconomicCarryDevelopmentProtocolStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def path(self) -> Path:
        return self._root / "protocol.json"

    def write(self, protocol: EconomicCarryDevelopmentProtocol) -> Path:
        path = self.path.resolve()
        if not path.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe Economic Carry protocol path.")
        content = protocol.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError(
                    "Economic Carry protocol identity conflict."
                )
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("Economic Carry protocol staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError(
                "Economic Carry protocol write failed."
            ) from error
        return path

    def load(self) -> EconomicCarryDevelopmentProtocol:
        path = self.path.resolve()
        if (
            not path.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError(
                "Economic Carry protocol is absent or unsafe."
            )
        try:
            return EconomicCarryDevelopmentProtocol.model_validate_json(
                path.read_bytes()
            )
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "Economic Carry protocol failed integrity validation."
            ) from error
