"""Single-writer, append-only local Parquet store for standardized Bars."""

import asyncio
import hashlib
import os
import re
import shutil
import tempfile
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from pydantic import ValidationError

from quantos.core.enums import Timeframe
from quantos.core.models import Bar
from quantos.core.time import utc_now
from quantos.data.contracts import HistoricalBarsRequest
from quantos.data.exceptions import (
    CorruptDataFileError,
    DataConflictError,
    DataStorageError,
    DataValidationError,
    DuplicateIngestionError,
    StagingCommitError,
)
from quantos.data.quality import BarQualityValidator
from quantos.data.storage.duckdb_query import DuckDBBarQuery
from quantos.data.storage.models import (
    BarFileMetadata,
    BarWriteResult,
    DataLineage,
    IngestionReceipt,
    ManifestDocument,
    StoreValidationResult,
)
from quantos.data.storage.parquet import BAR_SCHEMA_VERSION, BarParquetCodec

BarIdentity = tuple[str, str, Timeframe, datetime]
_SAFE_PARTITION = re.compile(r"^[A-Z0-9._-]+$")


def compute_file_sha256(path: Path) -> str:
    """Hash actual file bytes in bounded chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class LocalBarStore:
    """Manage Parquet files and one atomic manifest under a private root."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()
        self._manifest_path = self._root / "manifest.json"
        self._codec = BarParquetCodec()
        self._query = DuckDBBarQuery()
        self._quality = BarQualityValidator()

    @property
    def root(self) -> Path:
        return self._root

    async def write_bars(
        self,
        bars: Sequence[Bar],
        *,
        source: str = "local",
        ingestion_id: UUID | None = None,
    ) -> BarWriteResult:
        return await asyncio.to_thread(
            self._write_bars, tuple(bars), source, ingestion_id
        )

    async def read_bars(self, request: HistoricalBarsRequest) -> tuple[Bar, ...]:
        return await asyncio.to_thread(self._read_bars, request)

    async def list_files(self) -> tuple[BarFileMetadata, ...]:
        return await asyncio.to_thread(lambda: self._load_manifest().files)

    async def validate_store(self) -> StoreValidationResult:
        return await asyncio.to_thread(self._validate_store)

    async def has_ingestion(self, ingestion_id: UUID) -> bool:
        return await asyncio.to_thread(self._has_ingestion, ingestion_id)

    async def complete_empty_ingestion(
        self, ingestion_id: UUID, *, source: str
    ) -> None:
        await asyncio.to_thread(self._complete_empty_ingestion, ingestion_id, source)

    async def cleanup_stale_staging(self, *, older_than: datetime) -> tuple[UUID, ...]:
        return await asyncio.to_thread(self._cleanup_stale_staging, older_than)

    def _write_bars(
        self,
        bars: tuple[Bar, ...],
        source: str,
        requested_ingestion_id: UUID | None,
    ) -> BarWriteResult:
        if not bars:
            raise DataValidationError("At least one Bar is required for writing.")
        source = source.strip()
        if not source:
            raise DataValidationError("Data source must not be empty.")
        manifest = self._load_manifest()
        ingestion_id = requested_ingestion_id or uuid4()
        self._ensure_ingestion_available(manifest, ingestion_id)

        exchanges = {bar.exchange for bar in bars}
        timeframes = {bar.timeframe for bar in bars}
        if len(exchanges) != 1 or len(timeframes) != 1:
            raise DataValidationError(
                "One write operation must use one exchange and one timeframe."
            )
        exchange = next(iter(exchanges))
        timeframe = next(iter(timeframes))
        if _SAFE_PARTITION.fullmatch(exchange) is None:
            raise DataValidationError("Exchange is unsafe for a partition path.")

        quality_report = self._quality.validate_bars(bars)
        if not quality_report.is_valid:
            raise DataValidationError("Bar quality validation failed before writing.")
        ordered = tuple(
            sorted(bars, key=lambda bar: (bar.symbol, bar.timestamp, bar.exchange))
        )

        target_partitions = {
            (bar.timestamp.year, bar.timestamp.month) for bar in ordered
        }
        existing_entries = tuple(
            entry
            for entry in manifest.files
            if entry.exchange == exchange
            and entry.timeframe is timeframe
            and (entry.partition_year, entry.partition_month) in target_partitions
        )
        existing_by_key = self._existing_by_identity(existing_entries)
        new_bars: list[Bar] = []
        skipped = 0
        for bar in ordered:
            existing = existing_by_key.get(self._identity(bar))
            if existing is None:
                new_bars.append(bar)
            elif existing == bar:
                skipped += 1
            else:
                raise DataConflictError(
                    "A stored Bar has the same identity but different OHLCV values."
                )

        created_at = utc_now()
        lineage = DataLineage(
            source=source,
            ingestion_id=ingestion_id,
            created_at=created_at,
            schema_version=BAR_SCHEMA_VERSION,
        )
        receipt = IngestionReceipt(
            ingestion_id=ingestion_id,
            source=source,
            completed_at=created_at,
            records_written=len(new_bars),
            records_skipped=skipped,
        )
        if not new_bars:
            self._write_manifest_atomic(
                ManifestDocument(
                    files=manifest.files,
                    completed_ingestions=manifest.completed_ingestions + (receipt,),
                )
            )
            return BarWriteResult(
                files_written=0,
                records_written=0,
                records_skipped=skipped,
                quality_report=quality_report,
                lineage=lineage,
            )

        staging_root = self._staging_path(ingestion_id)
        added: list[BarFileMetadata] = []
        try:
            staging_root.mkdir(parents=True, exist_ok=False)
            grouped: dict[tuple[int, int], list[Bar]] = defaultdict(list)
            for bar in new_bars:
                grouped[(bar.timestamp.year, bar.timestamp.month)].append(bar)

            for part_index, ((year, month), group) in enumerate(
                sorted(grouped.items()), start=1
            ):
                added.append(
                    self._write_partition(
                        group=group,
                        exchange=exchange,
                        timeframe=timeframe,
                        year=year,
                        month=month,
                        part_index=part_index,
                        source=source,
                        lineage=lineage,
                        output_root=staging_root,
                    )
                )
            self._validate_staged_files(tuple(added), staging_root)
            self._commit_staged(manifest, tuple(added), receipt, staging_root)
        except StagingCommitError:
            raise
        except (DataStorageError, OSError, pa.ArrowException) as error:
            raise StagingCommitError(
                "Staged ingestion could not be committed."
            ) from error
        finally:
            self._cleanup_staging_path(staging_root)
        return BarWriteResult(
            files_written=len(added),
            records_written=len(new_bars),
            records_skipped=skipped,
            quality_report=quality_report,
            lineage=lineage,
            file_metadata=tuple(added),
        )

    def _write_partition(
        self,
        *,
        group: list[Bar],
        exchange: str,
        timeframe: Timeframe,
        year: int,
        month: int,
        part_index: int,
        source: str,
        lineage: DataLineage,
        output_root: Path,
    ) -> BarFileMetadata:
        file_id = uuid4()
        relative_path = Path(
            "bars",
            f"exchange={exchange}",
            f"timeframe={timeframe.value}",
            f"year={year:04d}",
            f"month={month:02d}",
            f"ingest-{lineage.ingestion_id}-part-{part_index:03d}-{file_id}.parquet",
        )
        target = self._safe_path_under(output_root, relative_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        table = self._codec.bars_to_table(group)
        metadata = dict(table.schema.metadata or {})
        metadata.update(
            {
                b"file_id": str(file_id).encode(),
                b"ingestion_id": str(lineage.ingestion_id).encode(),
                b"lineage_id": str(lineage.lineage_id).encode(),
                b"source": source.encode(),
                b"exchange": exchange.encode(),
                b"timeframe": timeframe.value.encode(),
                b"partition_year": str(year).encode(),
                b"partition_month": str(month).encode(),
            }
        )
        self._write_parquet_atomic(table.replace_schema_metadata(metadata), target)
        return BarFileMetadata(
            file_id=file_id,
            relative_path=relative_path.as_posix(),
            schema_version=BAR_SCHEMA_VERSION,
            exchange=exchange,
            timeframe=timeframe,
            partition_year=year,
            partition_month=month,
            start_timestamp=min(bar.timestamp for bar in group),
            end_timestamp=max(bar.timestamp for bar in group),
            record_count=len(group),
            created_at=lineage.created_at,
            content_hash=compute_file_sha256(target),
            source=source,
            lineage_id=lineage.lineage_id,
            ingestion_id=lineage.ingestion_id,
        )

    def _staging_path(self, ingestion_id: UUID) -> Path:
        staging_container = self._root / ".staging"
        if staging_container.is_symlink():
            raise StagingCommitError("Staging root must not be a symbolic link.")
        staging_base = staging_container.resolve()
        if staging_base.parent != self._root:
            raise StagingCommitError("Staging root escapes the DataHub root.")
        candidate = (staging_base / str(ingestion_id)).resolve()
        if candidate.parent != staging_base:
            raise StagingCommitError("Invalid ingestion staging path.")
        return candidate

    @staticmethod
    def _safe_path_under(root: Path, relative_path: Path) -> Path:
        if relative_path.is_absolute():
            raise StagingCommitError("Staging paths must be relative.")
        resolved_root = root.resolve()
        candidate = (resolved_root / relative_path).resolve()
        if not candidate.is_relative_to(resolved_root):
            raise StagingCommitError("Staging path escapes its root.")
        return candidate

    def _validate_staged_files(
        self, entries: tuple[BarFileMetadata, ...], staging_root: Path
    ) -> None:
        all_bars: list[Bar] = []
        for entry in entries:
            path = self._safe_path_under(staging_root, Path(entry.relative_path))
            if compute_file_sha256(path) != entry.content_hash:
                raise StagingCommitError(
                    f"Staged content hash mismatch: {entry.relative_path}."
                )
            table = pq.ParquetFile(path).read()
            self._validate_file_metadata(entry, table.schema.metadata or {})
            bars = self._codec.table_to_bars(table)
            if len(bars) != entry.record_count:
                raise StagingCommitError(
                    f"Staged record count mismatch: {entry.relative_path}."
                )
            self._validate_partition(entry, bars)
            all_bars.extend(bars)
        ordered = sorted(
            all_bars,
            key=lambda bar: (bar.symbol, bar.timestamp, bar.exchange),
        )
        if not self._quality.validate_bars(ordered).is_valid:
            raise StagingCommitError("Staged Bar quality validation failed.")

    def _commit_staged(
        self,
        manifest: ManifestDocument,
        entries: tuple[BarFileMetadata, ...],
        receipt: IngestionReceipt,
        staging_root: Path,
    ) -> None:
        moved: list[tuple[Path, Path]] = []
        try:
            for entry in entries:
                staged = self._safe_path_under(staging_root, Path(entry.relative_path))
                target = self._safe_absolute_path(Path(entry.relative_path))
                if target.exists():
                    raise StagingCommitError("Staged target already exists.")
                target.parent.mkdir(parents=True, exist_ok=True)
                os.replace(staged, target)
                moved.append((target, staged))
            updated = ManifestDocument(
                files=manifest.files + entries,
                completed_ingestions=manifest.completed_ingestions + (receipt,),
            )
            self._write_manifest_atomic(updated)
        except Exception as error:
            rollback_error = self._rollback_moved_files(moved)
            if rollback_error is not None:
                raise StagingCommitError(
                    "Staged commit failed and rollback was incomplete."
                ) from rollback_error
            if isinstance(error, StagingCommitError):
                raise
            raise StagingCommitError("Staged commit failed safely.") from error

    @staticmethod
    def _rollback_moved_files(
        moved: list[tuple[Path, Path]],
    ) -> OSError | None:
        for target, staged in reversed(moved):
            try:
                if target.exists():
                    staged.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(target, staged)
            except OSError as error:
                return error
        return None

    def _has_ingestion(self, ingestion_id: UUID) -> bool:
        return any(
            receipt.ingestion_id == ingestion_id
            for receipt in self._load_manifest().completed_ingestions
        )

    @staticmethod
    def _ensure_ingestion_available(
        manifest: ManifestDocument, ingestion_id: UUID
    ) -> None:
        if any(
            receipt.ingestion_id == ingestion_id
            for receipt in manifest.completed_ingestions
        ):
            raise DuplicateIngestionError(
                "The ingestion ID has already completed successfully."
            )

    def _complete_empty_ingestion(self, ingestion_id: UUID, source: str) -> None:
        normalized_source = source.strip()
        if not normalized_source:
            raise DataValidationError("Data source must not be empty.")
        manifest = self._load_manifest()
        self._ensure_ingestion_available(manifest, ingestion_id)
        receipt = IngestionReceipt(
            ingestion_id=ingestion_id,
            source=normalized_source,
            records_written=0,
            records_skipped=0,
        )
        self._write_manifest_atomic(
            ManifestDocument(
                files=manifest.files,
                completed_ingestions=manifest.completed_ingestions + (receipt,),
            )
        )

    def _cleanup_staging_path(self, path: Path) -> None:
        staging_container = self._root / ".staging"
        if staging_container.is_symlink():
            return
        staging_base = staging_container.resolve()
        candidate = path
        try:
            UUID(candidate.name)
        except ValueError:
            return
        if candidate.parent.resolve() != staging_base or candidate.is_symlink():
            return
        try:
            if candidate.is_dir():
                shutil.rmtree(candidate)
            staging_base.rmdir()
        except OSError:
            # Cleanup is best-effort and never weakens commit correctness.
            return

    def _cleanup_stale_staging(self, older_than: datetime) -> tuple[UUID, ...]:
        if older_than.tzinfo is None or older_than.utcoffset() is None:
            raise DataValidationError("Staging cleanup cutoff must be timezone-aware.")
        cutoff = older_than.astimezone(timezone.utc)
        staging_container = self._root / ".staging"
        if staging_container.is_symlink():
            return ()
        staging_base = staging_container.resolve()
        if not staging_base.is_dir():
            return ()

        removed: list[UUID] = []
        for candidate in staging_base.iterdir():
            if not candidate.is_dir() or candidate.is_symlink():
                continue
            try:
                ingestion_id = UUID(candidate.name)
            except ValueError:
                continue
            modified_at = datetime.fromtimestamp(
                candidate.stat().st_mtime, tz=timezone.utc
            )
            if modified_at >= cutoff:
                continue
            self._cleanup_staging_path(candidate)
            if not candidate.exists():
                removed.append(ingestion_id)
        return tuple(removed)

    def _read_bars(self, request: HistoricalBarsRequest) -> tuple[Bar, ...]:
        entries = tuple(
            entry
            for entry in self._load_manifest().files
            if entry.timeframe is request.timeframe
            and (request.exchange is None or entry.exchange == request.exchange)
            and entry.end_timestamp >= request.start
            and entry.start_timestamp < request.end
        )
        paths = tuple(self._verified_path(entry, check_hash=True) for entry in entries)
        bars = self._query.query(
            paths,
            symbols=request.symbols,
            exchange=request.exchange,
            timeframe=request.timeframe,
            start=request.start,
            end=request.end,
            limit=request.limit,
        )
        if not self._quality.validate_bars(bars).is_valid:
            raise DataValidationError(
                "Stored Bars failed read-time quality validation."
            )
        return bars

    def _validate_store(self) -> StoreValidationResult:
        if not self._manifest_path.is_file():
            return StoreValidationResult(
                is_valid=False,
                files_checked=0,
                records_checked=0,
                issues=("manifest is missing",),
            )
        try:
            manifest = self._load_manifest(require_exists=True)
        except DataStorageError as error:
            return StoreValidationResult(
                is_valid=False,
                files_checked=0,
                records_checked=0,
                issues=(str(error),),
            )
        issues: list[str] = []
        records_checked = 0
        all_bars: list[Bar] = []
        for entry in manifest.files:
            try:
                path = self._verified_path(entry, check_hash=True)
                table = pq.ParquetFile(path).read()
                self._validate_file_metadata(entry, table.schema.metadata or {})
                bars = self._codec.table_to_bars(table)
                if len(bars) != entry.record_count:
                    raise CorruptDataFileError(
                        f"Record count mismatch: {entry.relative_path}."
                    )
                self._validate_partition(entry, bars)
                records_checked += len(bars)
                all_bars.extend(bars)
            except (DataStorageError, OSError, pa.ArrowException) as error:
                issues.append(str(error))
        if not issues:
            ordered = sorted(
                all_bars,
                key=lambda bar: (bar.symbol, bar.timestamp, bar.exchange),
            )
            if not self._quality.validate_bars(ordered).is_valid:
                issues.append("Store contains duplicate or invalid Bar data.")
        return StoreValidationResult(
            is_valid=not issues,
            files_checked=len(manifest.files),
            records_checked=records_checked,
            issues=tuple(issues),
        )

    def _existing_by_identity(
        self, entries: Sequence[BarFileMetadata]
    ) -> dict[BarIdentity, Bar]:
        existing: dict[BarIdentity, Bar] = {}
        for entry in entries:
            path = self._verified_path(entry, check_hash=True)
            bars = self._codec.table_to_bars(pq.ParquetFile(path).read())
            for bar in bars:
                key = self._identity(bar)
                if key in existing:
                    raise CorruptDataFileError("Stored Bar identities are duplicated.")
                existing[key] = bar
        return existing

    @staticmethod
    def _identity(bar: Bar) -> BarIdentity:
        return (bar.symbol, bar.exchange, bar.timeframe, bar.timestamp)

    def _verified_path(
        self, entry: BarFileMetadata, *, check_hash: bool = False
    ) -> Path:
        if entry.schema_version != BAR_SCHEMA_VERSION:
            from quantos.data.exceptions import UnsupportedSchemaVersionError

            raise UnsupportedSchemaVersionError(
                f"Unsupported Bar schema version: {entry.schema_version}."
            )
        path = self._safe_absolute_path(Path(entry.relative_path))
        if not path.is_file():
            raise CorruptDataFileError(
                f"Manifest file is missing: {entry.relative_path}."
            )
        if check_hash and compute_file_sha256(path) != entry.content_hash:
            raise CorruptDataFileError(f"Content hash mismatch: {entry.relative_path}.")
        try:
            self._codec.validate_schema(pq.ParquetFile(path).schema_arrow)
        except (OSError, ValueError, pa.ArrowException) as error:
            raise CorruptDataFileError(
                "Stored Parquet file cannot be opened."
            ) from error
        return path

    @staticmethod
    def _validate_file_metadata(
        entry: BarFileMetadata, metadata: dict[bytes, bytes]
    ) -> None:
        expected = {
            b"quantos_schema": b"bars",
            b"schema_version": str(entry.schema_version).encode(),
            b"file_id": str(entry.file_id).encode(),
            b"ingestion_id": str(entry.ingestion_id).encode(),
            b"lineage_id": str(entry.lineage_id).encode(),
            b"source": entry.source.encode(),
            b"exchange": entry.exchange.encode(),
            b"timeframe": entry.timeframe.value.encode(),
            b"partition_year": str(entry.partition_year).encode(),
            b"partition_month": str(entry.partition_month).encode(),
        }
        if any(metadata.get(key) != value for key, value in expected.items()):
            raise CorruptDataFileError(
                f"Parquet file metadata mismatch: {entry.relative_path}."
            )

    @staticmethod
    def _validate_partition(entry: BarFileMetadata, bars: Sequence[Bar]) -> None:
        parts = Path(entry.relative_path).parts
        expected_prefix = (
            "bars",
            f"exchange={entry.exchange}",
            f"timeframe={entry.timeframe.value}",
            f"year={entry.partition_year:04d}",
            f"month={entry.partition_month:02d}",
        )
        path_mismatch = (
            parts[:5] != expected_prefix
            or len(parts) != 6
            or Path(parts[-1]).suffix != ".parquet"
        )
        content_mismatch = any(
            bar.exchange != entry.exchange
            or bar.timeframe is not entry.timeframe
            or bar.timestamp.year != entry.partition_year
            or bar.timestamp.month != entry.partition_month
            for bar in bars
        )
        if path_mismatch or content_mismatch:
            raise CorruptDataFileError(
                f"Partition content mismatch: {entry.relative_path}."
            )

    def _load_manifest(self, *, require_exists: bool = False) -> ManifestDocument:
        if not self._manifest_path.exists():
            if require_exists:
                raise CorruptDataFileError("Manifest is missing.")
            return ManifestDocument()
        try:
            return ManifestDocument.model_validate_json(
                self._manifest_path.read_text(encoding="utf-8")
            )
        except (OSError, ValidationError, ValueError) as error:
            raise CorruptDataFileError("Manifest JSON is invalid.") from error

    def _write_manifest_atomic(self, manifest: ManifestDocument) -> None:
        self._root.mkdir(parents=True, exist_ok=True)
        payload = manifest.model_dump_json(indent=2).encode()
        temporary: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=self._root, prefix=".manifest-", delete=False
            ) as stream:
                temporary = Path(stream.name)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self._manifest_path)
        except OSError as error:
            raise DataStorageError(
                "Manifest could not be written atomically."
            ) from error
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()

    @staticmethod
    def _write_parquet_atomic(table: pa.Table, target: Path) -> None:
        temporary = target.with_name(f".{target.name}.{uuid4()}.tmp")
        try:
            pq.write_table(table, temporary)
            with temporary.open("rb") as stream:
                os.fsync(stream.fileno())
            os.replace(temporary, target)
        except (OSError, ValueError, pa.ArrowException) as error:
            raise DataStorageError("Parquet file could not be written.") from error
        finally:
            if temporary.exists():
                temporary.unlink()

    def _safe_absolute_path(self, relative_path: Path) -> Path:
        if relative_path.is_absolute():
            raise CorruptDataFileError("Manifest paths must be relative.")
        candidate = (self._root / relative_path).resolve()
        if not candidate.is_relative_to(self._root):
            raise CorruptDataFileError("Manifest path escapes the DataHub root.")
        return candidate
