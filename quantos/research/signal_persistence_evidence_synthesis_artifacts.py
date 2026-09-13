"""Atomic immutable storage for the M1-22 evidence synthesis."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.signal_persistence_evidence_synthesis_models import (
    SignalPersistenceEvidenceSynthesis,
)


class SignalPersistenceEvidenceSynthesisStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def path(self) -> Path:
        return self._root / "synthesis.json"

    def write(self, synthesis: SignalPersistenceEvidenceSynthesis) -> Path:
        path = self.path.resolve()
        if not path.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe evidence-synthesis artifact path.")
        content = synthesis.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError("Evidence-synthesis identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("Evidence-synthesis staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("Evidence-synthesis write failed.") from error
        return path

    def load(self) -> SignalPersistenceEvidenceSynthesis:
        path = self.path.resolve()
        if (
            not path.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError(
                "Evidence-synthesis artifact is absent or unsafe."
            )
        try:
            return SignalPersistenceEvidenceSynthesis.model_validate_json(
                path.read_bytes()
            )
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "Evidence-synthesis artifact failed integrity validation."
            ) from error
