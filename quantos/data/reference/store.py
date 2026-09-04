"""Strict local Parquet store for explicit Trading Calendar reference facts."""

import asyncio
import os
import re
import shutil
import tempfile
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from pydantic import ValidationError

from quantos.core.time import is_timezone_aware, utc_now
from quantos.data.calendar import TradingSession
from quantos.data.contracts import normalize_exchange
from quantos.data.exceptions import (
    DataStorageError,
    DataValidationError,
    DuplicateIngestionError,
    UnsupportedSchemaVersionError,
)
from quantos.data.reference.codec import (
    TRADING_SESSION_SCHEMA_VERSION,
    TradingSessionParquetCodec,
)
from quantos.data.reference.exceptions import (
    ReferenceDataConflictError,
    ReferenceDataCorruptionError,
    ReferenceDataRecoveryRequiredError,
    ReferenceDataStorageError,
)
from quantos.data.reference.models import (
    REFERENCE_MANIFEST_SCHEMA_VERSION,
    CalendarWriteResult,
    ReferenceFileMetadata,
    ReferenceManifest,
    ReferenceSchema,
)
from quantos.data.reference.quality import TradingCalendarQualityValidator
from quantos.data.storage.models import (
    DataLineage,
    IngestionReceipt,
    StoreValidationResult,
)
from quantos.data.storage.store import compute_file_sha256

SessionNameIdentity = tuple[str, date, str]
SessionFacts = tuple[str, date, str, object, object]
Partition = tuple[str, int]
_SAFE_PARTITION = re.compile(r"^[A-Z0-9._-]+$")


class LocalTradingCalendarStore:
    """Own one independently versioned, single-writer Reference dataset."""

    def __init__(self, root: Path) -> None:
        self._datahub_root = root.resolve()
        self._root = self._datahub_root / "reference"
        self._manifest_path = self._root / "manifest.json"
        self._codec = TradingSessionParquetCodec()
        self._quality = TradingCalendarQualityValidator()

    @property
    def root(self) -> Path:
        return self._root

    async def write_sessions(
        self,
        sessions: Sequence[TradingSession],
        *,
        source: str = "local",
        ingestion_id: UUID | None = None,
    ) -> CalendarWriteResult:
        return await asyncio.to_thread(
            self._write_sessions, tuple(sessions), source, ingestion_id
        )

    async def get_sessions(
        self, exchange: str, trading_date: date
    ) -> tuple[TradingSession, ...]:
        return await self.get_calendar(exchange, trading_date, trading_date)

    async def get_calendar(
        self, exchange: str, start: date, end: date
    ) -> tuple[TradingSession, ...]:
        return await asyncio.to_thread(self._get_calendar, exchange, start, end)

    async def find_sessions_containing(
        self, exchange: str, timestamp: datetime
    ) -> tuple[TradingSession, ...]:
        """Return explicit sessions whose left-closed interval contains timestamp."""
        return await asyncio.to_thread(
            self._find_sessions_containing, exchange, timestamp
        )

    async def is_trading_day(self, exchange: str, trading_date: date) -> bool:
        return bool(await self.get_sessions(exchange, trading_date))

    async def next_trading_day(self, exchange: str, trading_date: date) -> date | None:
        return await asyncio.to_thread(
            self._adjacent_trading_day, exchange, trading_date, True
        )

    async def previous_trading_day(
        self, exchange: str, trading_date: date
    ) -> date | None:
        return await asyncio.to_thread(
            self._adjacent_trading_day, exchange, trading_date, False
        )

    async def list_files(self) -> tuple[ReferenceFileMetadata, ...]:
        return await asyncio.to_thread(
            lambda: tuple(
                item
                for item in self._load_manifest().files
                if item.schema_name is ReferenceSchema.TRADING_SESSIONS
            )
        )

    async def validate_store(self) -> StoreValidationResult:
        return await asyncio.to_thread(self._validate_store)

    def _write_sessions(
        self,
        sessions: tuple[TradingSession, ...],
        source: str,
        requested_ingestion_id: UUID | None,
    ) -> CalendarWriteResult:
        if not sessions:
            raise DataValidationError("At least one Trading Session is required.")
        normalized_source = source.strip()
        if not normalized_source:
            raise DataValidationError("Reference data source must not be empty.")
        exchanges = {session.exchange for session in sessions}
        if len(exchanges) != 1:
            raise DataValidationError(
                "One calendar write operation must use exactly one exchange."
            )
        exchange = next(iter(exchanges))
        if _SAFE_PARTITION.fullmatch(exchange) is None:
            raise DataValidationError("Exchange is unsafe for a partition path.")

        quality_report = self._quality.validate_sessions(
            sessions, expected_exchange=exchange
        )
        if not quality_report.is_valid:
            raise DataValidationError(
                "Trading Calendar quality validation failed before writing."
            )
        ordered = self._ordered(sessions)
        manifest = self._load_manifest()
        ingestion_id = requested_ingestion_id or uuid4()
        self._ensure_ingestion_available(manifest, ingestion_id)
        target_partitions = {(exchange, item.trading_date.year) for item in ordered}
        self._ensure_unique_partitions(manifest.files)

        existing_by_partition: dict[Partition, tuple[TradingSession, ...]] = {}
        for partition in sorted(target_partitions):
            entry = self._entry_for_partition(manifest.files, partition)
            existing_by_partition[partition] = (
                () if entry is None else self._read_entry(entry, check_hash=True)
            )

        new_by_partition: dict[Partition, list[TradingSession]] = defaultdict(list)
        skipped = 0
        for session in ordered:
            partition = (session.exchange, session.trading_date.year)
            existing = existing_by_partition[partition]
            if self._is_stored_identically(session, existing):
                skipped += 1
                continue
            self._raise_on_conflict(session, existing)
            new_by_partition[partition].append(session)

        created_at = utc_now()
        lineage = DataLineage(
            source=normalized_source,
            ingestion_id=ingestion_id,
            created_at=created_at,
            schema_version=TRADING_SESSION_SCHEMA_VERSION,
        )
        records_written = sum(len(group) for group in new_by_partition.values())
        receipt = IngestionReceipt(
            ingestion_id=ingestion_id,
            source=normalized_source,
            completed_at=created_at,
            records_written=records_written,
            records_skipped=skipped,
        )
        if records_written == 0:
            self._write_manifest_atomic(
                ReferenceManifest(
                    files=manifest.files,
                    completed_ingestions=manifest.completed_ingestions + (receipt,),
                )
            )
            return CalendarWriteResult(
                files_written=0,
                records_written=0,
                records_skipped=skipped,
                quality_report=quality_report,
                lineage=lineage,
            )

        staging_root = self._staging_path(ingestion_id)
        added: list[ReferenceFileMetadata] = []
        preserve_staging = False
        try:
            staging_root.mkdir(parents=True, exist_ok=False)
            for partition in sorted(new_by_partition):
                existing = existing_by_partition[partition]
                merged = self._ordered((*existing, *new_by_partition[partition]))
                merged_report = self._quality.validate_sessions(
                    merged, expected_exchange=partition[0]
                )
                if not merged_report.is_valid:
                    raise DataValidationError(
                        "Trading Calendar conflicts with stored session facts."
                    )
                added.append(
                    self._write_partition(
                        sessions=merged,
                        exchange=partition[0],
                        year=partition[1],
                        source=normalized_source,
                        lineage=lineage,
                        output_root=staging_root,
                    )
                )
            self._validate_staged_files(tuple(added), staging_root)
            self._commit_staged(
                manifest,
                tuple(added),
                target_partitions=set(new_by_partition),
                receipt=receipt,
                staging_root=staging_root,
            )
        except ReferenceDataRecoveryRequiredError:
            preserve_staging = True
            raise
        except (DataStorageError, DataValidationError):
            raise
        except (OSError, pa.ArrowException) as error:
            raise ReferenceDataStorageError(
                "Trading Calendar write failed safely before commit."
            ) from error
        finally:
            if not preserve_staging:
                self._cleanup_staging_path(staging_root)

        return CalendarWriteResult(
            files_written=len(added),
            records_written=records_written,
            records_skipped=skipped,
            quality_report=quality_report,
            lineage=lineage,
            file_metadata=tuple(added),
        )

    @staticmethod
    def _is_stored_identically(
        session: TradingSession, existing: Sequence[TradingSession]
    ) -> bool:
        return session in existing

    @staticmethod
    def _raise_on_conflict(
        session: TradingSession, existing: Sequence[TradingSession]
    ) -> None:
        name_identity = (
            session.exchange,
            session.trading_date,
            session.session_name,
        )
        facts = (
            session.exchange,
            session.trading_date,
            session.session_name,
            session.open_time,
            session.close_time,
        )
        for stored in existing:
            stored_name_identity = (
                stored.exchange,
                stored.trading_date,
                stored.session_name,
            )
            stored_facts = (
                stored.exchange,
                stored.trading_date,
                stored.session_name,
                stored.open_time,
                stored.close_time,
            )
            if stored.session_id == session.session_id and stored != session:
                raise ReferenceDataConflictError(
                    "A stored Trading Session ID has different facts."
                )
            if stored_name_identity == name_identity and stored != session:
                raise ReferenceDataConflictError(
                    "A stored named Trading Session has different facts."
                )
            if stored_facts == facts and stored.session_id != session.session_id:
                raise ReferenceDataConflictError(
                    "Stored Trading Session facts use a different session ID."
                )

    def _write_partition(
        self,
        *,
        sessions: tuple[TradingSession, ...],
        exchange: str,
        year: int,
        source: str,
        lineage: DataLineage,
        output_root: Path,
    ) -> ReferenceFileMetadata:
        file_id = uuid4()
        relative_path = self._partition_path(exchange, year).with_name(
            f"sessions-{file_id}.parquet"
        )
        target = self._safe_path_under(output_root, relative_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        table = self._codec.sessions_to_table(sessions)
        metadata = dict(table.schema.metadata or {})
        metadata.update(
            {
                b"file_id": str(file_id).encode(),
                b"ingestion_id": str(lineage.ingestion_id).encode(),
                b"lineage_id": str(lineage.lineage_id).encode(),
                b"source": source.encode(),
                b"exchange": exchange.encode(),
                b"partition_year": str(year).encode(),
            }
        )
        self._write_parquet_atomic(table.replace_schema_metadata(metadata), target)
        return ReferenceFileMetadata(
            file_id=file_id,
            relative_path=relative_path.as_posix(),
            schema_name=ReferenceSchema.TRADING_SESSIONS,
            schema_version=TRADING_SESSION_SCHEMA_VERSION,
            record_count=len(sessions),
            content_hash=compute_file_sha256(target),
            created_at=lineage.created_at,
            source=source,
            ingestion_id=lineage.ingestion_id,
            lineage_id=lineage.lineage_id,
            exchange=exchange,
            partition_year=year,
        )

    def _validate_staged_files(
        self,
        entries: tuple[ReferenceFileMetadata, ...],
        staging_root: Path,
    ) -> None:
        all_sessions: list[TradingSession] = []
        for entry in entries:
            path = self._safe_path_under(staging_root, Path(entry.relative_path))
            if compute_file_sha256(path) != entry.content_hash:
                raise ReferenceDataStorageError(
                    f"Staged content hash mismatch: {entry.relative_path}."
                )
            sessions = self._decode_and_validate_entry(entry, path)
            all_sessions.extend(sessions)
        if not self._quality.validate_sessions(self._ordered(all_sessions)).is_valid:
            raise ReferenceDataStorageError(
                "Staged Trading Calendar quality validation failed."
            )

    def _commit_staged(
        self,
        manifest: ReferenceManifest,
        entries: tuple[ReferenceFileMetadata, ...],
        *,
        target_partitions: set[Partition],
        receipt: IngestionReceipt,
        staging_root: Path,
    ) -> None:
        moved: list[tuple[Path, Path, Path | None]] = []
        try:
            for entry in entries:
                relative = Path(entry.relative_path)
                staged = self._safe_path_under(staging_root, relative)
                target = self._safe_absolute_path(relative)
                target.parent.mkdir(parents=True, exist_ok=True)
                backup: Path | None = None
                if target.exists():
                    backup = self._safe_path_under(
                        staging_root, Path(".backup") / relative
                    )
                    backup.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(target, backup)
                moved.append((target, staged, backup))
                os.replace(staged, target)

            retained = tuple(
                item
                for item in manifest.files
                if item.schema_name is not ReferenceSchema.TRADING_SESSIONS
                or (item.exchange, item.partition_year) not in target_partitions
            )
            updated_files = tuple(
                sorted(
                    (*retained, *entries),
                    key=lambda item: (item.exchange, item.partition_year),
                )
            )
            self._write_manifest_atomic(
                ReferenceManifest(
                    files=updated_files,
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

    def _get_calendar(
        self, exchange: str, start: date, end: date
    ) -> tuple[TradingSession, ...]:
        normalized_exchange = normalize_exchange(exchange)
        if start > end:
            raise DataValidationError(
                "Calendar start date must not be later than end date."
            )
        years = set(range(start.year, end.year + 1))
        entries = tuple(
            entry
            for entry in self._load_manifest().files
            if entry.schema_name is ReferenceSchema.TRADING_SESSIONS
            and entry.exchange == normalized_exchange
            and entry.partition_year in years
        )
        sessions = [
            session
            for entry in entries
            for session in self._read_entry(entry, check_hash=True)
            if start <= session.trading_date <= end
        ]
        report = self._quality.validate_sessions(
            self._ordered(sessions), expected_exchange=normalized_exchange
        )
        if not report.is_valid:
            raise ReferenceDataCorruptionError(
                "Stored Trading Calendar failed read-time quality validation."
            )
        return self._ordered(sessions)

    def _find_sessions_containing(
        self, exchange: str, timestamp: datetime
    ) -> tuple[TradingSession, ...]:
        if not is_timezone_aware(timestamp):
            raise DataValidationError(
                "Session lookup timestamp must be timezone-aware."
            )
        normalized_exchange = normalize_exchange(exchange)
        matches = tuple(
            session
            for entry in self._load_manifest().files
            if entry.schema_name is ReferenceSchema.TRADING_SESSIONS
            and entry.exchange == normalized_exchange
            for session in self._read_entry(entry, check_hash=True)
            if session.open_time <= timestamp < session.close_time
        )
        return self._ordered(matches)

    def _adjacent_trading_day(
        self, exchange: str, trading_date: date, forward: bool
    ) -> date | None:
        normalized_exchange = normalize_exchange(exchange)
        dates = sorted(
            {
                session.trading_date
                for entry in self._load_manifest().files
                if entry.schema_name is ReferenceSchema.TRADING_SESSIONS
                and entry.exchange == normalized_exchange
                for session in self._read_entry(entry, check_hash=True)
            }
        )
        candidates = (
            [item for item in dates if item > trading_date]
            if forward
            else [item for item in dates if item < trading_date]
        )
        if not candidates:
            return None
        return candidates[0] if forward else candidates[-1]

    def _validate_store(self) -> StoreValidationResult:
        if not self._manifest_path.is_file():
            return StoreValidationResult(
                is_valid=False,
                files_checked=0,
                records_checked=0,
                issues=("Reference manifest is missing.",),
            )
        try:
            manifest = self._load_manifest(require_exists=True)
            self._ensure_unique_partitions(manifest.files)
        except DataStorageError as error:
            return StoreValidationResult(
                is_valid=False,
                files_checked=0,
                records_checked=0,
                issues=(str(error),),
            )

        issues: list[str] = []
        records_checked = 0
        all_sessions: list[TradingSession] = []
        calendar_entries = tuple(
            entry
            for entry in manifest.files
            if entry.schema_name is ReferenceSchema.TRADING_SESSIONS
        )
        for entry in calendar_entries:
            try:
                sessions = self._read_entry(entry, check_hash=True)
                records_checked += len(sessions)
                all_sessions.extend(sessions)
            except (DataStorageError, OSError, pa.ArrowException) as error:
                issues.append(str(error))
        if (
            not issues
            and not self._quality.validate_sessions(
                self._ordered(all_sessions)
            ).is_valid
        ):
            issues.append(
                "Reference store contains duplicate, invalid, or overlapping sessions."
            )
        return StoreValidationResult(
            is_valid=not issues,
            files_checked=len(calendar_entries),
            records_checked=records_checked,
            issues=tuple(issues),
        )

    def _read_entry(
        self, entry: ReferenceFileMetadata, *, check_hash: bool
    ) -> tuple[TradingSession, ...]:
        path = self._verified_path(entry, check_hash=check_hash)
        return self._decode_and_validate_entry(entry, path)

    def _decode_and_validate_entry(
        self, entry: ReferenceFileMetadata, path: Path
    ) -> tuple[TradingSession, ...]:
        try:
            table = pq.ParquetFile(path).read()
            self._validate_file_metadata(entry, table.schema.metadata or {})
            sessions = self._codec.table_to_sessions(table)
        except UnsupportedSchemaVersionError:
            raise
        except ReferenceDataCorruptionError:
            raise
        except (OSError, ValueError, pa.ArrowException) as error:
            raise ReferenceDataCorruptionError(
                "Stored Trading Calendar Parquet cannot be decoded."
            ) from error
        if len(sessions) != entry.record_count:
            raise ReferenceDataCorruptionError(
                f"Reference record count mismatch: {entry.relative_path}."
            )
        self._validate_partition(entry, sessions)
        return sessions

    def _verified_path(self, entry: ReferenceFileMetadata, *, check_hash: bool) -> Path:
        if entry.schema_name is not ReferenceSchema.TRADING_SESSIONS:
            raise ReferenceDataCorruptionError("Unknown Reference dataset schema.")
        if entry.schema_version != TRADING_SESSION_SCHEMA_VERSION:
            raise UnsupportedSchemaVersionError(
                f"Unsupported Trading Calendar schema version: {entry.schema_version}."
            )
        path = self._safe_absolute_path(Path(entry.relative_path))
        if path.is_symlink() or not path.is_file():
            raise ReferenceDataCorruptionError(
                f"Reference manifest file is missing or unsafe: {entry.relative_path}."
            )
        if check_hash and compute_file_sha256(path) != entry.content_hash:
            raise ReferenceDataCorruptionError(
                f"Reference content hash mismatch: {entry.relative_path}."
            )
        return path

    @staticmethod
    def _validate_file_metadata(
        entry: ReferenceFileMetadata, metadata: dict[bytes, bytes]
    ) -> None:
        expected = {
            b"quantos_schema": entry.schema_name.value.encode(),
            b"schema_version": str(entry.schema_version).encode(),
            b"file_id": str(entry.file_id).encode(),
            b"ingestion_id": str(entry.ingestion_id).encode(),
            b"lineage_id": str(entry.lineage_id).encode(),
            b"source": entry.source.encode(),
            b"exchange": entry.exchange.encode(),
            b"partition_year": str(entry.partition_year).encode(),
        }
        if any(metadata.get(key) != value for key, value in expected.items()):
            raise ReferenceDataCorruptionError(
                f"Reference Parquet metadata mismatch: {entry.relative_path}."
            )

    @classmethod
    def _validate_partition(
        cls,
        entry: ReferenceFileMetadata,
        sessions: Sequence[TradingSession],
    ) -> None:
        path = Path(entry.relative_path)
        expected_parent = cls._partition_path(
            entry.exchange, entry.partition_year
        ).parent
        path_mismatch = (
            path.parent != expected_parent
            or re.fullmatch(r"sessions-[0-9a-f-]{36}\.parquet", path.name) is None
        )
        content_mismatch = any(
            session.exchange != entry.exchange
            or session.trading_date.year != entry.partition_year
            for session in sessions
        )
        if path_mismatch or content_mismatch:
            raise ReferenceDataCorruptionError(
                f"Reference partition mismatch: {entry.relative_path}."
            )

    @staticmethod
    def _partition_path(exchange: str, year: int) -> Path:
        return Path(
            "calendars",
            f"exchange={exchange}",
            f"year={year:04d}",
            "sessions.parquet",
        )

    @staticmethod
    def _entry_for_partition(
        entries: Sequence[ReferenceFileMetadata], partition: Partition
    ) -> ReferenceFileMetadata | None:
        return next(
            (
                entry
                for entry in entries
                if entry.schema_name is ReferenceSchema.TRADING_SESSIONS
                and (entry.exchange, entry.partition_year) == partition
            ),
            None,
        )

    @staticmethod
    def _ensure_unique_partitions(
        entries: Sequence[ReferenceFileMetadata],
    ) -> None:
        partitions: set[Partition] = set()
        file_ids: set[UUID] = set()
        paths: set[str] = set()
        for entry in entries:
            if entry.file_id in file_ids or entry.relative_path in paths:
                raise ReferenceDataCorruptionError(
                    "Reference manifest contains duplicate file identity."
                )
            file_ids.add(entry.file_id)
            paths.add(entry.relative_path)
            if entry.schema_name is not ReferenceSchema.TRADING_SESSIONS:
                continue
            partition = (entry.exchange, entry.partition_year)
            if partition in partitions:
                raise ReferenceDataCorruptionError(
                    "Reference manifest contains duplicate partitions or file identity."
                )
            partitions.add(partition)

    @staticmethod
    def _ensure_ingestion_available(
        manifest: ReferenceManifest, ingestion_id: UUID
    ) -> None:
        if any(
            receipt.ingestion_id == ingestion_id
            for receipt in manifest.completed_ingestions
        ):
            raise DuplicateIngestionError(
                "The Reference ingestion ID has already completed successfully."
            )

    def _load_manifest(self, *, require_exists: bool = False) -> ReferenceManifest:
        self._ensure_reference_root_safe()
        if not self._manifest_path.exists():
            if require_exists:
                raise ReferenceDataCorruptionError("Reference manifest is missing.")
            return ReferenceManifest()
        if self._manifest_path.is_symlink() or not self._manifest_path.is_file():
            raise ReferenceDataCorruptionError("Reference manifest path is unsafe.")
        try:
            manifest = ReferenceManifest.model_validate_json(
                self._manifest_path.read_text(encoding="utf-8")
            )
        except (OSError, ValidationError, ValueError) as error:
            raise ReferenceDataCorruptionError(
                "Reference manifest JSON is invalid."
            ) from error
        if manifest.manifest_version != REFERENCE_MANIFEST_SCHEMA_VERSION:
            raise UnsupportedSchemaVersionError(
                f"Unsupported Reference manifest version: {manifest.manifest_version}."
            )
        return manifest

    def _write_manifest_atomic(self, manifest: ReferenceManifest) -> None:
        self._ensure_reference_root_safe()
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
            raise ReferenceDataStorageError(
                "Reference manifest could not be written atomically."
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
            raise ReferenceDataStorageError(
                "Trading Calendar Parquet could not be written."
            ) from error
        finally:
            if temporary.exists():
                temporary.unlink()

    def _staging_path(self, ingestion_id: UUID) -> Path:
        self._ensure_reference_root_safe()
        container = self._root / ".staging"
        if container.is_symlink():
            raise ReferenceDataStorageError(
                "Reference staging root must not be a symbolic link."
            )
        base = container.resolve()
        if base.parent != self._root.resolve():
            raise ReferenceDataStorageError(
                "Reference staging root escapes the Reference root."
            )
        candidate = (base / str(ingestion_id)).resolve()
        if candidate.parent != base:
            raise ReferenceDataStorageError("Invalid Reference staging path.")
        return candidate

    @staticmethod
    def _safe_path_under(root: Path, relative_path: Path) -> Path:
        if relative_path.is_absolute():
            raise ReferenceDataStorageError("Reference paths must be relative.")
        resolved_root = root.resolve()
        candidate = (resolved_root / relative_path).resolve()
        if not candidate.is_relative_to(resolved_root):
            raise ReferenceDataStorageError("Reference path escapes its root.")
        return candidate

    def _safe_absolute_path(self, relative_path: Path) -> Path:
        if relative_path.is_absolute():
            raise ReferenceDataCorruptionError(
                "Reference manifest paths must be relative."
            )
        self._ensure_reference_root_safe()
        candidate = (self._root / relative_path).resolve()
        if not candidate.is_relative_to(self._root.resolve()):
            raise ReferenceDataCorruptionError(
                "Reference manifest path escapes the Reference root."
            )
        return candidate

    def _ensure_reference_root_safe(self) -> None:
        if self._root.is_symlink():
            raise ReferenceDataCorruptionError(
                "Reference root must not be a symbolic link."
            )

    def _cleanup_staging_path(self, path: Path) -> None:
        container = self._root / ".staging"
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

    @staticmethod
    def _ordered(
        sessions: Sequence[TradingSession],
    ) -> tuple[TradingSession, ...]:
        return tuple(
            sorted(
                sessions,
                key=lambda item: (
                    item.exchange,
                    item.trading_date,
                    item.open_time,
                    item.session_name,
                    item.session_id.hex,
                ),
            )
        )
