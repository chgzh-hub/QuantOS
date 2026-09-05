"""Immutable facts for a fair benchmark-versus-strategy experiment."""

from decimal import Decimal
from enum import StrEnum
from typing import Self
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from quantos.backtest import BacktestConfig, BacktestMetrics
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, UtcDateTime


class ResearchExperimentStatus(StrEnum):
    """Small lifecycle independent from Strategy approval status."""

    PLANNED = "planned"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class ResearchExperiment(DomainModel):
    """One fixed comparison using one Snapshot and one BacktestConfig."""

    experiment_id: UUID = Field(default_factory=uuid4)
    name: NonEmptyStr
    created_at: UtcDateTime = Field(default_factory=utc_now)
    created_by: NonEmptyStr
    strategy_version_id: UUID
    benchmark_strategy_version_id: UUID
    dataset_snapshot_id: UUID
    backtest_config: BacktestConfig
    hypothesis: NonEmptyStr
    status: ResearchExperimentStatus = ResearchExperimentStatus.PLANNED

    @model_validator(mode="after")
    def validate_distinct_versions(self) -> Self:
        if self.strategy_version_id == self.benchmark_strategy_version_id:
            raise ValueError("Research and benchmark versions must be distinct")
        return self


class ResearchMetricComparison(DomainModel):
    """Decimal facts only; no generic better/worse interpretation."""

    strategy_value: Decimal | None
    benchmark_value: Decimal | None
    delta: Decimal | None

    @model_validator(mode="after")
    def validate_delta(self) -> Self:
        if self.strategy_value is None or self.benchmark_value is None:
            if self.delta is not None:
                raise ValueError("Unavailable metric comparisons require null delta")
        elif self.delta != self.strategy_value - self.benchmark_value:
            raise ValueError("Metric delta must equal strategy minus benchmark")
        return self


class ResearchCountComparison(DomainModel):
    """Exact integer comparison for trade count."""

    strategy_value: int = Field(ge=0)
    benchmark_value: int = Field(ge=0)
    delta: int

    @model_validator(mode="after")
    def validate_delta(self) -> Self:
        if self.delta != self.strategy_value - self.benchmark_value:
            raise ValueError("Count delta must equal strategy minus benchmark")
        return self


class ResearchComparison(DomainModel):
    """Side-by-side metrics without an aggregate score."""

    total_return: ResearchMetricComparison
    annualized_return: ResearchMetricComparison
    max_drawdown: ResearchMetricComparison
    annualized_volatility: ResearchMetricComparison
    sharpe_ratio: ResearchMetricComparison
    turnover: ResearchMetricComparison
    trades_count: ResearchCountComparison


class ResearchExperimentResult(DomainModel):
    """Auditable completed result; conclusion remains human-authored."""

    experiment_id: UUID
    status: ResearchExperimentStatus = ResearchExperimentStatus.COMPLETED
    strategy_run_id: UUID
    benchmark_run_id: UUID
    strategy_input_hash: Sha256Hex
    benchmark_input_hash: Sha256Hex
    strategy_result_hash: Sha256Hex
    benchmark_result_hash: Sha256Hex
    strategy_metrics_hash: Sha256Hex
    benchmark_metrics_hash: Sha256Hex
    dataset_snapshot_id: UUID
    dataset_snapshot_hash: Sha256Hex
    strategy_metrics: BacktestMetrics
    benchmark_metrics: BacktestMetrics
    comparison: ResearchComparison
    experiment_input_hash: Sha256Hex
    experiment_result_hash: Sha256Hex
    conclusion: str | None = None
    created_at: UtcDateTime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if self.status is not ResearchExperimentStatus.COMPLETED:
            raise ValueError("A ResearchExperimentResult must be completed")
        if self.strategy_run_id == self.benchmark_run_id:
            raise ValueError("Research and benchmark runs must be distinct")
        if self.strategy_metrics.run_id != self.strategy_run_id:
            raise ValueError("Strategy metrics belong to another run")
        if self.benchmark_metrics.run_id != self.benchmark_run_id:
            raise ValueError("Benchmark metrics belong to another run")
        return self
