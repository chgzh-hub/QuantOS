"""Immutable chronological split and out-of-sample research contracts."""

from __future__ import annotations

import hashlib
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Self
from uuid import UUID, uuid4

from pydantic import Field, StrictInt, field_validator, model_validator

from quantos.backtest import BacktestConfig, BacktestMetrics
from quantos.backtest.costs import ExecutionCostConfig
from quantos.core.enums import AdjustmentType, BacktestExecutionMode, Timeframe
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import SemanticVersion, Sha256Hex, StrategyCode
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, PositiveDecimal, UtcDateTime
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.models import ResearchComparison


class ResearchSplitType(StrEnum):
    """The only chronological evaluation stages supported by M1-02."""

    DEVELOPMENT = "development"
    VALIDATION = "validation"
    OUT_OF_SAMPLE = "out_of_sample"


class ResearchTimeSplit(DomainModel):
    """One left-closed, right-open evaluation interval."""

    split_id: UUID = Field(default_factory=uuid4)
    split_type: ResearchSplitType
    start: UtcDateTime
    end: UtcDateTime

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.start >= self.end:
            raise ValueError("Research split start must be earlier than end")
        return self

    def contains(self, timestamp: datetime) -> bool:
        """Return left-closed, right-open membership."""
        return self.start <= timestamp < self.end


def compute_research_plan_hash(
    *,
    base_snapshot_hash: str,
    development: ResearchTimeSplit,
    validation: ResearchTimeSplit,
    out_of_sample: ResearchTimeSplit,
    warmup_bars: int,
) -> str:
    """Hash behavioral split inputs, excluding IDs and descriptive metadata."""
    payload = {
        "base_snapshot_hash": base_snapshot_hash,
        "splits": [
            {
                "end": split.end.isoformat(),
                "split_type": split.split_type.value,
                "start": split.start.isoformat(),
            }
            for split in (development, validation, out_of_sample)
        ],
        "warmup_bars": warmup_bars,
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


class ResearchDatasetPlan(DomainModel):
    """Frozen continuous DEV/Validation/OOS plan for one Base Snapshot."""

    plan_id: UUID = Field(default_factory=uuid4)
    name: NonEmptyStr
    created_at: UtcDateTime = Field(default_factory=utc_now)
    created_by: NonEmptyStr
    base_snapshot_id: UUID
    base_snapshot_hash: Sha256Hex
    development: ResearchTimeSplit
    validation: ResearchTimeSplit
    out_of_sample: ResearchTimeSplit
    warmup_bars: StrictInt = Field(ge=0)
    plan_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        name: str,
        created_by: str,
        base_snapshot_id: UUID,
        base_snapshot_hash: str,
        development: ResearchTimeSplit,
        validation: ResearchTimeSplit,
        out_of_sample: ResearchTimeSplit,
        warmup_bars: int,
    ) -> ResearchDatasetPlan:
        plan_hash = compute_research_plan_hash(
            base_snapshot_hash=base_snapshot_hash,
            development=development,
            validation=validation,
            out_of_sample=out_of_sample,
            warmup_bars=warmup_bars,
        )
        return cls(
            name=name,
            created_by=created_by,
            base_snapshot_id=base_snapshot_id,
            base_snapshot_hash=base_snapshot_hash,
            development=development,
            validation=validation,
            out_of_sample=out_of_sample,
            warmup_bars=warmup_bars,
            plan_hash=plan_hash,
        )

    @model_validator(mode="after")
    def validate_protocol(self) -> Self:
        expected_types = (
            ResearchSplitType.DEVELOPMENT,
            ResearchSplitType.VALIDATION,
            ResearchSplitType.OUT_OF_SAMPLE,
        )
        splits = self.ordered_splits
        if tuple(item.split_type for item in splits) != expected_types:
            raise ValueError("Research plan split types are inconsistent")
        if self.development.end != self.validation.start:
            raise ValueError("Development and validation must be continuous")
        if self.validation.end != self.out_of_sample.start:
            raise ValueError("Validation and out-of-sample must be continuous")
        expected_hash = compute_research_plan_hash(
            base_snapshot_hash=self.base_snapshot_hash,
            development=self.development,
            validation=self.validation,
            out_of_sample=self.out_of_sample,
            warmup_bars=self.warmup_bars,
        )
        if self.plan_hash != expected_hash:
            raise ValueError("Research dataset plan hash is inconsistent")
        return self

    @property
    def ordered_splits(self) -> tuple[ResearchTimeSplit, ...]:
        return (self.development, self.validation, self.out_of_sample)


class ResearchBacktestSettings(DomainModel):
    """Fixed non-temporal BacktestConfig inputs shared by every split."""

    timeframe: Timeframe
    adjustment: AdjustmentType = AdjustmentType.NONE
    initial_cash: PositiveDecimal
    base_currency: str = "CNY"
    execution_mode: BacktestExecutionMode = BacktestExecutionMode.NEXT_BAR_CLOSE
    seed: StrictInt = 0

    @field_validator("base_currency")
    @classmethod
    def validate_currency(cls, value: str) -> str:
        normalized = value.strip().upper()
        if len(normalized) != 3 or not normalized.isalpha():
            raise ValueError("base_currency must be a three-letter alphabetic code")
        return normalized

    def to_config(
        self,
        split: ResearchTimeSplit,
        *,
        execution_costs: ExecutionCostConfig | None = None,
    ) -> BacktestConfig:
        return self.to_range(
            start=split.start,
            end=split.end,
            execution_costs=execution_costs,
        )

    def to_range(
        self,
        *,
        start: datetime,
        end: datetime,
        execution_costs: ExecutionCostConfig | None = None,
    ) -> BacktestConfig:
        """Build a config whose only varying inputs are evaluation boundaries."""
        return BacktestConfig(
            start=start,
            end=end,
            timeframe=self.timeframe,
            adjustment=self.adjustment,
            initial_cash=self.initial_cash,
            base_currency=self.base_currency,
            execution_mode=self.execution_mode,
            seed=self.seed,
            execution_costs=execution_costs or ExecutionCostConfig.zero(),
        )


class ResearchSplitConfig(DomainModel):
    """Separate visible warmup scope from the measured evaluation interval."""

    split_type: ResearchSplitType
    warmup_start: UtcDateTime
    evaluation_start: UtcDateTime
    evaluation_end: UtcDateTime

    @model_validator(mode="after")
    def validate_boundaries(self) -> Self:
        if self.warmup_start > self.evaluation_start:
            raise ValueError("Warmup must not start after evaluation")
        if self.evaluation_start >= self.evaluation_end:
            raise ValueError("Evaluation start must be earlier than end")
        return self


class SplitSnapshotReference(DomainModel):
    """Research-layer parent provenance for one immutable child Snapshot."""

    split_type: ResearchSplitType
    snapshot_id: UUID
    snapshot_hash: Sha256Hex
    parent_snapshot_id: UUID
    parent_snapshot_hash: Sha256Hex
    config: ResearchSplitConfig

    @model_validator(mode="after")
    def validate_split(self) -> Self:
        if self.split_type is not self.config.split_type:
            raise ValueError("Split Snapshot type and config differ")
        if self.snapshot_id == self.parent_snapshot_id:
            raise ValueError("Child Snapshot must have its own identity")
        return self


class ResearchValidationExperiment(DomainModel):
    """One fixed governed strategy evaluated sequentially on all three splits."""

    experiment_id: UUID = Field(default_factory=uuid4)
    dataset_plan: ResearchDatasetPlan
    strategy_version_id: UUID
    benchmark_version_id: UUID
    backtest_settings: ResearchBacktestSettings
    hypothesis: NonEmptyStr
    created_at: UtcDateTime = Field(default_factory=utc_now)
    created_by: NonEmptyStr
    parent_experiment_id: UUID | None = None

    @model_validator(mode="after")
    def validate_versions(self) -> Self:
        if self.strategy_version_id == self.benchmark_version_id:
            raise ValueError("Research and benchmark versions must be distinct")
        if self.parent_experiment_id == self.experiment_id:
            raise ValueError("Experiment cannot be its own parent")
        return self


class ResearchSplitRun(DomainModel):
    """Complete split-specific run and runtime provenance."""

    split_type: ResearchSplitType
    snapshot_id: UUID
    snapshot_hash: Sha256Hex
    parent_snapshot_id: UUID
    parent_snapshot_hash: Sha256Hex
    warmup_start: UtcDateTime
    evaluation_start: UtcDateTime
    evaluation_end: UtcDateTime
    strategy_run_id: UUID
    benchmark_run_id: UUID
    strategy_version_id: UUID
    benchmark_version_id: UUID
    strategy_runtime_id: StrategyCode
    benchmark_runtime_id: StrategyCode
    strategy_runtime_version: SemanticVersion
    benchmark_runtime_version: SemanticVersion
    strategy_parameter_hash: Sha256Hex
    benchmark_parameter_hash: Sha256Hex
    strategy_input_hash: Sha256Hex
    benchmark_input_hash: Sha256Hex
    strategy_result_hash: Sha256Hex
    benchmark_result_hash: Sha256Hex
    strategy_metrics_hash: Sha256Hex
    benchmark_metrics_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_boundaries_and_runs(self) -> Self:
        if self.warmup_start > self.evaluation_start:
            raise ValueError("Split warmup starts after evaluation")
        if self.evaluation_start >= self.evaluation_end:
            raise ValueError("Split evaluation range is empty")
        if self.strategy_run_id == self.benchmark_run_id:
            raise ValueError("Strategy and benchmark runs must be distinct")
        if self.snapshot_id == self.parent_snapshot_id:
            raise ValueError("Split run must use a child Snapshot")
        return self


class SplitResearchResult(DomainModel):
    """Metrics and factual comparison for one split."""

    split_type: ResearchSplitType
    run: ResearchSplitRun
    strategy_metrics: BacktestMetrics
    benchmark_metrics: BacktestMetrics
    comparison: ResearchComparison

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if self.split_type is not self.run.split_type:
            raise ValueError("Split result and run types differ")
        if self.strategy_metrics.run_id != self.run.strategy_run_id:
            raise ValueError("Strategy metrics belong to another run")
        if self.benchmark_metrics.run_id != self.run.benchmark_run_id:
            raise ValueError("Benchmark metrics belong to another run")
        return self


class ResearchRobustnessSummary(DomainModel):
    """Across-split deltas only, without scores or quality labels."""

    development_total_return_delta: Decimal | None
    validation_total_return_delta: Decimal | None
    oos_total_return_delta: Decimal | None
    development_max_drawdown_delta: Decimal | None
    validation_max_drawdown_delta: Decimal | None
    oos_max_drawdown_delta: Decimal | None
    development_sharpe_delta: Decimal | None
    validation_sharpe_delta: Decimal | None
    oos_sharpe_delta: Decimal | None


class ResearchValidationResult(DomainModel):
    """Deterministic full DEV/Validation/OOS result in fixed order."""

    experiment_id: UUID
    base_snapshot_id: UUID
    base_snapshot_hash: Sha256Hex
    plan_hash: Sha256Hex
    development: SplitResearchResult
    validation: SplitResearchResult
    out_of_sample: SplitResearchResult
    robustness_summary: ResearchRobustnessSummary
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    created_at: UtcDateTime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_protocol(self) -> Self:
        results = self.ordered_results
        expected = (
            ResearchSplitType.DEVELOPMENT,
            ResearchSplitType.VALIDATION,
            ResearchSplitType.OUT_OF_SAMPLE,
        )
        if tuple(item.split_type for item in results) != expected:
            raise ValueError("Validation results are not in protocol order")
        strategy_provenance = {
            (
                item.run.strategy_version_id,
                item.run.strategy_runtime_id,
                item.run.strategy_runtime_version,
                item.run.strategy_parameter_hash,
            )
            for item in results
        }
        benchmark_provenance = {
            (
                item.run.benchmark_version_id,
                item.run.benchmark_runtime_id,
                item.run.benchmark_runtime_version,
                item.run.benchmark_parameter_hash,
            )
            for item in results
        }
        if len(strategy_provenance) != 1 or len(benchmark_provenance) != 1:
            raise ValueError("Runtime provenance changed between research splits")
        if any(
            item.run.parent_snapshot_id != self.base_snapshot_id
            or item.run.parent_snapshot_hash != self.base_snapshot_hash
            for item in results
        ):
            raise ValueError("Split result Base Snapshot provenance differs")
        if len({item.run.snapshot_id for item in results}) != 3:
            raise ValueError("Each research split requires a distinct child Snapshot")
        run_ids = {
            run_id
            for item in results
            for run_id in (item.run.strategy_run_id, item.run.benchmark_run_id)
        }
        if len(run_ids) != 6:
            raise ValueError("A completed validation result requires six distinct runs")
        expected_robustness = ResearchRobustnessSummary(
            development_total_return_delta=(
                self.development.comparison.total_return.delta
            ),
            validation_total_return_delta=(
                self.validation.comparison.total_return.delta
            ),
            oos_total_return_delta=(
                self.out_of_sample.comparison.total_return.delta
            ),
            development_max_drawdown_delta=(
                self.development.comparison.max_drawdown.delta
            ),
            validation_max_drawdown_delta=(
                self.validation.comparison.max_drawdown.delta
            ),
            oos_max_drawdown_delta=(
                self.out_of_sample.comparison.max_drawdown.delta
            ),
            development_sharpe_delta=(
                self.development.comparison.sharpe_ratio.delta
            ),
            validation_sharpe_delta=(
                self.validation.comparison.sharpe_ratio.delta
            ),
            oos_sharpe_delta=self.out_of_sample.comparison.sharpe_ratio.delta,
        )
        if self.robustness_summary != expected_robustness:
            raise ValueError("Research robustness summary is inconsistent")
        from quantos.research.validation_hashing import (
            compute_validation_result_hash,
        )

        if self.result_hash != compute_validation_result_hash(results):
            raise ValueError("Research validation result hash is inconsistent")
        return self

    @property
    def ordered_results(self) -> tuple[SplitResearchResult, ...]:
        return (self.development, self.validation, self.out_of_sample)
