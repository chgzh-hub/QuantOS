"""Atomic immutable storage for the M1-19 Development evaluation."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.signal_persistence_development_models import (
    SignalPersistenceDevelopmentEvaluation,
)


class SignalPersistenceDevelopmentEvaluationStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def path(self) -> Path:
        return self._root / "evaluation.json"

    def write(self, evaluation: SignalPersistenceDevelopmentEvaluation) -> Path:
        path = self.path.resolve()
        if not path.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe Development evaluation artifact path.")
        content = evaluation.model_dump_json(indent=2).encode()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError("Development evaluation identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("Development evaluation staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError(
                "Development evaluation artifact write failed."
            ) from error
        return path

    def load(self) -> SignalPersistenceDevelopmentEvaluation:
        path = self.path.resolve()
        if (
            not path.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError(
                "Development evaluation artifact is absent or unsafe."
            )
        try:
            return SignalPersistenceDevelopmentEvaluation.model_validate_json(
                path.read_bytes()
            )
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "Development evaluation artifact failed integrity validation."
            ) from error
