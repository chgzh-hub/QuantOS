"""Immutable filesystem artifacts for the M1-17 dataset foundation."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import ValidationError

from quantos.data.exceptions import DataStorageError
from quantos.data.real_market.independent_research_models import (
    IndependentResearchDatasetQualification,
    ResearchDatasetFoundationBinding,
)

QUALIFICATION_FILENAME = "qualification.json"
BINDING_FILENAME = "binding.json"


class IndependentResearchDatasetArtifactStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def qualification_path(self) -> Path:
        return self._root / QUALIFICATION_FILENAME

    @property
    def binding_path(self) -> Path:
        return self._root / BINDING_FILENAME

    def write_qualification(
        self, value: IndependentResearchDatasetQualification
    ) -> Path:
        return self._write(self.qualification_path, value.model_dump_json(indent=2))

    def write_binding(self, value: ResearchDatasetFoundationBinding) -> Path:
        return self._write(self.binding_path, value.model_dump_json(indent=2))

    def load_qualification(self) -> IndependentResearchDatasetQualification:
        try:
            return IndependentResearchDatasetQualification.model_validate_json(
                self._read(self.qualification_path)
            )
        except (ValidationError, ValueError) as error:
            raise DataStorageError(
                "Independent Dataset qualification failed integrity validation."
            ) from error

    def load_binding(self) -> ResearchDatasetFoundationBinding:
        try:
            return ResearchDatasetFoundationBinding.model_validate_json(
                self._read(self.binding_path)
            )
        except (ValidationError, ValueError) as error:
            raise DataStorageError(
                "Independent Dataset binding failed integrity validation."
            ) from error

    def _read(self, path: Path) -> bytes:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or resolved.is_symlink()
            or not resolved.is_file()
        ):
            raise DataStorageError("Independent Dataset artifact is absent or unsafe.")
        try:
            return resolved.read_bytes()
        except OSError as error:
            raise DataStorageError(
                "Independent Dataset artifact could not be read."
            ) from error

    def _write(self, path: Path, content: str) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root):
            raise DataStorageError("Unsafe Independent Dataset artifact path.")
        payload = content.encode("utf-8")
        resolved.parent.mkdir(parents=True, exist_ok=True)
        if resolved.exists():
            if resolved.read_bytes() != payload:
                raise DataStorageError(
                    "Independent Dataset artifact identity conflict."
                )
            return resolved
        temporary = resolved.with_suffix(".tmp")
        if temporary.exists():
            raise DataStorageError("Independent Dataset artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, resolved)
        except OSError as error:
            raise DataStorageError(
                "Independent Dataset artifact write failed."
            ) from error
        return resolved
