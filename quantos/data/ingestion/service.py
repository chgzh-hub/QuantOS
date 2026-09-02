"""Batch-only orchestration from Raw Bars to atomic standardized storage."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING

import structlog

from quantos.core.enums import DataQualitySeverity
from quantos.core.models import Bar
from quantos.core.time import utc_now
from quantos.data.exceptions import (
    DataStorageError,
    DuplicateIngestionError,
)
from quantos.data.ingestion.models import (
    IngestionPolicy,
    IngestionRequest,
    IngestionResult,
    IngestionStatus,
    NormalizationIssue,
    NormalizationIssueType,
)
from quantos.data.normalization import BarNormalizer
from quantos.data.quality import BarQualityValidator
from quantos.data.storage import LocalBarStore

if TYPE_CHECKING:
    from quantos.data.adapters.base import DataSourceAdapter

logger = structlog.get_logger(__name__)

IndexedBar = tuple[int, Bar]


class IngestionService:
    """Run one explicit ingestion without retry, scheduling, or broadcasting."""

    def __init__(
        self,
        *,
        adapter: DataSourceAdapter,
        store: LocalBarStore,
        normalizer: BarNormalizer | None = None,
        quality_validator: BarQualityValidator | None = None,
    ) -> None:
        self._adapter = adapter
        self._store = store
        self._normalizer = normalizer or BarNormalizer()
        self._quality = quality_validator or BarQualityValidator()

    async def ingest(self, request: IngestionRequest) -> IngestionResult:
        """Fetch, normalize, gate, and atomically store one requested batch."""
        started_at = utc_now()
        try:
            if await self._store.has_ingestion(request.ingestion_id):
                raise DuplicateIngestionError(
                    "The ingestion ID has already completed successfully."
                )
        except DuplicateIngestionError:
            raise
        except DataStorageError as error:
            return self._failure(
                request,
                started_at,
                received=0,
                normalized=0,
                issues=(self._storage_issue(),),
                error=error,
            )

        try:
            raw_records = await self._adapter.fetch_bars(request)
        except Exception as error:
            issue = NormalizationIssue(
                issue_type=NormalizationIssueType.ADAPTER_ERROR,
                severity=DataQualitySeverity.ERROR,
                message="The source adapter could not provide this batch safely.",
            )
            return self._failure(
                request,
                started_at,
                received=0,
                normalized=0,
                issues=(issue,),
                error=error,
            )

        if not raw_records:
            try:
                await self._store.complete_empty_ingestion(
                    request.ingestion_id, source=request.source
                )
            except DuplicateIngestionError:
                raise
            except (DataStorageError, OSError) as error:
                return self._failure(
                    request,
                    started_at,
                    received=0,
                    normalized=0,
                    issues=(self._storage_issue(),),
                    error=error,
                )
            return self._success(
                request,
                started_at,
                status=IngestionStatus.SUCCEEDED,
                received=0,
                normalized=0,
                issues=(),
                written=0,
                skipped=0,
                files=0,
            )

        try:
            normalization = self._normalizer.normalize(raw_records)
        except Exception as error:
            issue = NormalizationIssue(
                issue_type=NormalizationIssueType.INVALID_NUMBER,
                severity=DataQualitySeverity.ERROR,
                message="The raw batch could not be normalized safely.",
            )
            return self._failure(
                request,
                started_at,
                received=len(raw_records),
                normalized=0,
                issues=(issue,),
                error=error,
            )

        issues = list(normalization.rejected)
        indexed_bars: list[IndexedBar] = []
        for raw_index, bar in zip(
            normalization.normalized_indices,
            normalization.normalized,
            strict=True,
        ):
            boundary_issue = self._request_boundary_issue(
                request, raw_records[raw_index].source, raw_index, bar
            )
            if boundary_issue is None:
                indexed_bars.append((raw_index, bar))
            else:
                issues.append(boundary_issue)

        if issues and request.policy is IngestionPolicy.STRICT:
            return self._failure(
                request,
                started_at,
                received=len(raw_records),
                normalized=len(indexed_bars),
                issues=tuple(issues),
            )

        quality_bars, quality_issues = self._apply_quality_policy(
            indexed_bars, request.policy
        )
        issues.extend(quality_issues)
        if quality_issues and request.policy is IngestionPolicy.STRICT:
            return self._failure(
                request,
                started_at,
                received=len(raw_records),
                normalized=len(quality_bars),
                issues=tuple(issues),
            )

        if not quality_bars:
            return self._failure(
                request,
                started_at,
                received=len(raw_records),
                normalized=0,
                issues=tuple(issues),
            )

        try:
            write_result = await self._store.write_bars(
                tuple(bar for _, bar in quality_bars),
                source=request.source,
                ingestion_id=request.ingestion_id,
            )
        except DuplicateIngestionError:
            raise
        except (DataStorageError, OSError) as error:
            issues.append(self._storage_issue())
            return self._failure(
                request,
                started_at,
                received=len(raw_records),
                normalized=len(quality_bars),
                issues=tuple(issues),
                error=error,
            )

        status = IngestionStatus.PARTIAL if issues else IngestionStatus.SUCCEEDED
        return self._success(
            request,
            started_at,
            status=status,
            received=len(raw_records),
            normalized=len(quality_bars),
            issues=tuple(issues),
            written=write_result.records_written,
            skipped=write_result.records_skipped,
            files=write_result.files_written,
        )

    async def run(self, request: IngestionRequest) -> IngestionResult:
        """Compatibility-friendly name for explicitly running one batch."""
        return await self.ingest(request)

    def _apply_quality_policy(
        self,
        indexed_bars: Sequence[IndexedBar],
        policy: IngestionPolicy,
    ) -> tuple[list[IndexedBar], list[NormalizationIssue]]:
        if policy is IngestionPolicy.STRICT:
            report = self._quality.validate_bars(tuple(bar for _, bar in indexed_bars))
            if report.is_valid:
                return list(indexed_bars), []
            issue = NormalizationIssue(
                record_index=self._first_quality_index(indexed_bars, report.issues),
                issue_type=NormalizationIssueType.DATA_QUALITY,
                severity=DataQualitySeverity.ERROR,
                message="The normalized batch failed the data quality gate.",
            )
            return list(indexed_bars), [issue]

        accepted: list[IndexedBar] = []
        rejected: list[NormalizationIssue] = []
        for raw_index, bar in indexed_bars:
            candidate = tuple(item for _, item in (*accepted, (raw_index, bar)))
            report = self._quality.validate_bars(candidate)
            if report.is_valid:
                accepted.append((raw_index, bar))
            else:
                rejected.append(
                    NormalizationIssue(
                        record_index=raw_index,
                        issue_type=NormalizationIssueType.DATA_QUALITY,
                        severity=DataQualitySeverity.ERROR,
                        message="The normalized record failed the data quality gate.",
                        raw_symbol=bar.symbol[:64],
                    )
                )
        return accepted, rejected

    @staticmethod
    def _first_quality_index(
        indexed_bars: Sequence[IndexedBar], quality_issues: Sequence[object]
    ) -> int | None:
        if not quality_issues or not indexed_bars:
            return None
        return indexed_bars[0][0]

    @staticmethod
    def _request_boundary_issue(
        request: IngestionRequest,
        raw_source: str,
        raw_index: int,
        bar: Bar,
    ) -> NormalizationIssue | None:
        issue_type: NormalizationIssueType | None = None
        message = ""
        if raw_source.strip() != request.source:
            issue_type = NormalizationIssueType.SOURCE_MISMATCH
            message = "Raw record source does not match the ingestion request."
        elif not request.start <= bar.timestamp < request.end:
            issue_type = NormalizationIssueType.OUT_OF_RANGE
            message = "Normalized timestamp is outside the requested range."
        elif bar.exchange != request.exchange:
            issue_type = NormalizationIssueType.WRONG_EXCHANGE
            message = "Normalized exchange does not match the request."
        elif bar.timeframe is not request.timeframe:
            issue_type = NormalizationIssueType.WRONG_TIMEFRAME
            message = "Normalized timeframe does not match the request."
        elif request.requested_symbols and bar.symbol not in set(
            request.requested_symbols
        ):
            issue_type = NormalizationIssueType.UNEXPECTED_SYMBOL
            message = "Normalized symbol was not requested."
        if issue_type is None:
            return None
        return NormalizationIssue(
            record_index=raw_index,
            issue_type=issue_type,
            severity=DataQualitySeverity.ERROR,
            message=message,
            raw_symbol=bar.symbol[:64],
        )

    @staticmethod
    def _storage_issue() -> NormalizationIssue:
        return NormalizationIssue(
            issue_type=NormalizationIssueType.STORAGE_ERROR,
            severity=DataQualitySeverity.ERROR,
            message="The standardized batch could not be committed safely.",
        )

    def _failure(
        self,
        request: IngestionRequest,
        started_at: datetime,
        *,
        received: int,
        normalized: int,
        issues: tuple[NormalizationIssue, ...],
        error: BaseException | None = None,
    ) -> IngestionResult:
        self._log_terminal(
            request,
            IngestionStatus.FAILED,
            received,
            normalized,
            self._rejected_count(issues),
            error,
        )
        return IngestionResult(
            ingestion_id=request.ingestion_id,
            status=IngestionStatus.FAILED,
            source=request.source,
            received_records=received,
            normalized_records=normalized,
            rejected_records=self._rejected_count(issues),
            written_records=0,
            skipped_records=0,
            files_written=0,
            started_at=started_at,
            finished_at=utc_now(),
            issues=issues,
        )

    def _success(
        self,
        request: IngestionRequest,
        started_at: datetime,
        *,
        status: IngestionStatus,
        received: int,
        normalized: int,
        issues: tuple[NormalizationIssue, ...],
        written: int,
        skipped: int,
        files: int,
    ) -> IngestionResult:
        rejected = self._rejected_count(issues)
        self._log_terminal(request, status, received, normalized, rejected)
        return IngestionResult(
            ingestion_id=request.ingestion_id,
            status=status,
            source=request.source,
            received_records=received,
            normalized_records=normalized,
            rejected_records=rejected,
            written_records=written,
            skipped_records=skipped,
            files_written=files,
            started_at=started_at,
            finished_at=utc_now(),
            issues=issues,
        )

    @staticmethod
    def _rejected_count(issues: Sequence[NormalizationIssue]) -> int:
        return len(
            {
                issue.record_index
                for issue in issues
                if issue.record_index is not None
                and issue.severity is DataQualitySeverity.ERROR
            }
        )

    def _log_terminal(
        self,
        request: IngestionRequest,
        status: IngestionStatus,
        received: int,
        normalized: int,
        rejected: int,
        error: BaseException | None = None,
    ) -> None:
        fields: dict[str, str | int] = {
            "ingestion_id": str(request.ingestion_id),
            "source": request.source,
            "adapter_name": self._adapter.adapter_name,
            "status": status.value,
            "received_records": received,
            "normalized_records": normalized,
            "rejected_records": rejected,
        }
        if error is None:
            logger.info("market_data_ingestion_completed", **fields)
        else:
            logger.error(
                "market_data_ingestion_failed",
                exception_type=type(error).__name__,
                **fields,
            )
