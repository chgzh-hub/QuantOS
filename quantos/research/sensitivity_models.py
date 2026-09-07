"""Immutable three-point one-parameter sensitivity research contracts."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID, uuid4

from pydantic import Field, StrictInt, model_validator

from quantos.backtest import BacktestMetrics
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import GitCommitHex, SemanticVersion, Sha256Hex
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.cost_stress_models import ExecutionCostFacts, ResearchCostScenario
from quantos.research.models import ResearchComparison
from quantos.research.validation_models import ResearchBacktestSettings
from quantos.research.walk_forward_models import WalkForwardPlan, WalkForwardWindow

PARAMETER_SENSITIVITY_VERSION: Literal[1] = 1


class SensitivityParameter(StrEnum):
    """The only behavior parameter authorized for M1-05."""

    SMA_PERIOD = "sma_period"


class PerturbationRole(StrEnum):
    """Fixed semantic order; these roles never represent a ranking."""

    LOWER = "lower"
    BASELINE = "baseline"
    UPPER = "upper"


class ParameterPerturbation(DomainModel):
    """One predeclared integer point in a local three-point neighborhood."""

    perturbation_id: UUID = Field(default_factory=uuid4)
    label: NonEmptyStr
    parameter_name: SensitivityParameter
    role: PerturbationRole
    value: StrictInt = Field(gt=1)
    ordinal: StrictInt = Field(ge=1)


class SensitivityStrategyReference(DomainModel):
    """Declared governed identity for one perturbation before execution."""

    role: PerturbationRole
    strategy_version_id: UUID
    strategy_spec_hash: Sha256Hex
    runtime_parameter_hash: Sha256Hex


def compute_parameter_sensitivity_plan_hash(
    *,
    parameter_name: SensitivityParameter,
    perturbations: tuple[ParameterPerturbation, ...],
    strategy_references: tuple[SensitivityStrategyReference, ...],
    walk_forward_plan_hash: str,
    cost_scenario_hash: str,
    semantics_version: Literal[1],
) -> str:
    """Hash the immutable research neighborhood without descriptive identities."""
    payload = {
        "cost_scenario_hash": cost_scenario_hash,
        "parameter_name": parameter_name.value,
        "perturbations": [
            {
                "ordinal": item.ordinal,
                "role": item.role.value,
                "value": item.value,
            }
            for item in perturbations
        ],
        "semantics_version": semantics_version,
        "strategy_references": [
            {
                "role": item.role.value,
                "runtime_parameter_hash": item.runtime_parameter_hash,
                "strategy_spec_hash": item.strategy_spec_hash,
            }
            for item in strategy_references
        ],
        "walk_forward_plan_hash": walk_forward_plan_hash,
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


class ParameterSensitivityPlan(DomainModel):
    """Frozen LOWER/BASELINE/UPPER neighborhood over one Walk-Forward plan."""

    plan_id: UUID = Field(default_factory=uuid4)
    name: NonEmptyStr
    created_at: UtcDateTime = Field(default_factory=utc_now)
    created_by: NonEmptyStr
    parameter_name: SensitivityParameter = SensitivityParameter.SMA_PERIOD
    perturbations: tuple[ParameterPerturbation, ...] = Field(min_length=3, max_length=3)
    strategy_references: tuple[SensitivityStrategyReference, ...] = Field(
        min_length=3, max_length=3
    )
    benchmark_version_id: UUID
    base_strategy_id: UUID
    base_strategy_version_id: UUID
    walk_forward_plan: WalkForwardPlan
    cost_scenario: ResearchCostScenario
    semantics_version: Literal[1] = PARAMETER_SENSITIVITY_VERSION
    plan_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        name: str,
        created_by: str,
        perturbations: tuple[ParameterPerturbation, ...],
        strategy_references: tuple[SensitivityStrategyReference, ...],
        benchmark_version_id: UUID,
        base_strategy_id: UUID,
        base_strategy_version_id: UUID,
        walk_forward_plan: WalkForwardPlan,
        cost_scenario: ResearchCostScenario,
    ) -> ParameterSensitivityPlan:
        return cls(
            name=name,
            created_by=created_by,
            perturbations=perturbations,
            strategy_references=strategy_references,
            benchmark_version_id=benchmark_version_id,
            base_strategy_id=base_strategy_id,
            base_strategy_version_id=base_strategy_version_id,
            walk_forward_plan=walk_forward_plan,
            cost_scenario=cost_scenario,
            plan_hash=compute_parameter_sensitivity_plan_hash(
                parameter_name=SensitivityParameter.SMA_PERIOD,
                perturbations=perturbations,
                strategy_references=strategy_references,
                walk_forward_plan_hash=walk_forward_plan.plan_hash,
                cost_scenario_hash=cost_scenario.scenario_hash,
                semantics_version=PARAMETER_SENSITIVITY_VERSION,
            ),
        )

    @model_validator(mode="after")
    def validate_neighborhood(self) -> Self:
        roles = tuple(item.role for item in self.perturbations)
        expected_roles = (
            PerturbationRole.LOWER,
            PerturbationRole.BASELINE,
            PerturbationRole.UPPER,
        )
        if roles != expected_roles:
            raise ValueError("Perturbations must be LOWER, BASELINE, UPPER")
        if tuple(item.ordinal for item in self.perturbations) != (1, 2, 3):
            raise ValueError("Perturbation ordinals must be 1, 2, 3")
        if any(
            item.parameter_name is not self.parameter_name
            for item in self.perturbations
        ):
            raise ValueError("Every perturbation must target sma_period")
        lower, baseline, upper = (item.value for item in self.perturbations)
        if not lower < baseline < upper:
            raise ValueError("Sensitivity values require lower < baseline < upper")
        if baseline - lower != upper - baseline:
            raise ValueError("Sensitivity neighborhood must be symmetric")
        if len({lower, baseline, upper}) != 3:
            raise ValueError("Sensitivity values must be distinct")
        reference_roles = tuple(item.role for item in self.strategy_references)
        if reference_roles != expected_roles:
            raise ValueError("Strategy references must follow perturbation roles")
        if len({item.strategy_version_id for item in self.strategy_references}) != 3:
            raise ValueError("Each perturbation requires its own StrategyVersion")
        baseline_reference = self.strategy_references[1]
        if baseline_reference.strategy_version_id != self.base_strategy_version_id:
            raise ValueError("Baseline StrategyVersion is inconsistent")
        if self.cost_scenario != self.walk_forward_plan.cost_scenario:
            raise ValueError("Sensitivity and Walk-Forward cost scenarios differ")
        expected_hash = compute_parameter_sensitivity_plan_hash(
            parameter_name=self.parameter_name,
            perturbations=self.perturbations,
            strategy_references=self.strategy_references,
            walk_forward_plan_hash=self.walk_forward_plan.plan_hash,
            cost_scenario_hash=self.cost_scenario.scenario_hash,
            semantics_version=self.semantics_version,
        )
        if self.plan_hash != expected_hash:
            raise ValueError("Parameter sensitivity plan hash is inconsistent")
        return self


class ParameterSensitivityExperiment(DomainModel):
    """One governed OAT neighborhood across fixed temporal windows."""

    experiment_id: UUID = Field(default_factory=uuid4)
    plan: ParameterSensitivityPlan
    walk_forward_plan: WalkForwardPlan
    benchmark_version_id: UUID
    strategy_version_ids: tuple[UUID, UUID, UUID]
    cost_scenario: ResearchCostScenario
    common_backtest_settings: ResearchBacktestSettings
    hypothesis: NonEmptyStr
    created_at: UtcDateTime = Field(default_factory=utc_now)
    created_by: NonEmptyStr

    @model_validator(mode="after")
    def validate_declaration(self) -> Self:
        if self.walk_forward_plan != self.plan.walk_forward_plan:
            raise ValueError("Experiment Walk-Forward plan differs")
        if self.benchmark_version_id != self.plan.benchmark_version_id:
            raise ValueError("Experiment Benchmark differs from its plan")
        expected_versions = tuple(
            item.strategy_version_id for item in self.plan.strategy_references
        )
        if self.strategy_version_ids != expected_versions:
            raise ValueError("Experiment StrategyVersions differ from its plan")
        if self.cost_scenario != self.plan.cost_scenario:
            raise ValueError("Experiment cost scenario differs from its plan")
        if self.common_backtest_settings != self.walk_forward_plan.backtest_settings:
            raise ValueError("Experiment backtest settings differ")
        return self


class SensitivityVariantProvenance(DomainModel):
    """Preflight-verified governance and runtime identity for one role."""

    role: PerturbationRole
    parameter_value: StrictInt = Field(gt=1)
    strategy_id: UUID
    strategy_version_id: UUID
    strategy_spec_hash: Sha256Hex
    runtime_id: str
    runtime_version: SemanticVersion
    runtime_parameter_hash: Sha256Hex
    code_hash: Sha256Hex
    git_commit: GitCommitHex


class ParameterSensitivityProvenance(DomainModel):
    """All three verified perturbation identities in fixed semantic order."""

    parameter_name: SensitivityParameter
    lower_value: StrictInt
    baseline_value: StrictInt
    upper_value: StrictInt
    variants: tuple[
        SensitivityVariantProvenance,
        SensitivityVariantProvenance,
        SensitivityVariantProvenance,
    ]

    @model_validator(mode="after")
    def validate_order(self) -> Self:
        if tuple(item.role for item in self.variants) != (
            PerturbationRole.LOWER,
            PerturbationRole.BASELINE,
            PerturbationRole.UPPER,
        ):
            raise ValueError("Sensitivity provenance role order is invalid")
        if tuple(item.parameter_value for item in self.variants) != (
            self.lower_value,
            self.baseline_value,
            self.upper_value,
        ):
            raise ValueError("Sensitivity provenance values are inconsistent")
        return self


class SensitivityBenchmarkResult(DomainModel):
    """One immutable Benchmark Run reused by all variants in a window."""

    run_id: UUID
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    metrics: BacktestMetrics
    execution_cost_summary: ExecutionCostFacts

    @model_validator(mode="after")
    def validate_run(self) -> Self:
        if self.metrics.run_id != self.run_id:
            raise ValueError("Benchmark metrics belong to another Run")
        return self


class PerturbationResult(DomainModel):
    """One governed strategy outcome compared with the shared Benchmark."""

    role: PerturbationRole
    parameter_value: StrictInt
    strategy_version_id: UUID
    strategy_run_id: UUID
    benchmark_run_id: UUID
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    runtime_id: str
    runtime_version: SemanticVersion
    runtime_parameter_hash: Sha256Hex
    metrics: BacktestMetrics
    comparison_to_benchmark: ResearchComparison
    execution_cost_summary: ExecutionCostFacts

    @model_validator(mode="after")
    def validate_run(self) -> Self:
        if self.metrics.run_id != self.strategy_run_id:
            raise ValueError("Perturbation metrics belong to another Run")
        if self.strategy_run_id == self.benchmark_run_id:
            raise ValueError("Strategy and Benchmark Run IDs must differ")
        return self


class BaselineCenteredDelta(DomainModel):
    """Neighbor minus baseline facts for one window, without interpretation."""

    total_return: Decimal
    max_drawdown: Decimal
    sharpe_ratio: Decimal | None
    turnover: Decimal | None
    execution_cost: Decimal


class SensitivityWindowResult(DomainModel):
    """One shared Benchmark and all three variants in fixed order."""

    window: WalkForwardWindow
    child_snapshot_id: UUID
    child_snapshot_hash: Sha256Hex
    parent_snapshot_id: UUID
    parent_snapshot_hash: Sha256Hex
    benchmark: SensitivityBenchmarkResult
    lower: PerturbationResult
    baseline: PerturbationResult
    upper: PerturbationResult
    lower_vs_baseline: BaselineCenteredDelta
    upper_vs_baseline: BaselineCenteredDelta

    @property
    def ordered_variants(self) -> tuple[PerturbationResult, ...]:
        return (self.lower, self.baseline, self.upper)

    @model_validator(mode="after")
    def validate_window(self) -> Self:
        if tuple(item.role for item in self.ordered_variants) != (
            PerturbationRole.LOWER,
            PerturbationRole.BASELINE,
            PerturbationRole.UPPER,
        ):
            raise ValueError("Window perturbations are not in semantic order")
        if any(
            item.benchmark_run_id != self.benchmark.run_id
            for item in self.ordered_variants
        ):
            raise ValueError("Window variants must share one Benchmark Run")
        if len({item.strategy_run_id for item in self.ordered_variants}) != 3:
            raise ValueError("Window variants require distinct Strategy Runs")
        cost_provenance = {
            self.benchmark.execution_cost_summary.provenance,
            *(item.execution_cost_summary.provenance for item in self.ordered_variants),
        }
        if len(cost_provenance) != 1:
            raise ValueError("Window Runs must use identical cost assumptions")
        if self.child_snapshot_id == self.parent_snapshot_id:
            raise ValueError("Sensitivity Window requires a child Snapshot")
        return self


class ParameterWindowFacts(DomainModel):
    """One variant's raw response in one temporal window."""

    window_ordinal: StrictInt = Field(ge=1)
    total_return: Decimal
    max_drawdown: Decimal
    sharpe_ratio: Decimal | None
    turnover: Decimal | None
    execution_cost: Decimal
    return_delta_to_benchmark: Decimal


class ParameterResponseFacts(DomainModel):
    """All temporal facts for one semantic neighborhood role."""

    role: PerturbationRole
    parameter_value: StrictInt
    windows: tuple[ParameterWindowFacts, ...] = Field(min_length=2)
    total_windows: StrictInt = Field(ge=2)
    positive_return_windows: StrictInt = Field(ge=0)
    strategy_outperformed_benchmark_windows: StrictInt = Field(ge=0)
    strategy_underperformed_benchmark_windows: StrictInt = Field(ge=0)


class ParameterSensitivitySummary(DomainModel):
    """Three ordered response tables and maximum baseline deviations only."""

    lower: ParameterResponseFacts
    baseline: ParameterResponseFacts
    upper: ParameterResponseFacts
    max_abs_return_delta_from_baseline: Decimal
    max_abs_drawdown_delta_from_baseline: Decimal

    @property
    def ordered_responses(self) -> tuple[ParameterResponseFacts, ...]:
        return (self.lower, self.baseline, self.upper)


class ParameterSensitivityResult(DomainModel):
    """Deterministic completed result containing every planned window and role."""

    experiment_id: UUID
    plan_hash: Sha256Hex
    walk_forward_plan_hash: Sha256Hex
    base_snapshot_id: UUID
    base_snapshot_hash: Sha256Hex
    declared_window_count: StrictInt = Field(ge=2)
    provenance: ParameterSensitivityProvenance
    window_results: tuple[SensitivityWindowResult, ...] = Field(min_length=2)
    sensitivity_summary: ParameterSensitivitySummary
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    created_at: UtcDateTime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_completed_result(self) -> Self:
        if len(self.window_results) != self.declared_window_count:
            raise ValueError("Completed result must include every declared window")
        if tuple(item.window.ordinal for item in self.window_results) != tuple(
            range(1, self.declared_window_count + 1)
        ):
            raise ValueError("Sensitivity windows are not in ordinal order")
        run_ids = {
            run_id
            for window in self.window_results
            for run_id in (
                window.benchmark.run_id,
                *(item.strategy_run_id for item in window.ordered_variants),
            )
        }
        if len(run_ids) != self.declared_window_count * 4:
            raise ValueError(
                "Completed sensitivity result requires four Runs per window"
            )
        if any(
            window.parent_snapshot_id != self.base_snapshot_id
            or window.parent_snapshot_hash != self.base_snapshot_hash
            for window in self.window_results
        ):
            raise ValueError("Sensitivity Base Snapshot provenance differs")
        for index, provenance in enumerate(self.provenance.variants):
            variants = tuple(
                window.ordered_variants[index] for window in self.window_results
            )
            if any(
                item.role is not provenance.role
                or item.parameter_value != provenance.parameter_value
                or item.strategy_version_id != provenance.strategy_version_id
                or item.runtime_id != provenance.runtime_id
                or item.runtime_version != provenance.runtime_version
                or item.runtime_parameter_hash != provenance.runtime_parameter_hash
                for item in variants
            ):
                raise ValueError(
                    "Perturbation provenance changed across sensitivity windows"
                )
        from quantos.research.sensitivity_service import build_sensitivity_summary

        if self.sensitivity_summary != build_sensitivity_summary(self.window_results):
            raise ValueError("Sensitivity summary is inconsistent")
        from quantos.research.sensitivity_hashing import compute_sensitivity_result_hash

        if self.result_hash != compute_sensitivity_result_hash(self.window_results):
            raise ValueError("Parameter sensitivity result hash is inconsistent")
        return self
