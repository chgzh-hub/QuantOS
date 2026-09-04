"""Strict local Parquet stores for Corporate Actions and cumulative Factors."""

import asyncio
import re
from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from uuid import UUID, uuid4

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from quantos.core.enums import AdjustmentType, CorporateActionType
from quantos.core.models import AdjustmentFactor, CorporateAction
from quantos.core.time import utc_now
from quantos.data.contracts import normalize_exchange
from quantos.data.exceptions import (
    DataStorageError,
    DataValidationError,
    UnsupportedSchemaVersionError,
)
from quantos.data.quality import DataQualityReport
from quantos.data.reference.action_codec import (
    ADJUSTMENT_FACTOR_SCHEMA_VERSION,
    CORPORATE_ACTION_SCHEMA_VERSION,
    AdjustmentFactorParquetCodec,
    CorporateActionParquetCodec,
)
from quantos.data.reference.action_quality import (
    AdjustmentFactorQualityValidator,
    CorporateActionQualityValidator,
)
from quantos.data.reference.atomic import ReferenceAtomicInfrastructure
from quantos.data.reference.exceptions import (
    ReferenceDataConflictError,
    ReferenceDataCorruptionError,
    ReferenceDataRecoveryRequiredError,
    ReferenceDataStorageError,
)
from quantos.data.reference.models import (
    ReferenceFileMetadata,
    ReferenceManifest,
    ReferenceSchema,
    ReferenceWriteResult,
)
from quantos.data.storage.models import (
    DataLineage,
    IngestionReceipt,
    StoreValidationResult,
)
from quantos.data.storage.store import compute_file_sha256

_SAFE_PARTITION = re.compile(r"^[A-Z0-9._-]+$")


class _ReferenceFactFiles:
    """Shared low-level file verification for the two fact namespaces."""

    def __init__(self, root: Path) -> None:
        self.atomic = ReferenceAtomicInfrastructure(root)

    @property
    def root(self) -> Path:
        return self.atomic.root

    def verified_path(
        self,
        entry: ReferenceFileMetadata,
        *,
        schema: ReferenceSchema,
        schema_version: int,
        check_hash: bool = True,
    ) -> Path:
        if entry.schema_name is not schema:
            raise ReferenceDataCorruptionError("Unexpected Reference schema.")
        if entry.schema_version != schema_version:
            raise UnsupportedSchemaVersionError(
                f"Unsupported {schema.value} schema version: {entry.schema_version}."
            )
        path = self.atomic.safe_absolute_path(Path(entry.relative_path))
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
    def validate_metadata(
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
        if entry.adjustment_type is not None:
            expected[b"adjustment_type"] = entry.adjustment_type.value.encode()
        if any(metadata.get(key) != value for key, value in expected.items()):
            raise ReferenceDataCorruptionError(
                f"Reference Parquet metadata mismatch: {entry.relative_path}."
            )


class LocalCorporateActionStore:
    """Store immutable Corporate Action facts without database access."""

    def __init__(self, root: Path) -> None:
        self._files = _ReferenceFactFiles(root)
        self._codec = CorporateActionParquetCodec()
        self._quality = CorporateActionQualityValidator()

    @property
    def root(self) -> Path:
        return self._files.root

    async def write_corporate_actions(
        self,
        actions: Sequence[CorporateAction],
        *,
        source: str,
        ingestion_id: UUID | None = None,
    ) -> ReferenceWriteResult:
        return await asyncio.to_thread(
            self._write_corporate_actions,
            tuple(actions),
            source,
            ingestion_id,
        )

    async def get_corporate_actions(
        self,
        instrument_id: UUID,
        *,
        start: date | None = None,
        end: date | None = None,
        action_type: CorporateActionType | None = None,
    ) -> tuple[CorporateAction, ...]:
        return await self.list_corporate_actions(
            instrument_id=instrument_id,
            start=start,
            end=end,
            action_type=action_type,
        )

    async def list_corporate_actions(
        self,
        *,
        instrument_id: UUID | None = None,
        exchange: str | None = None,
        start: date | None = None,
        end: date | None = None,
        action_type: CorporateActionType | None = None,
    ) -> tuple[CorporateAction, ...]:
        return await asyncio.to_thread(
            self._list_corporate_actions,
            instrument_id,
            exchange,
            start,
            end,
            action_type,
        )

    async def list_files(self) -> tuple[ReferenceFileMetadata, ...]:
        return await asyncio.to_thread(
            lambda: tuple(
                entry
                for entry in self._files.atomic.load_manifest().files
                if entry.schema_name is ReferenceSchema.CORPORATE_ACTIONS
            )
        )

    async def validate_store(self) -> StoreValidationResult:
        return await asyncio.to_thread(self._validate_store)

    def _write_corporate_actions(
        self,
        actions: tuple[CorporateAction, ...],
        source: str,
        requested_ingestion_id: UUID | None,
    ) -> ReferenceWriteResult:
        normalized_source = source.strip()
        if not actions or not normalized_source:
            raise DataValidationError(
                "Corporate Action batch and source must not be empty."
            )
        if any(action.source != normalized_source for action in actions):
            raise DataValidationError(
                "Corporate Action record source must match ingestion source."
            )
        report = self._quality.validate_actions(actions)
        if not report.is_valid:
            raise DataValidationError(
                "Corporate Action batch failed the strict quality gate."
            )
        ordered = self._ordered(actions)
        manifest = self._files.atomic.load_manifest()
        ingestion_id = requested_ingestion_id or uuid4()
        self._files.atomic.ensure_ingestion_available(manifest, ingestion_id)
        target_paths = {
            self._partition_path(action.exchange, action.ex_date.year).as_posix()
            for action in ordered
        }
        existing_by_path = {
            path: self._read_path(manifest, path) for path in target_paths
        }
        new_by_path: dict[str, list[CorporateAction]] = defaultdict(list)
        skipped = 0
        for action in ordered:
            path = self._partition_path(action.exchange, action.ex_date.year).as_posix()
            existing = (*existing_by_path[path], *new_by_path[path])
            if action in existing:
                skipped += 1
                continue
            self._raise_on_conflict(action, existing)
            new_by_path[path].append(action)
        return self._commit_actions(
            manifest,
            new_by_path,
            existing_by_path,
            source=normalized_source,
            ingestion_id=ingestion_id,
            skipped=skipped,
            quality_report=report,
        )

    def _commit_actions(
        self,
        manifest: ReferenceManifest,
        new_by_path: dict[str, list[CorporateAction]],
        existing_by_path: dict[str, tuple[CorporateAction, ...]],
        *,
        source: str,
        ingestion_id: UUID,
        skipped: int,
        quality_report: DataQualityReport,
    ) -> ReferenceWriteResult:
        created_at = utc_now()
        lineage = DataLineage(
            source=source,
            ingestion_id=ingestion_id,
            created_at=created_at,
            schema_version=CORPORATE_ACTION_SCHEMA_VERSION,
        )
        written = sum(len(items) for items in new_by_path.values())
        receipt = IngestionReceipt(
            ingestion_id=ingestion_id,
            source=source,
            completed_at=created_at,
            records_written=written,
            records_skipped=skipped,
        )
        if written == 0:
            self._files.atomic.write_manifest_atomic(
                ReferenceManifest(
                    files=manifest.files,
                    completed_ingestions=manifest.completed_ingestions + (receipt,),
                )
            )
            return ReferenceWriteResult(
                files_written=0,
                records_written=0,
                records_skipped=skipped,
                quality_report=quality_report,
                lineage=lineage,
            )
        staging = self._files.atomic.staging_path(ingestion_id)
        entries: list[ReferenceFileMetadata] = []
        preserve = False
        try:
            staging.mkdir(parents=True, exist_ok=False)
            for relative_path, additions in sorted(new_by_path.items()):
                if not additions:
                    continue
                merged = self._ordered((*existing_by_path[relative_path], *additions))
                if not self._quality.validate_actions(merged).is_valid:
                    raise DataValidationError(
                        "Corporate Action conflicts with stored facts."
                    )
                entries.append(
                    self._write_partition(
                        merged,
                        Path(relative_path),
                        source=source,
                        lineage=lineage,
                        output_root=staging,
                    )
                )
            self._validate_staged(tuple(entries), staging)
            self._files.atomic.commit_staged(
                manifest,
                tuple(entries),
                receipt=receipt,
                staging_root=staging,
            )
        except ReferenceDataRecoveryRequiredError:
            preserve = True
            raise
        except (DataStorageError, DataValidationError):
            raise
        except (OSError, pa.ArrowException) as error:
            raise ReferenceDataStorageError(
                "Corporate Action write failed safely before commit."
            ) from error
        finally:
            if not preserve:
                self._files.atomic.cleanup_staging_path(staging)
        return ReferenceWriteResult(
            files_written=len(entries),
            records_written=written,
            records_skipped=skipped,
            quality_report=quality_report,
            lineage=lineage,
            file_metadata=tuple(entries),
        )

    def _write_partition(
        self,
        actions: tuple[CorporateAction, ...],
        relative_path: Path,
        *,
        source: str,
        lineage: DataLineage,
        output_root: Path,
    ) -> ReferenceFileMetadata:
        file_id = uuid4()
        exchange = actions[0].exchange
        year = actions[0].ex_date.year
        relative_path = relative_path.with_name(f"actions-{file_id}.parquet")
        target = self._files.atomic.safe_path_under(output_root, relative_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        table = self._codec.actions_to_table(actions)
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
        self._files.atomic.write_parquet_atomic(
            table.replace_schema_metadata(metadata), target
        )
        return ReferenceFileMetadata(
            file_id=file_id,
            relative_path=relative_path.as_posix(),
            schema_name=ReferenceSchema.CORPORATE_ACTIONS,
            schema_version=CORPORATE_ACTION_SCHEMA_VERSION,
            record_count=len(actions),
            content_hash=compute_file_sha256(target),
            created_at=lineage.created_at,
            source=source,
            ingestion_id=lineage.ingestion_id,
            lineage_id=lineage.lineage_id,
            exchange=exchange,
            partition_year=year,
        )

    def _validate_staged(
        self, entries: tuple[ReferenceFileMetadata, ...], root: Path
    ) -> None:
        all_actions: list[CorporateAction] = []
        for entry in entries:
            path = self._files.atomic.safe_path_under(root, Path(entry.relative_path))
            if compute_file_sha256(path) != entry.content_hash:
                raise ReferenceDataStorageError("Staged Action hash mismatch.")
            all_actions.extend(self._decode_entry(entry, path))
        if not self._quality.validate_actions(self._ordered(all_actions)).is_valid:
            raise ReferenceDataStorageError(
                "Staged Corporate Action quality validation failed."
            )

    def _read_path(
        self, manifest: ReferenceManifest, relative_path: str
    ) -> tuple[CorporateAction, ...]:
        logical_path = Path(relative_path)
        entry = next(
            (
                item
                for item in manifest.files
                if item.schema_name is ReferenceSchema.CORPORATE_ACTIONS
                and self._partition_path(item.exchange, item.partition_year)
                == logical_path
            ),
            None,
        )
        return () if entry is None else self._read_entry(entry)

    def _read_entry(self, entry: ReferenceFileMetadata) -> tuple[CorporateAction, ...]:
        path = self._files.verified_path(
            entry,
            schema=ReferenceSchema.CORPORATE_ACTIONS,
            schema_version=CORPORATE_ACTION_SCHEMA_VERSION,
        )
        return self._decode_entry(entry, path)

    def _decode_entry(
        self, entry: ReferenceFileMetadata, path: Path
    ) -> tuple[CorporateAction, ...]:
        try:
            table = pq.ParquetFile(path).read()
            self._files.validate_metadata(entry, table.schema.metadata or {})
            actions = self._codec.table_to_actions(table)
        except (OSError, ValueError, pa.ArrowException) as error:
            raise ReferenceDataCorruptionError(
                "Stored Corporate Action Parquet cannot be decoded."
            ) from error
        if len(actions) != entry.record_count:
            raise ReferenceDataCorruptionError("Corporate Action count mismatch.")
        path = Path(entry.relative_path)
        expected_parent = self._partition_path(
            entry.exchange, entry.partition_year
        ).parent
        if (
            path.parent != expected_parent
            or re.fullmatch(r"actions-[0-9a-f-]{36}\.parquet", path.name) is None
            or any(
                action.exchange != entry.exchange
                or action.ex_date.year != entry.partition_year
                for action in actions
            )
        ):
            raise ReferenceDataCorruptionError("Corporate Action partition mismatch.")
        return actions

    def _list_corporate_actions(
        self,
        instrument_id: UUID | None,
        exchange: str | None,
        start: date | None,
        end: date | None,
        action_type: CorporateActionType | None,
    ) -> tuple[CorporateAction, ...]:
        if start is not None and end is not None and start > end:
            raise DataValidationError("Action start date must not exceed end date.")
        normalized_exchange = None if exchange is None else normalize_exchange(exchange)
        selected = tuple(
            action
            for entry in self._files.atomic.load_manifest().files
            if entry.schema_name is ReferenceSchema.CORPORATE_ACTIONS
            and (normalized_exchange is None or entry.exchange == normalized_exchange)
            for action in self._read_entry(entry)
            if (instrument_id is None or action.instrument_id == instrument_id)
            and (start is None or action.ex_date >= start)
            and (end is None or action.ex_date <= end)
            and (action_type is None or action.action_type is action_type)
        )
        if not self._quality.validate_actions(self._ordered(selected)).is_valid:
            raise ReferenceDataCorruptionError(
                "Stored Corporate Actions failed read-time quality validation."
            )
        return self._ordered(selected)

    def _validate_store(self) -> StoreValidationResult:
        try:
            manifest = self._files.atomic.load_manifest(require_exists=True)
            entries = tuple(
                item
                for item in manifest.files
                if item.schema_name is ReferenceSchema.CORPORATE_ACTIONS
            )
            actions = tuple(
                action for entry in entries for action in self._read_entry(entry)
            )
            valid = self._quality.validate_actions(self._ordered(actions)).is_valid
            issues = () if valid else ("Corporate Action quality failed.",)
            return StoreValidationResult(
                is_valid=valid,
                files_checked=len(entries),
                records_checked=len(actions),
                issues=issues,
            )
        except DataStorageError as error:
            return StoreValidationResult(
                is_valid=False,
                files_checked=0,
                records_checked=0,
                issues=(str(error),),
            )

    @staticmethod
    def _raise_on_conflict(
        action: CorporateAction, existing: Sequence[CorporateAction]
    ) -> None:
        for stored in existing:
            if stored.action_id == action.action_id and stored != action:
                raise ReferenceDataConflictError(
                    "A stored Corporate Action ID has different facts."
                )

    @staticmethod
    def _partition_path(exchange: str, year: int) -> Path:
        if _SAFE_PARTITION.fullmatch(exchange) is None:
            raise DataValidationError("Exchange is unsafe for a partition path.")
        return Path(
            "corporate_actions",
            f"exchange={exchange}",
            f"year={year:04d}",
            "actions.parquet",
        )

    @staticmethod
    def _ordered(
        actions: Sequence[CorporateAction],
    ) -> tuple[CorporateAction, ...]:
        return tuple(
            sorted(
                actions,
                key=lambda item: (
                    item.ex_date,
                    item.action_type.value,
                    item.action_id.hex,
                ),
            )
        )


class LocalAdjustmentFactorStore:
    """Store direction-specific cumulative factors without deriving them."""

    def __init__(self, root: Path) -> None:
        self._files = _ReferenceFactFiles(root)
        self._codec = AdjustmentFactorParquetCodec()
        self._quality = AdjustmentFactorQualityValidator()

    @property
    def root(self) -> Path:
        return self._files.root

    async def write_adjustment_factors(
        self,
        factors: Sequence[AdjustmentFactor],
        *,
        source: str,
        ingestion_id: UUID | None = None,
    ) -> ReferenceWriteResult:
        return await asyncio.to_thread(
            self._write_adjustment_factors,
            tuple(factors),
            source,
            ingestion_id,
        )

    async def get_adjustment_factors(
        self,
        instrument_id: UUID,
        adjustment_type: AdjustmentType,
        *,
        start: date | None = None,
        end: date | None = None,
    ) -> tuple[AdjustmentFactor, ...]:
        return await asyncio.to_thread(
            self._get_adjustment_factors,
            instrument_id,
            adjustment_type,
            start,
            end,
        )

    async def get_factor_for_date(
        self,
        instrument_id: UUID,
        trading_date: date,
        adjustment_type: AdjustmentType,
    ) -> AdjustmentFactor | None:
        factors = await self.get_adjustment_factors(
            instrument_id,
            adjustment_type,
            end=trading_date,
        )
        return factors[-1] if factors else None

    async def list_files(self) -> tuple[ReferenceFileMetadata, ...]:
        return await asyncio.to_thread(
            lambda: tuple(
                entry
                for entry in self._files.atomic.load_manifest().files
                if entry.schema_name is ReferenceSchema.ADJUSTMENT_FACTORS
            )
        )

    async def validate_store(self) -> StoreValidationResult:
        return await asyncio.to_thread(self._validate_store)

    def _write_adjustment_factors(
        self,
        factors: tuple[AdjustmentFactor, ...],
        source: str,
        requested_ingestion_id: UUID | None,
    ) -> ReferenceWriteResult:
        normalized_source = source.strip()
        if not factors or not normalized_source:
            raise DataValidationError(
                "Adjustment Factor batch and source must not be empty."
            )
        if any(factor.source != normalized_source for factor in factors):
            raise DataValidationError(
                "Adjustment Factor record source must match ingestion source."
            )
        report = self._quality.validate_factors(factors)
        if not report.is_valid:
            raise DataValidationError(
                "Adjustment Factor batch failed the strict quality gate."
            )
        ordered = self._ordered(factors)
        manifest = self._files.atomic.load_manifest()
        ingestion_id = requested_ingestion_id or uuid4()
        self._files.atomic.ensure_ingestion_available(manifest, ingestion_id)
        target_paths = {
            self._partition_path(
                factor.exchange,
                factor.adjustment_type,
                factor.effective_date.year,
            ).as_posix()
            for factor in ordered
        }
        existing_by_path = {
            path: self._read_path(manifest, path) for path in target_paths
        }
        new_by_path: dict[str, list[AdjustmentFactor]] = defaultdict(list)
        skipped = 0
        for factor in ordered:
            path = self._partition_path(
                factor.exchange,
                factor.adjustment_type,
                factor.effective_date.year,
            ).as_posix()
            existing = (*existing_by_path[path], *new_by_path[path])
            if factor in existing:
                skipped += 1
                continue
            self._raise_on_conflict(factor, existing)
            new_by_path[path].append(factor)
        return self._commit_factors(
            manifest,
            new_by_path,
            existing_by_path,
            source=normalized_source,
            ingestion_id=ingestion_id,
            skipped=skipped,
            quality_report=report,
        )

    def _commit_factors(
        self,
        manifest: ReferenceManifest,
        new_by_path: dict[str, list[AdjustmentFactor]],
        existing_by_path: dict[str, tuple[AdjustmentFactor, ...]],
        *,
        source: str,
        ingestion_id: UUID,
        skipped: int,
        quality_report: DataQualityReport,
    ) -> ReferenceWriteResult:
        created_at = utc_now()
        lineage = DataLineage(
            source=source,
            ingestion_id=ingestion_id,
            created_at=created_at,
            schema_version=ADJUSTMENT_FACTOR_SCHEMA_VERSION,
        )
        written = sum(len(items) for items in new_by_path.values())
        receipt = IngestionReceipt(
            ingestion_id=ingestion_id,
            source=source,
            completed_at=created_at,
            records_written=written,
            records_skipped=skipped,
        )
        if written == 0:
            self._files.atomic.write_manifest_atomic(
                ReferenceManifest(
                    files=manifest.files,
                    completed_ingestions=manifest.completed_ingestions + (receipt,),
                )
            )
            return ReferenceWriteResult(
                files_written=0,
                records_written=0,
                records_skipped=skipped,
                quality_report=quality_report,
                lineage=lineage,
            )
        staging = self._files.atomic.staging_path(ingestion_id)
        entries: list[ReferenceFileMetadata] = []
        preserve = False
        try:
            staging.mkdir(parents=True, exist_ok=False)
            for relative_path, additions in sorted(new_by_path.items()):
                if not additions:
                    continue
                merged = self._ordered((*existing_by_path[relative_path], *additions))
                if not self._quality.validate_factors(merged).is_valid:
                    raise DataValidationError(
                        "Adjustment Factor conflicts with stored facts."
                    )
                entries.append(
                    self._write_partition(
                        merged,
                        Path(relative_path),
                        source=source,
                        lineage=lineage,
                        output_root=staging,
                    )
                )
            self._validate_staged(tuple(entries), staging)
            self._files.atomic.commit_staged(
                manifest,
                tuple(entries),
                receipt=receipt,
                staging_root=staging,
            )
        except ReferenceDataRecoveryRequiredError:
            preserve = True
            raise
        except (DataStorageError, DataValidationError):
            raise
        except (OSError, pa.ArrowException) as error:
            raise ReferenceDataStorageError(
                "Adjustment Factor write failed safely before commit."
            ) from error
        finally:
            if not preserve:
                self._files.atomic.cleanup_staging_path(staging)
        return ReferenceWriteResult(
            files_written=len(entries),
            records_written=written,
            records_skipped=skipped,
            quality_report=quality_report,
            lineage=lineage,
            file_metadata=tuple(entries),
        )

    def _write_partition(
        self,
        factors: tuple[AdjustmentFactor, ...],
        relative_path: Path,
        *,
        source: str,
        lineage: DataLineage,
        output_root: Path,
    ) -> ReferenceFileMetadata:
        file_id = uuid4()
        exchange = factors[0].exchange
        adjustment_type = factors[0].adjustment_type
        year = factors[0].effective_date.year
        relative_path = relative_path.with_name(f"factors-{file_id}.parquet")
        target = self._files.atomic.safe_path_under(output_root, relative_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        table = self._codec.factors_to_table(factors)
        metadata = dict(table.schema.metadata or {})
        metadata.update(
            {
                b"file_id": str(file_id).encode(),
                b"ingestion_id": str(lineage.ingestion_id).encode(),
                b"lineage_id": str(lineage.lineage_id).encode(),
                b"source": source.encode(),
                b"exchange": exchange.encode(),
                b"partition_year": str(year).encode(),
                b"adjustment_type": adjustment_type.value.encode(),
            }
        )
        self._files.atomic.write_parquet_atomic(
            table.replace_schema_metadata(metadata), target
        )
        return ReferenceFileMetadata(
            file_id=file_id,
            relative_path=relative_path.as_posix(),
            schema_name=ReferenceSchema.ADJUSTMENT_FACTORS,
            schema_version=ADJUSTMENT_FACTOR_SCHEMA_VERSION,
            record_count=len(factors),
            content_hash=compute_file_sha256(target),
            created_at=lineage.created_at,
            source=source,
            ingestion_id=lineage.ingestion_id,
            lineage_id=lineage.lineage_id,
            exchange=exchange,
            partition_year=year,
            adjustment_type=adjustment_type,
        )

    def _validate_staged(
        self, entries: tuple[ReferenceFileMetadata, ...], root: Path
    ) -> None:
        all_factors: list[AdjustmentFactor] = []
        for entry in entries:
            path = self._files.atomic.safe_path_under(root, Path(entry.relative_path))
            if compute_file_sha256(path) != entry.content_hash:
                raise ReferenceDataStorageError("Staged Factor hash mismatch.")
            all_factors.extend(self._decode_entry(entry, path))
        if not self._quality.validate_factors(self._ordered(all_factors)).is_valid:
            raise ReferenceDataStorageError(
                "Staged Adjustment Factor quality validation failed."
            )

    def _read_path(
        self, manifest: ReferenceManifest, relative_path: str
    ) -> tuple[AdjustmentFactor, ...]:
        logical_path = Path(relative_path)
        entry = next(
            (
                item
                for item in manifest.files
                if item.schema_name is ReferenceSchema.ADJUSTMENT_FACTORS
                and item.adjustment_type is not None
                and self._partition_path(
                    item.exchange,
                    item.adjustment_type,
                    item.partition_year,
                )
                == logical_path
            ),
            None,
        )
        return () if entry is None else self._read_entry(entry)

    def _read_entry(self, entry: ReferenceFileMetadata) -> tuple[AdjustmentFactor, ...]:
        path = self._files.verified_path(
            entry,
            schema=ReferenceSchema.ADJUSTMENT_FACTORS,
            schema_version=ADJUSTMENT_FACTOR_SCHEMA_VERSION,
        )
        return self._decode_entry(entry, path)

    def _decode_entry(
        self, entry: ReferenceFileMetadata, path: Path
    ) -> tuple[AdjustmentFactor, ...]:
        try:
            table = pq.ParquetFile(path).read()
            self._files.validate_metadata(entry, table.schema.metadata or {})
            factors = self._codec.table_to_factors(table)
        except (OSError, ValueError, pa.ArrowException) as error:
            raise ReferenceDataCorruptionError(
                "Stored Adjustment Factor Parquet cannot be decoded."
            ) from error
        if len(factors) != entry.record_count:
            raise ReferenceDataCorruptionError("Adjustment Factor count mismatch.")
        if entry.adjustment_type is None:
            raise ReferenceDataCorruptionError(
                "Adjustment Factor metadata is missing adjustment_type."
            )
        expected_parent = self._partition_path(
            entry.exchange, entry.adjustment_type, entry.partition_year
        ).parent
        path = Path(entry.relative_path)
        if (
            path.parent != expected_parent
            or re.fullmatch(r"factors-[0-9a-f-]{36}\.parquet", path.name) is None
            or any(
                factor.exchange != entry.exchange
                or factor.adjustment_type is not entry.adjustment_type
                or factor.effective_date.year != entry.partition_year
                for factor in factors
            )
        ):
            raise ReferenceDataCorruptionError("Adjustment Factor partition mismatch.")
        return factors

    def _get_adjustment_factors(
        self,
        instrument_id: UUID,
        adjustment_type: AdjustmentType,
        start: date | None,
        end: date | None,
    ) -> tuple[AdjustmentFactor, ...]:
        if adjustment_type is AdjustmentType.NONE:
            raise DataValidationError("NONE does not have stored factors.")
        if start is not None and end is not None and start > end:
            raise DataValidationError("Factor start date must not exceed end date.")
        selected = tuple(
            factor
            for entry in self._files.atomic.load_manifest().files
            if entry.schema_name is ReferenceSchema.ADJUSTMENT_FACTORS
            and entry.adjustment_type is adjustment_type
            for factor in self._read_entry(entry)
            if factor.instrument_id == instrument_id
            and (start is None or factor.effective_date >= start)
            and (end is None or factor.effective_date <= end)
        )
        ordered = self._ordered(selected)
        if not self._quality.validate_factors(ordered).is_valid:
            raise ReferenceDataCorruptionError(
                "Stored Adjustment Factors failed read-time quality validation."
            )
        return ordered

    def _validate_store(self) -> StoreValidationResult:
        try:
            manifest = self._files.atomic.load_manifest(require_exists=True)
            entries = tuple(
                item
                for item in manifest.files
                if item.schema_name is ReferenceSchema.ADJUSTMENT_FACTORS
            )
            factors = tuple(
                factor for entry in entries for factor in self._read_entry(entry)
            )
            valid = self._quality.validate_factors(self._ordered(factors)).is_valid
            issues = () if valid else ("Adjustment Factor quality failed.",)
            return StoreValidationResult(
                is_valid=valid,
                files_checked=len(entries),
                records_checked=len(factors),
                issues=issues,
            )
        except DataStorageError as error:
            return StoreValidationResult(
                is_valid=False,
                files_checked=0,
                records_checked=0,
                issues=(str(error),),
            )

    @staticmethod
    def _raise_on_conflict(
        factor: AdjustmentFactor, existing: Sequence[AdjustmentFactor]
    ) -> None:
        key = (
            factor.instrument_id,
            factor.effective_date,
            factor.adjustment_type,
        )
        for stored in existing:
            stored_key = (
                stored.instrument_id,
                stored.effective_date,
                stored.adjustment_type,
            )
            if stored.factor_id == factor.factor_id and stored != factor:
                raise ReferenceDataConflictError(
                    "A stored Adjustment Factor ID has different facts."
                )
            if stored_key == key and stored != factor:
                raise ReferenceDataConflictError(
                    "A stored cumulative Factor key has different facts."
                )

    @staticmethod
    def _partition_path(
        exchange: str, adjustment_type: AdjustmentType, year: int
    ) -> Path:
        if _SAFE_PARTITION.fullmatch(exchange) is None:
            raise DataValidationError("Exchange is unsafe for a partition path.")
        if adjustment_type is AdjustmentType.NONE:
            raise DataValidationError("NONE does not have a Factor partition.")
        return Path(
            "adjustment_factors",
            f"exchange={exchange}",
            f"adjustment={adjustment_type.value.upper()}",
            f"year={year:04d}",
            "factors.parquet",
        )

    @staticmethod
    def _ordered(
        factors: Sequence[AdjustmentFactor],
    ) -> tuple[AdjustmentFactor, ...]:
        return tuple(
            sorted(
                factors,
                key=lambda item: (
                    item.instrument_id.hex,
                    item.adjustment_type.value,
                    item.effective_date,
                    item.factor_id.hex,
                ),
            )
        )
