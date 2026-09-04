"""Shared manifest-last atomic infrastructure for fixed Reference datasets."""

import os
import shutil
import tempfile
from pathlib import Path
from uuid import UUID, uuid4

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from pydantic import ValidationError

from quantos.data.exceptions import (
    DataStorageError,
    DuplicateIngestionError,
    UnsupportedSchemaVersionError,
)
from quantos.data.reference.exceptions import (
    ReferenceDataCorruptionError,
    ReferenceDataRecoveryRequiredError,
    ReferenceDataStorageError,
)
from quantos.data.reference.models import (
    REFERENCE_MANIFEST_SCHEMA_VERSION,
    ReferenceFileMetadata,
    ReferenceManifest,
)
from quantos.data.storage.models import IngestionReceipt


class ReferenceAtomicInfrastructure:
    """Provide path safety and manifest-last replacement to Reference stores."""

    def __init__(self, root: Path) -> None:
        self.datahub_root = root.resolve()
        self.root = self.datahub_root / "reference"
        self.manifest_path = self.root / "manifest.json"

    def load_manifest(self, *, require_exists: bool = False) -> ReferenceManifest:
        self.ensure_root_safe()
        if not self.manifest_path.exists():
            if require_exists:
                raise ReferenceDataCorruptionError("Reference manifest is missing.")
            return ReferenceManifest()
        if self.manifest_path.is_symlink() or not self.manifest_path.is_file():
            raise ReferenceDataCorruptionError("Reference manifest path is unsafe.")
        try:
            manifest = ReferenceManifest.model_validate_json(
                self.manifest_path.read_text(encoding="utf-8")
            )
        except (OSError, ValidationError, ValueError) as error:
            raise ReferenceDataCorruptionError(
                "Reference manifest JSON is invalid."
            ) from error
        if manifest.manifest_version != REFERENCE_MANIFEST_SCHEMA_VERSION:
            raise UnsupportedSchemaVersionError(
                f"Unsupported Reference manifest version: {manifest.manifest_version}."
            )
        self.ensure_unique_file_identity(manifest.files)
        return manifest

    def write_manifest_atomic(self, manifest: ReferenceManifest) -> None:
        self.ensure_root_safe()
        self.root.mkdir(parents=True, exist_ok=True)
        payload = manifest.model_dump_json(indent=2).encode()
        temporary: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=self.root, prefix=".manifest-", delete=False
            ) as stream:
                temporary = Path(stream.name)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.manifest_path)
        except OSError as error:
            raise ReferenceDataStorageError(
                "Reference manifest could not be written atomically."
            ) from error
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()

    @staticmethod
    def ensure_ingestion_available(
        manifest: ReferenceManifest, ingestion_id: UUID
    ) -> None:
        if any(
            item.ingestion_id == ingestion_id for item in manifest.completed_ingestions
        ):
            raise DuplicateIngestionError(
                "The Reference ingestion ID has already completed successfully."
            )

    @staticmethod
    def ensure_unique_file_identity(
        entries: tuple[ReferenceFileMetadata, ...],
    ) -> None:
        file_ids: set[UUID] = set()
        paths: set[str] = set()
        for entry in entries:
            if entry.file_id in file_ids or entry.relative_path in paths:
                raise ReferenceDataCorruptionError(
                    "Reference manifest contains duplicate file identity."
                )
            file_ids.add(entry.file_id)
            paths.add(entry.relative_path)

    def commit_staged(
        self,
        manifest: ReferenceManifest,
        entries: tuple[ReferenceFileMetadata, ...],
        *,
        receipt: IngestionReceipt,
        staging_root: Path,
    ) -> None:
        replaced_partitions = {self._logical_partition(entry) for entry in entries}
        moved: list[tuple[Path, Path, Path | None]] = []
        try:
            for entry in entries:
                relative = Path(entry.relative_path)
                staged = self.safe_path_under(staging_root, relative)
                target = self.safe_absolute_path(relative)
                if target.exists():
                    raise ReferenceDataStorageError(
                        "Immutable Reference file path already exists."
                    )
                target.parent.mkdir(parents=True, exist_ok=True)
                backup: Path | None = None
                moved.append((target, staged, backup))
                os.replace(staged, target)
            retained = tuple(
                entry
                for entry in manifest.files
                if self._logical_partition(entry) not in replaced_partitions
            )
            updated = tuple(
                sorted(
                    (*retained, *entries),
                    key=lambda item: (item.schema_name.value, item.relative_path),
                )
            )
            self.write_manifest_atomic(
                ReferenceManifest(
                    files=updated,
                    completed_ingestions=manifest.completed_ingestions + (receipt,),
                )
            )
        except Exception as error:
            rollback_error = self._rollback_replacements(moved)
            if rollback_error is not None:
                raise ReferenceDataRecoveryRequiredError(
                    "Reference commit failed and rollback is incomplete; "
                    "staging was preserved for recovery."
                ) from rollback_error
            if isinstance(error, DataStorageError):
                raise
            raise ReferenceDataStorageError(
                "Reference commit failed and was rolled back safely."
            ) from error

    @staticmethod
    def _logical_partition(entry: ReferenceFileMetadata) -> tuple[object, ...]:
        return (
            entry.schema_name,
            entry.exchange,
            entry.partition_year,
            entry.adjustment_type,
        )

    @staticmethod
    def _rollback_replacements(
        moved: list[tuple[Path, Path, Path | None]],
    ) -> OSError | None:
        for target, staged, backup in reversed(moved):
            try:
                if target.exists():
                    staged.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(target, staged)
                if backup is not None and backup.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(backup, target)
            except OSError as error:
                return error
        return None

    @staticmethod
    def write_parquet_atomic(table: pa.Table, target: Path) -> None:
        temporary = target.with_name(f".{target.name}.{uuid4()}.tmp")
        try:
            pq.write_table(table, temporary)
            with temporary.open("rb") as stream:
                os.fsync(stream.fileno())
            os.replace(temporary, target)
        except (OSError, ValueError, pa.ArrowException) as error:
            raise ReferenceDataStorageError(
                "Reference Parquet could not be written atomically."
            ) from error
        finally:
            if temporary.exists():
                temporary.unlink()

    def staging_path(self, ingestion_id: UUID) -> Path:
        self.ensure_root_safe()
        container = self.root / ".staging"
        if container.is_symlink():
            raise ReferenceDataStorageError(
                "Reference staging root must not be a symbolic link."
            )
        base = container.resolve()
        if base.parent != self.root.resolve():
            raise ReferenceDataStorageError(
                "Reference staging root escapes the Reference root."
            )
        candidate = (base / str(ingestion_id)).resolve()
        if candidate.parent != base:
            raise ReferenceDataStorageError("Invalid Reference staging path.")
        return candidate

    @staticmethod
    def safe_path_under(root: Path, relative_path: Path) -> Path:
        if relative_path.is_absolute():
            raise ReferenceDataStorageError("Reference paths must be relative.")
        resolved_root = root.resolve()
        candidate = (resolved_root / relative_path).resolve()
        if not candidate.is_relative_to(resolved_root):
            raise ReferenceDataStorageError("Reference path escapes its root.")
        return candidate

    def safe_absolute_path(self, relative_path: Path) -> Path:
        if relative_path.is_absolute():
            raise ReferenceDataCorruptionError(
                "Reference manifest paths must be relative."
            )
        self.ensure_root_safe()
        candidate = (self.root / relative_path).resolve()
        if not candidate.is_relative_to(self.root.resolve()):
            raise ReferenceDataCorruptionError(
                "Reference manifest path escapes the Reference root."
            )
        return candidate

    def ensure_root_safe(self) -> None:
        if self.root.is_symlink():
            raise ReferenceDataCorruptionError(
                "Reference root must not be a symbolic link."
            )

    def cleanup_staging_path(self, path: Path) -> None:
        container = self.root / ".staging"
        if container.is_symlink():
            return
        base = container.resolve()
        try:
            UUID(path.name)
        except ValueError:
            return
        if path.parent.resolve() != base or path.is_symlink():
            return
        try:
            if path.is_dir():
                shutil.rmtree(path)
            base.rmdir()
        except OSError:
            return
