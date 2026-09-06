"""Immutable predeclared transaction-cost stress research contracts."""

from decimal import Decimal
from enum import StrEnum
from typing import Self
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from quantos.backtest import BacktestMetrics, BacktestRunResult
from quantos.backtest.costs import (
    CommissionModelType,
    ExecutionCostConfig,
    ExecutionCostProvenance,
    SlippageModelType,
    execution_cost_document,
)
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import SemanticVersion, Sha256Hex, StrategyCode
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, NonNegativeDecimal, UtcDateTime
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.models import ResearchComparison
from quantos.research.validation_models import (
    ResearchBacktestSettings,
    ResearchDatasetPlan,
    ResearchSplitType,
)


class ResearchCostScenarioType(StrEnum):
    """Fixed labels for engineering assumptions, not market forecasts."""

    ZERO = "zero"
    BASE = "base"
    ADVERSE = "adverse"


def compute_cost_scenario_hash(
    scenario_type: ResearchCostScenarioType,
    config: ExecutionCostConfig,
) -> str:
    import hashlib

    return hashlib.sha256(
        canonical_json_bytes(
            {
                "execution_costs": execution_cost_document(config),
                "scenario_type": scenario_type.value,
            }
        )
    ).hexdigest()


class ResearchCostScenario(DomainModel):
    """One frozen, fully determined cost scenario."""

    scenario_type: ResearchCostScenarioType
    execution_cost_config: ExecutionCostConfig
    scenario_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        scenario_type: ResearchCostScenarioType,
        execution_cost_config: ExecutionCostConfig,
    ) -> "ResearchCostScenario":
        return cls(
            scenario_type=scenario_type,
            execution_cost_config=execution_cost_config,
            scenario_hash=compute_cost_scenario_hash(
                scenario_type, execution_cost_config
            ),
        )

    @model_validator(mode="after")
    def validate_scenario(self) -> Self:
        if self.scenario_hash != compute_cost_scenario_hash(
            self.scenario_type, self.execution_cost_config
        ):
            raise ValueError("Cost scenario hash is inconsistent")
        if (
            self.scenario_type is ResearchCostScenarioType.ZERO
            and self.execution_cost_config != ExecutionCostConfig.zero()
        ):
            raise ValueError("ZERO scenario must use NONE commission and slippage")
        if self.scenario_type is not ResearchCostScenarioType.ZERO and (
            self.execution_cost_config.commission.model_type
            is not CommissionModelType.PROPORTIONAL
            or self.execution_cost_config.slippage.model_type
            is not SlippageModelType.BPS
        ):
            raise ValueError(
                "BASE and ADVERSE require explicit proportional/BPS models"
            )
        return self


class ResearchCostScenarioSet(DomainModel):
    """Exactly ZERO, BASE, ADVERSE, fixed before execution."""

    zero: ResearchCostScenario
    base: ResearchCostScenario
    adverse: ResearchCostScenario

    @model_validator(mode="after")
    def validate_order_and_severity(self) -> Self:
        if tuple(item.scenario_type for item in self.ordered) != (
            ResearchCostScenarioType.ZERO,
            ResearchCostScenarioType.BASE,
            ResearchCostScenarioType.ADVERSE,
        ):
            raise ValueError("Cost scenarios must be exactly ZERO, BASE, ADVERSE")
        base = self.base.execution_cost_config
        adverse = self.adverse.execution_cost_config
        comparisons = (
            adverse.commission.rate >= base.commission.rate,
            adverse.slippage.bps >= base.slippage.bps,
        )
        strict = (
            adverse.commission.rate > base.commission.rate
            or adverse.slippage.bps > base.slippage.bps
        )
        if not all(comparisons) or not strict:
            raise ValueError("ADVERSE costs must be no lower than BASE and one higher")
        return self

    @property
    def ordered(self) -> tuple[ResearchCostScenario, ...]:
        return (self.zero, self.base, self.adverse)


class ResearchCostStressExperiment(DomainModel):
    """One fixed 3 split x 3 scenario x 2 governed-run declaration."""

    experiment_id: UUID = Field(default_factory=uuid4)
    dataset_plan: ResearchDatasetPlan
    strategy_version_id: UUID
    benchmark_version_id: UUID
    backtest_settings: ResearchBacktestSettings
    scenarios: ResearchCostScenarioSet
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


class ExecutionCostFacts(DomainModel):
    """Execution friction facts for one completed run."""

    provenance: ExecutionCostProvenance
    total_commission: NonNegativeDecimal
    total_slippage_cost: NonNegativeDecimal
    total_execution_cost: NonNegativeDecimal

    @classmethod
    def from_result(
        cls, config: ExecutionCostConfig, result: BacktestRunResult
    ) -> "ExecutionCostFacts":
        return cls(
            provenance=ExecutionCostProvenance.from_config(config),
            total_commission=result.total_commission,
            total_slippage_cost=result.total_slippage_cost,
            total_execution_cost=result.total_execution_cost,
        )

    @model_validator(mode="after")
    def validate_total(self) -> Self:
        if self.total_execution_cost != (
            self.total_commission + self.total_slippage_cost
        ):
            raise ValueError("Execution cost facts do not sum")
        return self


class ResearchCostRun(DomainModel):
    """Complete pair provenance for one split and one cost scenario."""

    split_type: ResearchSplitType
    scenario_type: ResearchCostScenarioType
    scenario_hash: Sha256Hex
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
    strategy_costs: ExecutionCostFacts
    benchmark_costs: ExecutionCostFacts

    @model_validator(mode="after")
    def validate_pair(self) -> Self:
        if self.strategy_run_id == self.benchmark_run_id:
            raise ValueError("Strategy and benchmark runs must be distinct")
        if self.snapshot_id == self.parent_snapshot_id:
            raise ValueError("Cost stress must use a child Snapshot")
        if self.warmup_start > self.evaluation_start:
            raise ValueError("Warmup starts after evaluation")
        if self.evaluation_start >= self.evaluation_end:
            raise ValueError("Evaluation range is empty")
        if self.strategy_costs.provenance != self.benchmark_costs.provenance:
            raise ValueError("Benchmark and strategy cost assumptions differ")
        return self


class CostScenarioResult(DomainModel):
    """Metrics and execution-cost facts for one fair pair."""

    scenario_type: ResearchCostScenarioType
    scenario_hash: Sha256Hex
    run: ResearchCostRun
    strategy_metrics: BacktestMetrics
    benchmark_metrics: BacktestMetrics
    comparison: ResearchComparison

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if (
            self.scenario_type is not self.run.scenario_type
            or self.scenario_hash != self.run.scenario_hash
        ):
            raise ValueError("Scenario result identity differs from its run")
        if self.strategy_metrics.run_id != self.run.strategy_run_id:
            raise ValueError("Strategy metrics belong to another run")
        if self.benchmark_metrics.run_id != self.run.benchmark_run_id:
            raise ValueError("Benchmark metrics belong to another run")
        return self


class CostStressSplitResult(DomainModel):
    """Exactly three scenario results for one chronological split."""

    split_type: ResearchSplitType
    zero: CostScenarioResult
    base: CostScenarioResult
    adverse: CostScenarioResult

    @model_validator(mode="after")
    def validate_protocol(self) -> Self:
        if any(item.run.split_type is not self.split_type for item in self.ordered):
            raise ValueError("Cost scenario split types differ")
        if tuple(item.scenario_type for item in self.ordered) != (
            ResearchCostScenarioType.ZERO,
            ResearchCostScenarioType.BASE,
            ResearchCostScenarioType.ADVERSE,
        ):
            raise ValueError("Scenario results are not in fixed order")
        return self

    @property
    def ordered(self) -> tuple[CostScenarioResult, ...]:
        return (self.zero, self.base, self.adverse)


class CostDegradationFacts(DomainModel):
    """Return, equity, and friction deltas without a robustness label."""

    strategy_base_return_delta: Decimal
    strategy_adverse_return_delta: Decimal
    strategy_base_equity_delta: Decimal
    strategy_adverse_equity_delta: Decimal
    strategy_base_execution_cost_delta: Decimal
    strategy_adverse_execution_cost_delta: Decimal
    benchmark_base_return_delta: Decimal
    benchmark_adverse_return_delta: Decimal
    benchmark_base_equity_delta: Decimal
    benchmark_adverse_equity_delta: Decimal
    benchmark_base_execution_cost_delta: Decimal
    benchmark_adverse_execution_cost_delta: Decimal


class ResearchCostRobustnessSummary(DomainModel):
    development: CostDegradationFacts
    validation: CostDegradationFacts
    out_of_sample: CostDegradationFacts


def compute_cost_degradation(split: CostStressSplitResult) -> CostDegradationFacts:
    """Derive factual deltas from one fixed split without interpretation."""
    zero = split.zero
    base = split.base
    adverse = split.adverse
    return CostDegradationFacts(
        strategy_base_return_delta=(
            base.strategy_metrics.total_return - zero.strategy_metrics.total_return
        ),
        strategy_adverse_return_delta=(
            adverse.strategy_metrics.total_return - zero.strategy_metrics.total_return
        ),
        strategy_base_equity_delta=(
            base.strategy_metrics.end_equity - zero.strategy_metrics.end_equity
        ),
        strategy_adverse_equity_delta=(
            adverse.strategy_metrics.end_equity - zero.strategy_metrics.end_equity
        ),
        strategy_base_execution_cost_delta=(
            base.run.strategy_costs.total_execution_cost
            - zero.run.strategy_costs.total_execution_cost
        ),
        strategy_adverse_execution_cost_delta=(
            adverse.run.strategy_costs.total_execution_cost
            - zero.run.strategy_costs.total_execution_cost
        ),
        benchmark_base_return_delta=(
            base.benchmark_metrics.total_return - zero.benchmark_metrics.total_return
        ),
        benchmark_adverse_return_delta=(
            adverse.benchmark_metrics.total_return - zero.benchmark_metrics.total_return
        ),
        benchmark_base_equity_delta=(
            base.benchmark_metrics.end_equity - zero.benchmark_metrics.end_equity
        ),
        benchmark_adverse_equity_delta=(
            adverse.benchmark_metrics.end_equity - zero.benchmark_metrics.end_equity
        ),
        benchmark_base_execution_cost_delta=(
            base.run.benchmark_costs.total_execution_cost
            - zero.run.benchmark_costs.total_execution_cost
        ),
        benchmark_adverse_execution_cost_delta=(
            adverse.run.benchmark_costs.total_execution_cost
            - zero.run.benchmark_costs.total_execution_cost
        ),
    )


class ResearchCostStressResult(DomainModel):
    """Deterministic completed 18-run factual stress result."""

    experiment_id: UUID
    base_snapshot_id: UUID
    base_snapshot_hash: Sha256Hex
    plan_hash: Sha256Hex
    development: CostStressSplitResult
    validation: CostStressSplitResult
    out_of_sample: CostStressSplitResult
    robustness_summary: ResearchCostRobustnessSummary
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    created_at: UtcDateTime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_protocol(self) -> Self:
        if tuple(item.split_type for item in self.ordered_splits) != (
            ResearchSplitType.DEVELOPMENT,
            ResearchSplitType.VALIDATION,
            ResearchSplitType.OUT_OF_SAMPLE,
        ):
            raise ValueError("Cost stress splits are not in protocol order")
        scenarios = tuple(
            item for split in self.ordered_splits for item in split.ordered
        )
        run_ids = {
            run_id
            for item in scenarios
            for run_id in (item.run.benchmark_run_id, item.run.strategy_run_id)
        }
        if len(scenarios) != 9 or len(run_ids) != 18:
            raise ValueError("A completed cost stress result requires 18 distinct runs")
        strategy_provenance = {
            (
                item.run.strategy_version_id,
                item.run.strategy_runtime_id,
                item.run.strategy_runtime_version,
                item.run.strategy_parameter_hash,
            )
            for item in scenarios
        }
        benchmark_provenance = {
            (
                item.run.benchmark_version_id,
                item.run.benchmark_runtime_id,
                item.run.benchmark_runtime_version,
                item.run.benchmark_parameter_hash,
            )
            for item in scenarios
        }
        if len(strategy_provenance) != 1 or len(benchmark_provenance) != 1:
            raise ValueError("Runtime provenance changed during cost stress")
        if any(
            item.run.parent_snapshot_id != self.base_snapshot_id
            or item.run.parent_snapshot_hash != self.base_snapshot_hash
            for item in scenarios
        ):
            raise ValueError("Cost stress Base Snapshot provenance differs")
        expected_summary = ResearchCostRobustnessSummary(
            development=compute_cost_degradation(self.development),
            validation=compute_cost_degradation(self.validation),
            out_of_sample=compute_cost_degradation(self.out_of_sample),
        )
        if self.robustness_summary != expected_summary:
            raise ValueError("Cost robustness summary is inconsistent")
        from quantos.research.cost_stress_hashing import compute_cost_stress_result_hash

        if self.result_hash != compute_cost_stress_result_hash(self.ordered_splits):
            raise ValueError("Cost stress result hash is inconsistent")
        return self

    @property
    def ordered_splits(self) -> tuple[CostStressSplitResult, ...]:
        return (self.development, self.validation, self.out_of_sample)
