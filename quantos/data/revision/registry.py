"""Content-addressed immutable storage for revision governance artifacts."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import ValidationError

from quantos.data.reference.exceptions import ReferenceDataStorageError
from quantos.data.revision.models import (
    CanonicalCorporateActionSnapshotBinding,
    HistoricalRevisionRegistry,
)


class HistoricalRevisionRegistryStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def registry_path(self, registry_hash: str) -> Path:
        return self._root / "registries" / f"{registry_hash}.json"

    def binding_path(self, binding_hash: str) -> Path:
        return self._root / "snapshot-bindings" / f"{binding_hash}.json"

    def write_registry(self, registry: HistoricalRevisionRegistry) -> Path:
        return self._write_immutable(
            self.registry_path(registry.registry_hash),
            registry.model_dump_json(indent=2).encode("utf-8"),
        )

    def load_registry(self, registry_hash: str) -> HistoricalRevisionRegistry:
        path = self._safe_existing(self.registry_path(registry_hash))
        try:
            registry = HistoricalRevisionRegistry.model_validate_json(path.read_bytes())
        except (OSError, ValueError, ValidationError) as error:
            raise ReferenceDataStorageError(
                "Historical Revision Registry is invalid."
            ) from error
        if registry.registry_hash != registry_hash:
            raise ReferenceDataStorageError(
                "Historical Revision Registry identity is inconsistent."
            )
        return registry

    def write_binding(
        self, binding: CanonicalCorporateActionSnapshotBinding
    ) -> Path:
        return self._write_immutable(
            self.binding_path(binding.binding_hash),
            binding.model_dump_json(indent=2).encode("utf-8"),
        )

    def load_binding(
        self, binding_hash: str
    ) -> CanonicalCorporateActionSnapshotBinding:
        path = self._safe_existing(self.binding_path(binding_hash))
        try:
            binding = CanonicalCorporateActionSnapshotBinding.model_validate_json(
                path.read_bytes()
            )
        except (OSError, ValueError, ValidationError) as error:
            raise ReferenceDataStorageError(
                "Historical revision Snapshot binding is invalid."
            ) from error
        if binding.binding_hash != binding_hash:
            raise ReferenceDataStorageError(
                "Historical revision Snapshot binding identity is inconsistent."
            )
        return binding

    def _safe_existing(self, path: Path) -> Path:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ReferenceDataStorageError(
                "Historical revision artifact is absent or unsafe."
            )
        return resolved

    def _write_immutable(self, path: Path, content: bytes) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root):
            raise ReferenceDataStorageError("Historical revision path is unsafe.")
        resolved.parent.mkdir(parents=True, exist_ok=True)
        if resolved.exists():
            if resolved.is_symlink() or resolved.read_bytes() != content:
                raise ReferenceDataStorageError(
                    "Historical revision artifact identity conflict."
                )
            return resolved
        temporary = resolved.with_suffix(".tmp")
        if temporary.exists() or temporary.is_symlink():
            raise ReferenceDataStorageError(
                "Historical revision artifact staging conflict."
            )
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, resolved)
        except OSError as error:
            raise ReferenceDataStorageError(
                "Historical revision artifact write failed safely."
            ) from error
        return resolved
