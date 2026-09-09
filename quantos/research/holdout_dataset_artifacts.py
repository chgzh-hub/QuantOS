"""Atomic immutable persistence for M1-13 qualification and binding facts."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import ValidationError

from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holdout_dataset_models import (
    BoundHoldoutDataset,
    HoldoutDatasetLockArtifact,
    HoldoutDatasetQualification,
)

HOLDOUT_DATASET_LOCK_FILENAME = "spy-arcx-2025-bound-dataset.json"


class HoldoutDatasetArtifactStore:
    """Persist one authoritative immutable M1-13 dataset lock."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def lock_path(self) -> Path:
        return self._root / HOLDOUT_DATASET_LOCK_FILENAME

    def create(
        self,
        qualification: HoldoutDatasetQualification,
        binding: BoundHoldoutDataset,
    ) -> HoldoutDatasetLockArtifact:
        candidate = HoldoutDatasetLockArtifact.create(qualification, binding)
        if self.lock_path.exists():
            existing = self.load()
            if existing.binding.bound_dataset_hash == binding.bound_dataset_hash:
                return existing
            raise ResearchProtocolError(
                "A conflicting Bound Holdout Dataset artifact already exists."
            )
        self._write_immutable(candidate)
        return candidate

    def load(self) -> HoldoutDatasetLockArtifact:
        path = self.lock_path
        if (
            not path.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("Bound Holdout Dataset artifact is missing.")
        try:
            return HoldoutDatasetLockArtifact.model_validate_json(
                path.read_text(encoding="utf-8")
            )
        except (OSError, ValidationError) as error:
            raise ResearchProtocolError(
                "Bound Holdout Dataset artifact failed integrity validation."
            ) from error

    def _write_immutable(self, artifact: HoldoutDatasetLockArtifact) -> None:
        self._root.mkdir(parents=True, exist_ok=True)
        temporary = self._root / f".{HOLDOUT_DATASET_LOCK_FILENAME}.tmp"
        if self.lock_path.exists() or temporary.exists():
            raise ResearchProtocolError("Bound Holdout Dataset staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(canonical_json_bytes(artifact.model_dump(mode="json")))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.lock_path)
        except OSError as error:
            raise ResearchProtocolError(
                "Bound Holdout Dataset artifact could not be persisted atomically."
            ) from error
