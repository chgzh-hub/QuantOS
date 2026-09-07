"""Immutable fixed-parameter walk-forward temporal research contracts."""

from __future__ import annotations

import hashlib
from datetime import datetime
from decimal import Decimal
from typing import Literal, Self
from uuid import UUID, uuid4

from pydantic import Field, StrictInt, model_validator

from quantos.backtest import BacktestMetrics
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import SemanticVersion, Sha256Hex, StrategyCode
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.cost_stress_models import ExecutionCostFacts, ResearchCostScenario
from quantos.research.models import ResearchComparison
from quantos.research.validation_models import ResearchBacktestSettings

WALK_FORWARD_CONTEXT_SEMANTICS_VERSION: Literal[1] = 1


def compute_walk_forward_window_hash(
    *,
    ordinal: int,
    context_start: datetime,
    evaluation_start: datetime,
    evaluation_end: datetime,
    parent_snapshot_hash: str,
) -> str:
    """Hash one declared window without its random identity."""
    payload = {
        "context_start": str(context_start),
        "evaluation_end": str(evaluation_end),
        "evaluation_start": str(evaluation_start),
        "ordinal": ordinal,
        "parent_snapshot_hash": parent_snapshot_hash,
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


class WalkForwardWindow(DomainModel):
    """One explicit context range followed by one evaluation range."""

    window_id: UUID = Field(default_factory=uuid4)
    ordinal: StrictInt = Field(ge=1)
    context_start: UtcDateTime
    evaluation_start: UtcDateTime
    evaluation_end: UtcDateTime
    parent_snapshot_hash: Sha256Hex
    window_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        ordinal: int,
        context_start: datetime,
        evaluation_start: datetime,
        evaluation_end: datetime,
        parent_snapshot_hash: str,
    ) -> WalkForwardWindow:
        return cls(
            ordinal=ordinal,
            context_start=context_start,
            evaluation_start=evaluation_start,
            evaluation_end=evaluation_end,
            parent_snapshot_hash=parent_snapshot_hash,
            window_hash=compute_walk_forward_window_hash(
                ordinal=ordinal,
                context_start=context_start,
                evaluation_start=evaluation_start,
                evaluation_end=evaluation_end,
                parent_snapshot_hash=parent_snapshot_hash,
            ),
        )

    @model_validator(mode="after")
    def validate_window(self) -> Self:
        if not self.context_start < self.evaluation_start < self.evaluation_end:
            raise ValueError(
                "Window requires context_start < evaluation_start < evaluation_end"
            )
        expected = compute_walk_forward_window_hash(
            ordinal=self.ordinal,
            context_start=self.context_start,
            evaluation_start=self.evaluation_start,
            evaluation_end=self.evaluation_end,
            parent_snapshot_hash=self.parent_snapshot_hash,
        )
        if self.window_hash != expected:
            raise ValueError("Walk-forward window hash is inconsistent")
        return self


def compute_walk_forward_plan_hash(
    *,
    base_snapshot_hash: str,
    base_scope_start: datetime,
    base_scope_end: datetime,
    windows: tuple[WalkForwardWindow, ...],
    cost_scenario: ResearchCostScenario,
    backtest_settings: ResearchBacktestSettings,
    context_bars_required: int,
    context_semantics_version: Literal[1],
) -> str:
    """Hash all predeclared behavioral inputs, excluding descriptive metadata."""
    payload = {
        "backtest_settings": backtest_settings.model_dump(mode="json"),
        "base_scope_end": str(base_scope_end),
        "base_scope_start": str(base_scope_start),
        "base_snapshot_hash": base_snapshot_hash,
        "context_bars_required": context_bars_required,
        "context_semantics_version": context_semantics_version,
        "cost_scenario_hash": cost_scenario.scenario_hash,
        "windows": [item.window_hash for item in windows],
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


class WalkForwardPlan(DomainModel):
    """Frozen, continuous chronological windows over one immutable Base Snapshot."""

    plan_id: UUID = Field(default_factory=uuid4)
    name: NonEmptyStr
    created_at: UtcDateTime = Field(default_factory=utc_now)
    created_by: NonEmptyStr
    base_snapshot_id: UUID
    base_snapshot_hash: Sha256Hex
    base_scope_start: UtcDateTime
    base_scope_end: UtcDateTime
    windows: tuple[WalkForwardWindow, ...] = Field(min_length=2)
    cost_scenario: ResearchCostScenario
    backtest_settings: ResearchBacktestSettings
    context_bars_required: StrictInt = Field(ge=0)
    context_semantics_version: Literal[1] = WALK_FORWARD_CONTEXT_SEMANTICS_VERSION
    plan_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        name: str,
        created_by: str,
        base_snapshot_id: UUID,
        base_snapshot_hash: str,
        base_scope_start: datetime,
        base_scope_end: datetime,
        windows: tuple[WalkForwardWindow, ...],
        cost_scenario: ResearchCostScenario,
        backtest_settings: ResearchBacktestSettings,
        context_bars_required: int,
    ) -> WalkForwardPlan:
        return cls(
            name=name,
            created_by=created_by,
            base_snapshot_id=base_snapshot_id,
            base_snapshot_hash=base_snapshot_hash,
            base_scope_start=base_scope_start,
            base_scope_end=base_scope_end,
            windows=windows,
            cost_scenario=cost_scenario,
            backtest_settings=backtest_settings,
            context_bars_required=context_bars_required,
            plan_hash=compute_walk_forward_plan_hash(
                base_snapshot_hash=base_snapshot_hash,
                base_scope_start=base_scope_start,
                base_scope_end=base_scope_end,
                windows=windows,
                cost_scenario=cost_scenario,
                backtest_settings=backtest_settings,
                context_bars_required=context_bars_required,
                context_semantics_version=WALK_FORWARD_CONTEXT_SEMANTICS_VERSION,
            ),
        )

    @model_validator(mode="after")
    def validate_plan(self) -> Self:
        if self.base_scope_start >= self.base_scope_end:
            raise ValueError("Base scope start must be earlier than end")
        if tuple(item.ordinal for item in self.windows) != tuple(
            range(1, len(self.windows) + 1)
        ):
            raise ValueError("Window ordinals must be consecutive from one")
        for index, window in enumerate(self.windows):
            if window.parent_snapshot_hash != self.base_snapshot_hash:
                raise ValueError("Window parent hash differs from the plan Base")
            if (
                window.context_start < self.base_scope_start
                or window.evaluation_end > self.base_scope_end
            ):
                raise ValueError("Window falls outside the declared Base scope")
            if index and self.windows[index - 1].evaluation_end != (
                window.evaluation_start
            ):
                raise ValueError(
                    "Evaluation windows must be chronological and continuous"
                )
        expected = compute_walk_forward_plan_hash(
            base_snapshot_hash=self.base_snapshot_hash,
            base_scope_start=self.base_scope_start,
            base_scope_end=self.base_scope_end,
            windows=self.windows,
            cost_scenario=self.cost_scenario,
            backtest_settings=self.backtest_settings,
            context_bars_required=self.context_bars_required,
            context_semantics_version=self.context_semantics_version,
        )
        if self.plan_hash != expected:
            raise ValueError("Walk-forward plan hash is inconsistent")
        return self


class WalkForwardPlanBuilder:
    """Validate and hash caller-supplied boundaries; never select them from prices."""

    @staticmethod
    def build(
        *,
        name: str,
        created_by: str,
        base_snapshot_id: UUID,
        base_snapshot_hash: str,
        base_scope_start: datetime,
        base_scope_end: datetime,
        windows: tuple[WalkForwardWindow, ...],
        cost_scenario: ResearchCostScenario,
        backtest_settings: ResearchBacktestSettings,
        context_bars_required: int,
    ) -> WalkForwardPlan:
        return WalkForwardPlan.create(
            name=name,
            created_by=created_by,
            base_snapshot_id=base_snapshot_id,
            base_snapshot_hash=base_snapshot_hash,
            base_scope_start=base_scope_start,
            base_scope_end=base_scope_end,
            windows=windows,
            cost_scenario=cost_scenario,
            backtest_settings=backtest_settings,
            context_bars_required=context_bars_required,
        )


class WalkForwardExperiment(DomainModel):
    """One governed fixed-runtime temporal robustness declaration."""

    experiment_id: UUID = Field(default_factory=uuid4)
    plan: WalkForwardPlan
    strategy_version_id: UUID
    benchmark_version_id: UUID
    backtest_settings: ResearchBacktestSettings
    hypothesis: NonEmptyStr
    created_at: UtcDateTime = Field(default_factory=utc_now)
    created_by: NonEmptyStr

    @model_validator(mode="after")
    def validate_experiment(self) -> Self:
        if self.strategy_version_id == self.benchmark_version_id:
            raise ValueError("Research and benchmark versions must be distinct")
        if self.backtest_settings != self.plan.backtest_settings:
            raise ValueError("Experiment settings differ from the frozen plan")
        return self


class WalkForwardWindowResult(DomainModel):
    """Complete factual outcome and provenance for one independent window."""

    window_id: UUID
    ordinal: StrictInt = Field(ge=1)
    window_hash: Sha256Hex
    context_start: UtcDateTime
    evaluation_start: UtcDateTime
    evaluation_end: UtcDateTime
    child_snapshot_id: UUID
    child_snapshot_hash: Sha256Hex
    parent_snapshot_id: UUID
    parent_snapshot_hash: Sha256Hex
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
    strategy_metrics: BacktestMetrics
    benchmark_metrics: BacktestMetrics
    comparison: ResearchComparison
    strategy_cost_summary: ExecutionCostFacts
    benchmark_cost_summary: ExecutionCostFacts

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if self.strategy_run_id == self.benchmark_run_id:
            raise ValueError("Window pair Run IDs must be distinct")
        if self.child_snapshot_id == self.parent_snapshot_id:
            raise ValueError("Window evaluation requires a child Snapshot")
        if self.strategy_metrics.run_id != self.strategy_run_id or (
            self.benchmark_metrics.run_id != self.benchmark_run_id
        ):
            raise ValueError("Window metrics belong to another Run")
        if self.strategy_cost_summary.provenance != (
            self.benchmark_cost_summary.provenance
        ):
            raise ValueError("Window pair cost assumptions differ")
        return self


class TemporalWindowFacts(DomainModel):
    """Selected factual metrics for one window, including negative evidence."""

    ordinal: StrictInt = Field(ge=1)
    window_hash: Sha256Hex
    strategy_total_return: Decimal
    benchmark_total_return: Decimal
    return_delta: Decimal
    strategy_max_drawdown: Decimal
    benchmark_max_drawdown: Decimal
    drawdown_delta: Decimal
    strategy_sharpe: Decimal | None
    benchmark_sharpe: Decimal | None
    sharpe_delta: Decimal | None
    strategy_turnover: Decimal | None
    benchmark_turnover: Decimal | None
    strategy_execution_cost: Decimal
    benchmark_execution_cost: Decimal

    @classmethod
    def from_result(cls, item: WalkForwardWindowResult) -> TemporalWindowFacts:
        comparison = item.comparison
        return cls(
            ordinal=item.ordinal,
            window_hash=item.window_hash,
            strategy_total_return=item.strategy_metrics.total_return,
            benchmark_total_return=item.benchmark_metrics.total_return,
            return_delta=comparison.total_return.delta or Decimal("0"),
            strategy_max_drawdown=item.strategy_metrics.max_drawdown,
            benchmark_max_drawdown=item.benchmark_metrics.max_drawdown,
            drawdown_delta=comparison.max_drawdown.delta or Decimal("0"),
            strategy_sharpe=item.strategy_metrics.sharpe_ratio,
            benchmark_sharpe=item.benchmark_metrics.sharpe_ratio,
            sharpe_delta=comparison.sharpe_ratio.delta,
            strategy_turnover=item.strategy_metrics.turnover,
            benchmark_turnover=item.benchmark_metrics.turnover,
            strategy_execution_cost=(
                item.strategy_cost_summary.total_execution_cost
            ),
            benchmark_execution_cost=(
                item.benchmark_cost_summary.total_execution_cost
            ),
        )


class TemporalRobustnessSummary(DomainModel):
    """All window facts and simple counts; deliberately no score or rank."""

    windows: tuple[TemporalWindowFacts, ...] = Field(min_length=2)
    window_count: StrictInt = Field(ge=2)
    strategy_positive_return_windows: StrictInt = Field(ge=0)
    benchmark_positive_return_windows: StrictInt = Field(ge=0)
    strategy_outperformed_return_windows: StrictInt = Field(ge=0)
    strategy_underperformed_return_windows: StrictInt = Field(ge=0)

    @classmethod
    def from_results(
        cls, results: tuple[WalkForwardWindowResult, ...]
    ) -> TemporalRobustnessSummary:
        facts = tuple(TemporalWindowFacts.from_result(item) for item in results)
        return cls(
            windows=facts,
            window_count=len(facts),
            strategy_positive_return_windows=sum(
                item.strategy_total_return > 0 for item in facts
            ),
            benchmark_positive_return_windows=sum(
                item.benchmark_total_return > 0 for item in facts
            ),
            strategy_outperformed_return_windows=sum(
                item.return_delta > 0 for item in facts
            ),
            strategy_underperformed_return_windows=sum(
                item.return_delta < 0 for item in facts
            ),
        )

    @model_validator(mode="after")
    def validate_counts(self) -> Self:
        expected = self.from_results_facts(self.windows)
        actual = (
            self.window_count,
            self.strategy_positive_return_windows,
            self.benchmark_positive_return_windows,
            self.strategy_outperformed_return_windows,
            self.strategy_underperformed_return_windows,
        )
        if actual != expected:
            raise ValueError("Temporal robustness counts are inconsistent")
        return self

    @staticmethod
    def from_results_facts(
        facts: tuple[TemporalWindowFacts, ...],
    ) -> tuple[int, int, int, int, int]:
        return (
            len(facts),
            sum(item.strategy_total_return > 0 for item in facts),
            sum(item.benchmark_total_return > 0 for item in facts),
            sum(item.return_delta > 0 for item in facts),
            sum(item.return_delta < 0 for item in facts),
        )


class WalkForwardResult(DomainModel):
    """Completed deterministic result for every declared temporal window."""

    experiment_id: UUID
    base_snapshot_id: UUID
    base_snapshot_hash: Sha256Hex
    plan_hash: Sha256Hex
    declared_window_count: StrictInt = Field(ge=2)
    window_results: tuple[WalkForwardWindowResult, ...] = Field(min_length=2)
    temporal_summary: TemporalRobustnessSummary
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    created_at: UtcDateTime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_completed_protocol(self) -> Self:
        if len(self.window_results) != self.declared_window_count:
            raise ValueError(
                "Completed walk-forward result must include every declared window"
            )
        if tuple(item.ordinal for item in self.window_results) != tuple(
            range(1, len(self.window_results) + 1)
        ):
            raise ValueError("Walk-forward results are not in ordinal order")
        if any(
            item.parent_snapshot_id != self.base_snapshot_id
            or item.parent_snapshot_hash != self.base_snapshot_hash
            for item in self.window_results
        ):
            raise ValueError("Window Base Snapshot provenance differs")
        run_ids = {
            run_id
            for item in self.window_results
            for run_id in (item.strategy_run_id, item.benchmark_run_id)
        }
        if len(run_ids) != len(self.window_results) * 2:
            raise ValueError("Every window requires two distinct governed Runs")
        strategy_lock = {
            (
                item.strategy_version_id,
                item.strategy_runtime_id,
                item.strategy_runtime_version,
                item.strategy_parameter_hash,
            )
            for item in self.window_results
        }
        benchmark_lock = {
            (
                item.benchmark_version_id,
                item.benchmark_runtime_id,
                item.benchmark_runtime_version,
                item.benchmark_parameter_hash,
            )
            for item in self.window_results
        }
        cost_lock = {
            item.strategy_cost_summary.provenance.execution_cost_hash
            for item in self.window_results
        }
        if len(strategy_lock) != 1 or len(benchmark_lock) != 1:
            raise ValueError("Runtime provenance changed between windows")
        if len(cost_lock) != 1:
            raise ValueError("Execution cost assumptions changed between windows")
        expected_summary = TemporalRobustnessSummary.from_results(
            self.window_results
        )
        if self.temporal_summary != expected_summary:
            raise ValueError("Temporal robustness summary is inconsistent")
        from quantos.research.walk_forward_hashing import (
            compute_walk_forward_result_hash,
        )

        if self.result_hash != compute_walk_forward_result_hash(self.window_results):
            raise ValueError("Walk-forward result hash is inconsistent")
        return self
