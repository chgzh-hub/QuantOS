"""Atomic immutable filesystem store for Dataset Snapshots."""

import builtins
import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path
from uuid import UUID

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from pydantic import ValidationError

from quantos.core.models import Instrument
from quantos.data.snapshot.exceptions import (
    DatasetSnapshotError,
    SnapshotAlreadyExistsError,
    SnapshotValidationError,
)
from quantos.data.snapshot.hashing import (
    canonical_json_bytes,
    compute_instrument_fingerprint,
    compute_snapshot_hash,
    instrument_document,
)
from quantos.data.snapshot.models import (
    DATASET_SNAPSHOT_SCHEMA_VERSION,
    DatasetComponent,
    DatasetComponentType,
    DatasetProvenance,
    DatasetSnapshot,
    SnapshotValidationIssue,
    SnapshotValidationIssueType,
    SnapshotValidationReport,
)
from quantos.data.storage.store import compute_file_sha256

_SNAPSHOT_SCHEMA = "quantos.dataset_snapshot"
_INSTRUMENT_SCHEMA = "quantos.instrument_snapshot"


class DatasetSnapshotStore:
    """Create and read UUID-named snapshots without update or delete APIs."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()
        self._snapshots_root = self._root / "snapshots"

    @property
    def root(self) -> Path:
        return self._root

    def create(
        self, snapshot: DatasetSnapshot, instruments: Sequence[Instrument]
    ) -> DatasetSnapshot:
        """Atomically commit a fully formed immutable snapshot."""
        frozen = tuple(instruments)
        self._ensure_snapshot_root_safe()
        final = self._snapshot_path(snapshot.snapshot_id)
        if final.exists() or final.is_symlink():
            raise SnapshotAlreadyExistsError("Dataset Snapshot already exists.")
        self._verify_model_before_write(snapshot, frozen)

        staging_parent = self._snapshots_root / ".staging"
        if staging_parent.is_symlink():
            raise DatasetSnapshotError("Snapshot staging root is unsafe.")
        staging = staging_parent / str(snapshot.snapshot_id)
        if staging.exists() or staging.is_symlink():
            raise DatasetSnapshotError("Snapshot staging directory already exists.")
        try:
            staging.mkdir(parents=True, exist_ok=False)
            self._write_bytes_atomic(
                staging / "instruments.json",
                canonical_json_bytes(instrument_document(frozen)),
            )
            self._write_bytes_atomic(
                staging / "snapshot.json",
                canonical_json_bytes(self._snapshot_document(snapshot)),
            )
            issues = self._validate_loaded(
                snapshot,
                snapshot_dir=staging,
                instruments_path=staging / "instruments.json",
            )
            if issues:
                raise SnapshotValidationError(
                    "Staged Dataset Snapshot failed validation."
                )
            self._snapshots_root.mkdir(parents=True, exist_ok=True)
            os.replace(staging, final)
            self._fsync_directory(self._snapshots_root)
        except (DatasetSnapshotError, OSError) as error:
            self._cleanup_staging(staging)
            if isinstance(error, DatasetSnapshotError):
                raise
            raise DatasetSnapshotError(
                "Dataset Snapshot could not be committed atomically."
            ) from error
        self._cleanup_staging(staging)
        return snapshot

    def get(self, snapshot_id: UUID) -> DatasetSnapshot:
        directory = self._snapshot_path(snapshot_id)
        if directory.is_symlink() or not directory.is_dir():
            raise SnapshotValidationError(
                "Dataset Snapshot directory is missing or unsafe."
            )
        path = directory / "snapshot.json"
        if path.is_symlink() or not path.is_file():
            raise SnapshotValidationError(
                "Dataset Snapshot manifest is missing or unsafe."
            )
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            if (
                not isinstance(document, dict)
                or document.get("schema") != _SNAPSHOT_SCHEMA
            ):
                raise ValueError("unexpected snapshot schema")
            payload = {key: value for key, value in document.items() if key != "schema"}
            snapshot = DatasetSnapshot.model_validate(payload)
        except (OSError, ValueError, ValidationError, json.JSONDecodeError) as error:
            raise SnapshotValidationError(
                "Dataset Snapshot manifest is invalid."
            ) from error
        if snapshot.snapshot_id != snapshot_id:
            raise SnapshotValidationError("Dataset Snapshot identity is inconsistent.")
        if snapshot.schema_version != DATASET_SNAPSHOT_SCHEMA_VERSION:
            raise SnapshotValidationError(
                "Dataset Snapshot schema version is unsupported."
            )
        return snapshot

    def list(self) -> tuple[DatasetSnapshot, ...]:
        if not self._snapshots_root.exists():
            return ()
        self._ensure_snapshot_root_safe()
        snapshots: builtins.list[DatasetSnapshot] = []
        for candidate in self._snapshots_root.iterdir():
            if candidate.name == ".staging" or candidate.is_symlink():
                continue
            try:
                snapshot_id = UUID(candidate.name)
            except ValueError:
                continue
            snapshots.append(self.get(snapshot_id))
        return tuple(
            sorted(snapshots, key=lambda item: (item.created_at, item.snapshot_id.hex))
        )

    def exists(self, snapshot_id: UUID) -> bool:
        path = self._snapshot_path(snapshot_id)
        return path.is_dir() and not path.is_symlink()

    def validate(self, snapshot_id: UUID) -> SnapshotValidationReport:
        try:
            snapshot = self.get(snapshot_id)
            directory = self._snapshot_path(snapshot_id)
            issues = self._validate_loaded(
                snapshot,
                snapshot_dir=directory,
                instruments_path=directory / "instruments.json",
            )
        except SnapshotValidationError as error:
            issues = (
                SnapshotValidationIssue(
                    issue_type=SnapshotValidationIssueType.INVALID_SNAPSHOT,
                    message=str(error),
                ),
            )
        return SnapshotValidationReport(valid=not issues, issues=issues)

    def require_valid(self, snapshot_id: UUID) -> DatasetSnapshot:
        snapshot = self.get(snapshot_id)
        report = self.validate(snapshot_id)
        if not report.valid:
            raise SnapshotValidationError("Dataset Snapshot validation failed closed.")
        return snapshot

    def load_instruments(self, snapshot_id: UUID) -> tuple[Instrument, ...]:
        self.require_valid(snapshot_id)
        return self._read_instruments(
            self._snapshot_path(snapshot_id) / "instruments.json"
        )

    def provenance(self, snapshot_id: UUID) -> DatasetProvenance:
        snapshot = self.require_valid(snapshot_id)
        return DatasetProvenance(
            snapshot_id=snapshot.snapshot_id,
            snapshot_hash=snapshot.snapshot_hash,
            created_at=snapshot.created_at,
            source_components=snapshot.components,
            instrument_fingerprint=snapshot.instrument_fingerprint.fingerprint,
        )

    def component_path(self, component: DatasetComponent) -> Path:
        return self._safe_datahub_path(component.relative_path)

    def _verify_model_before_write(
        self, snapshot: DatasetSnapshot, instruments: tuple[Instrument, ...]
    ) -> None:
        if snapshot.schema_version != DATASET_SNAPSHOT_SCHEMA_VERSION:
            raise SnapshotValidationError(
                "Dataset Snapshot schema version is unsupported."
            )
        if not instruments:
            raise SnapshotValidationError("Frozen Instrument data must not be empty.")
        fingerprint = compute_instrument_fingerprint(instruments)
        if (
            fingerprint != snapshot.instrument_fingerprint.fingerprint
            or len(instruments) != snapshot.instrument_fingerprint.record_count
        ):
            raise SnapshotValidationError("Instrument fingerprint is inconsistent.")
        expected_hash = compute_snapshot_hash(
            scope=snapshot.scope, components=snapshot.components
        )
        if expected_hash != snapshot.snapshot_hash:
            raise SnapshotValidationError(
                "Dataset Snapshot content hash is inconsistent."
            )
        instrument_components = tuple(
            item
            for item in snapshot.components
            if item.component_type is DatasetComponentType.INSTRUMENT_MASTER
        )
        expected_path = f"snapshots/{snapshot.snapshot_id}/instruments.json"
        payload_hash = hashlib.sha256(
            canonical_json_bytes(instrument_document(instruments))
        ).hexdigest()
        if (
            len(instrument_components) != 1
            or instrument_components[0].relative_path != expected_path
            or instrument_components[0].content_hash != payload_hash
        ):
            raise SnapshotValidationError("Instrument component is inconsistent.")

    def _validate_loaded(
        self,
        snapshot: DatasetSnapshot,
        *,
        snapshot_dir: Path,
        instruments_path: Path,
    ) -> tuple[SnapshotValidationIssue, ...]:
        issues: builtins.list[SnapshotValidationIssue] = []
        expected_hash = compute_snapshot_hash(
            scope=snapshot.scope, components=snapshot.components
        )
        if expected_hash != snapshot.snapshot_hash:
            issues.append(
                self._issue(
                    SnapshotValidationIssueType.SNAPSHOT_HASH_MISMATCH,
                    "Snapshot content hash does not match.",
                )
            )
        for component in snapshot.components:
            path = (
                instruments_path
                if component.component_type is DatasetComponentType.INSTRUMENT_MASTER
                else self._safe_component_path(component, issues)
            )
            if path is None:
                continue
            if path.is_symlink() or not path.is_file():
                issues.append(
                    self._component_issue(
                        component,
                        SnapshotValidationIssueType.FILE_MISSING,
                        "Pinned component is missing or unsafe.",
                    )
                )
                continue
            try:
                actual_hash = compute_file_sha256(path)
            except OSError:
                issues.append(
                    self._component_issue(
                        component,
                        SnapshotValidationIssueType.FILE_MISSING,
                        "Pinned component cannot be read.",
                    )
                )
                continue
            if actual_hash != component.content_hash:
                issues.append(
                    self._component_issue(
                        component,
                        SnapshotValidationIssueType.HASH_MISMATCH,
                        "Pinned component content hash does not match.",
                    )
                )
                continue
            if component.component_type is DatasetComponentType.INSTRUMENT_MASTER:
                self._validate_instruments(component, path, snapshot, issues)
            else:
                self._validate_parquet(component, path, issues)
        self._validate_scope_components(snapshot, issues)
        if snapshot_dir.is_symlink() or not snapshot_dir.is_dir():
            issues.append(
                self._issue(
                    SnapshotValidationIssueType.UNSAFE_PATH,
                    "Snapshot directory is unsafe.",
                )
            )
        return tuple(issues)

    def _safe_component_path(
        self,
        component: DatasetComponent,
        issues: builtins.list[SnapshotValidationIssue],
    ) -> Path | None:
        try:
            return self._safe_datahub_path(component.relative_path)
        except SnapshotValidationError:
            issues.append(
                self._component_issue(
                    component,
                    SnapshotValidationIssueType.UNSAFE_PATH,
                    "Pinned component path escapes the DataHub root.",
                )
            )
            return None

    def _validate_instruments(
        self,
        component: DatasetComponent,
        path: Path,
        snapshot: DatasetSnapshot,
        issues: builtins.list[SnapshotValidationIssue],
    ) -> None:
        try:
            instruments = self._read_instruments(path)
        except SnapshotValidationError:
            issues.append(
                self._component_issue(
                    component,
                    SnapshotValidationIssueType.SCHEMA_MISMATCH,
                    "Frozen Instrument document is invalid.",
                )
            )
            return
        if len(instruments) != component.record_count:
            issues.append(
                self._component_issue(
                    component,
                    SnapshotValidationIssueType.RECORD_COUNT_MISMATCH,
                    "Frozen Instrument count does not match.",
                )
            )
        fingerprint = compute_instrument_fingerprint(instruments)
        if (
            fingerprint != snapshot.instrument_fingerprint.fingerprint
            or len(instruments) != snapshot.instrument_fingerprint.record_count
        ):
            issues.append(
                self._component_issue(
                    component,
                    SnapshotValidationIssueType.INSTRUMENT_FINGERPRINT_MISMATCH,
                    "Frozen Instrument fingerprint does not match.",
                )
            )

    @staticmethod
    def _validate_parquet(
        component: DatasetComponent,
        path: Path,
        issues: builtins.list[SnapshotValidationIssue],
    ) -> None:
        try:
            parquet = pq.ParquetFile(path)
            metadata = parquet.schema_arrow.metadata or {}
            schema = metadata.get(b"quantos_schema", b"").decode()
            version = metadata.get(b"schema_version", b"").decode()
            rows = parquet.metadata.num_rows
        except (OSError, ValueError, pa.ArrowException):
            issues.append(
                DatasetSnapshotStore._component_issue(
                    component,
                    SnapshotValidationIssueType.SCHEMA_MISMATCH,
                    "Pinned Parquet schema cannot be read.",
                )
            )
            return
        if schema != component.schema_name or version != str(component.schema_version):
            issues.append(
                DatasetSnapshotStore._component_issue(
                    component,
                    SnapshotValidationIssueType.SCHEMA_MISMATCH,
                    "Pinned Parquet schema metadata does not match.",
                )
            )
        if rows != component.record_count:
            issues.append(
                DatasetSnapshotStore._component_issue(
                    component,
                    SnapshotValidationIssueType.RECORD_COUNT_MISMATCH,
                    "Pinned Parquet record count does not match.",
                )
            )

    @staticmethod
    def _validate_scope_components(
        snapshot: DatasetSnapshot,
        issues: builtins.list[SnapshotValidationIssue],
    ) -> None:
        exchanges = {key.exchange for key in snapshot.scope.instruments}
        for component in snapshot.components:
            if component.exchange is not None and component.exchange not in exchanges:
                issues.append(
                    DatasetSnapshotStore._component_issue(
                        component,
                        SnapshotValidationIssueType.SCOPE_MISMATCH,
                        "Component exchange is outside snapshot scope.",
                    )
                )
            if (
                component.component_type is DatasetComponentType.BAR_FILE
                and component.timeframe is not snapshot.scope.timeframe
            ):
                issues.append(
                    DatasetSnapshotStore._component_issue(
                        component,
                        SnapshotValidationIssueType.SCOPE_MISMATCH,
                        "Bar timeframe is outside snapshot scope.",
                    )
                )
            if (
                component.component_type is DatasetComponentType.ADJUSTMENT_FACTOR_FILE
                and component.adjustment_type is not snapshot.scope.adjustment
            ):
                issues.append(
                    DatasetSnapshotStore._component_issue(
                        component,
                        SnapshotValidationIssueType.SCOPE_MISMATCH,
                        "Factor direction is outside snapshot scope.",
                    )
                )
        required = {
            DatasetComponentType.BAR_FILE,
            DatasetComponentType.TRADING_CALENDAR_FILE,
            DatasetComponentType.INSTRUMENT_MASTER,
        }
        present = {item.component_type for item in snapshot.components}
        if not required.issubset(present):
            issues.append(
                DatasetSnapshotStore._issue(
                    SnapshotValidationIssueType.SCOPE_MISMATCH,
                    "Snapshot is missing a required component type.",
                )
            )
        if (
            snapshot.scope.adjustment.value != "none"
            and DatasetComponentType.ADJUSTMENT_FACTOR_FILE not in present
        ):
            issues.append(
                DatasetSnapshotStore._issue(
                    SnapshotValidationIssueType.SCOPE_MISMATCH,
                    "Adjusted snapshot is missing Factor data.",
                )
            )

    @staticmethod
    def _read_instruments(path: Path) -> tuple[Instrument, ...]:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            if (
                not isinstance(document, dict)
                or document.get("schema") != _INSTRUMENT_SCHEMA
                or document.get("schema_version") != 1
                or not isinstance(document.get("instruments"), list)
            ):
                raise ValueError("invalid instrument document")
            return tuple(
                Instrument.model_validate(item) for item in document["instruments"]
            )
        except (OSError, ValueError, ValidationError, json.JSONDecodeError) as error:
            raise SnapshotValidationError(
                "Frozen Instrument document is invalid."
            ) from error

    def _snapshot_path(self, snapshot_id: UUID) -> Path:
        self._ensure_snapshot_root_safe()
        candidate = self._snapshots_root / str(snapshot_id)
        if candidate.parent.resolve() != self._snapshots_root.resolve():
            raise SnapshotValidationError("Dataset Snapshot path is unsafe.")
        return candidate

    def _safe_datahub_path(self, relative_path: str) -> Path:
        candidate = self._root / relative_path
        resolved = candidate.resolve()
        if not resolved.is_relative_to(self._root):
            raise SnapshotValidationError("Component path escapes the DataHub root.")
        return candidate

    def _ensure_snapshot_root_safe(self) -> None:
        if self._snapshots_root.is_symlink():
            raise SnapshotValidationError("Snapshots root must not be a symbolic link.")

    @staticmethod
    def _snapshot_document(snapshot: DatasetSnapshot) -> dict[str, object]:
        return {
            "schema": _SNAPSHOT_SCHEMA,
            **snapshot.model_dump(mode="json", by_alias=True),
        }

    @staticmethod
    def _write_bytes_atomic(path: Path, payload: bytes) -> None:
        temporary: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=path.parent, prefix=f".{path.name}-", delete=False
            ) as stream:
                temporary = Path(stream.name)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()

    @staticmethod
    def _fsync_directory(path: Path) -> None:
        descriptor = os.open(path, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

    def _cleanup_staging(self, staging: Path) -> None:
        parent = self._snapshots_root / ".staging"
        if staging.parent != parent or staging.is_symlink():
            return
        if staging.exists():
            shutil.rmtree(staging)
        try:
            parent.rmdir()
        except OSError:
            pass

    @staticmethod
    def _issue(
        issue_type: SnapshotValidationIssueType, message: str
    ) -> SnapshotValidationIssue:
        return SnapshotValidationIssue(issue_type=issue_type, message=message)

    @staticmethod
    def _component_issue(
        component: DatasetComponent,
        issue_type: SnapshotValidationIssueType,
        message: str,
    ) -> SnapshotValidationIssue:
        return SnapshotValidationIssue(
            issue_type=issue_type,
            component_type=component.component_type,
            relative_path=component.relative_path,
            message=message,
        )
