"""Immutable, integrity-checked local artifacts for governed OOS research."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.oos_models import OOSObservationRecord, RealMarketOOSResult


class RealMarketOOSArtifactStore:
    """Persist research-only JSON below a caller-owned ignored data root."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def write_result(self, result: RealMarketOOSResult) -> Path:
        return self._write_immutable(
            self._safe_path("rounds", f"{result.experiment_id}.json"),
            result.model_dump_json(indent=2).encode("utf-8"),
        )

    def write_observation(self, record: OOSObservationRecord) -> Path:
        return self._write_immutable(
            self._safe_path("observations", f"{record.observation_id}.json"),
            record.model_dump_json(indent=2).encode("utf-8"),
        )

    def validate(self, path: Path, expected_hash: str) -> None:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or not resolved.is_file():
            raise ResearchProtocolError("Research artifact path is invalid.")
        if self._sha256(resolved.read_bytes()) != expected_hash:
            raise ResearchProtocolError("Research artifact content hash mismatch.")

    @staticmethod
    def content_hash(path: Path) -> str:
        return RealMarketOOSArtifactStore._sha256(path.read_bytes())

    def _safe_path(self, directory: str, filename: str) -> Path:
        path = (self._root / directory / filename).resolve()
        if not path.is_relative_to(self._root):
            raise ResearchProtocolError("Refusing unsafe research artifact path.")
        return path

    @staticmethod
    def _write_immutable(path: Path, content: bytes) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError("Research artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("Research artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("Research artifact write failed.") from error
        return path

    @staticmethod
    def _sha256(content: bytes) -> str:
        return hashlib.sha256(content).hexdigest()


def load_result(path: Path) -> RealMarketOOSResult:
    """Reload a result through strict schema and canonical hash validation."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ResearchProtocolError(
            "Research result artifact is unreadable."
        ) from error
    return RealMarketOOSResult.model_validate(document)


def load_observation(path: Path) -> OOSObservationRecord:
    """Reload one immutable OOS observation record."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ResearchProtocolError(
            "OOS observation artifact is unreadable."
        ) from error
    return OOSObservationRecord.model_validate(document)
