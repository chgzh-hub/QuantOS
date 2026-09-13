"""Atomic immutable storage for M1-18 protocol artifacts."""

import os
from pathlib import Path

from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.hypothesis_development_protocol import (
    HypothesisDevelopmentProtocol,
)


class HypothesisDevelopmentProtocolStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def path(self) -> Path:
        return self._root / "protocol.json"

    def write(self, protocol: HypothesisDevelopmentProtocol) -> Path:
        path = self.path.resolve()
        if not path.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe Development protocol artifact path.")
        content = protocol.model_dump_json(indent=2).encode()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError("Development protocol identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("Development protocol write failed.") from error
        return path

    def load(self) -> HypothesisDevelopmentProtocol:
        path = self.path.resolve()
        if (
            not path.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError(
                "Development protocol artifact is absent or unsafe."
            )
        try:
            return HypothesisDevelopmentProtocol.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "Development protocol failed integrity validation."
            ) from error
