"""Immutable contracts for the first governed real-market OOS experiment."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Literal, Self
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from quantos.backtest import BacktestMetrics, BacktestRunResult
from quantos.backtest.corporate_actions import CORPORATE_ACTION_ACCOUNTING_VERSION
from quantos.backtest.costs import (
    ExecutionCostConfig,
    ExecutionCostProvenance,
    execution_cost_document,
)
from quantos.core.enums import CorporateActionAccountingMode
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import (
    GitCommitHex,
    SemanticVersion,
    Sha256Hex,
    StrategyCode,
)
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, NonNegativeDecimal, UtcDateTime
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.models import ResearchComparison, ResearchMetricComparison
from quantos.research.validation_models import (
    ResearchBacktestSettings,
    ResearchDatasetPlan,
    ResearchSplitType,
)

REAL_MARKET_OOS_PROTOCOL_VERSION: Literal[1] = 1


def _sha256(document: object) -> str:
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()


class GovernedRuntimeLock(DomainModel):
    """Governance and runtime identity fixed before the first measured run."""

    strategy_version_id: UUID
    strategy_spec_hash: Sha256Hex
    strategy_code_hash: Sha256Hex
    git_commit: GitCommitHex
    runtime_id: StrategyCode
    runtime_version: SemanticVersion
    runtime_parameter_hash: Sha256Hex


def compute_real_market_oos_plan_hash(
    *,
    dataset_plan: ResearchDatasetPlan,
    settings: ResearchBacktestSettings,
    strategy: GovernedRuntimeLock,
    benchmark: GovernedRuntimeLock,
    execution_costs: ExecutionCostConfig,
    corporate_action_component_hash: str,
) -> str:
    """Hash every behavioral lock and exclude descriptive/random metadata."""
    return _sha256(
        {
            "protocol_version": REAL_MARKET_OOS_PROTOCOL_VERSION,
            "dataset_plan": {
                "base_snapshot_id": str(dataset_plan.base_snapshot_id),
                "base_snapshot_hash": dataset_plan.base_snapshot_hash,
                "dataset_plan_hash": dataset_plan.plan_hash,
            },
            "settings": settings.model_dump(mode="json"),
            "strategy": strategy.model_dump(mode="json"),
            "benchmark": benchmark.model_dump(mode="json"),
            "execution_costs": execution_cost_document(execution_costs),
            "corporate_action_accounting": {
                "mode": CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS.value,
                "version": CORPORATE_ACTION_ACCOUNTING_VERSION,
                "component_hash": corporate_action_component_hash,
            },
        }
    )


class RealMarketOOSPlan(DomainModel):
    """Complete frozen declaration for one no-retuning chronological study."""

    plan_id: UUID = Field(default_factory=uuid4)
    name: NonEmptyStr
    created_at: UtcDateTime = Field(default_factory=utc_now)
    created_by: NonEmptyStr
    dataset_plan: ResearchDatasetPlan
    settings: ResearchBacktestSettings
    strategy: GovernedRuntimeLock
    benchmark: GovernedRuntimeLock
    execution_costs: ExecutionCostConfig
    corporate_action_accounting: Literal[
        CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
    ] = CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
    corporate_action_accounting_version: Literal[1] = (
        CORPORATE_ACTION_ACCOUNTING_VERSION
    )
    corporate_action_component_hash: Sha256Hex
    protocol_version: Literal[1] = REAL_MARKET_OOS_PROTOCOL_VERSION
    plan_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        name: str,
        created_by: str,
        dataset_plan: ResearchDatasetPlan,
        settings: ResearchBacktestSettings,
        strategy: GovernedRuntimeLock,
        benchmark: GovernedRuntimeLock,
        execution_costs: ExecutionCostConfig,
        corporate_action_component_hash: str,
    ) -> RealMarketOOSPlan:
        return cls(
            name=name,
            created_by=created_by,
            dataset_plan=dataset_plan,
            settings=settings,
            strategy=strategy,
            benchmark=benchmark,
            execution_costs=execution_costs,
            corporate_action_component_hash=corporate_action_component_hash,
            plan_hash=compute_real_market_oos_plan_hash(
                dataset_plan=dataset_plan,
                settings=settings,
                strategy=strategy,
                benchmark=benchmark,
                execution_costs=execution_costs,
                corporate_action_component_hash=corporate_action_component_hash,
            ),
        )

    @model_validator(mode="after")
    def validate_locks(self) -> Self:
        expected = compute_real_market_oos_plan_hash(
            dataset_plan=self.dataset_plan,
            settings=self.settings,
            strategy=self.strategy,
            benchmark=self.benchmark,
            execution_costs=self.execution_costs,
            corporate_action_component_hash=self.corporate_action_component_hash,
        )
        if self.plan_hash != expected:
            raise ValueError("Real-market OOS plan hash is inconsistent")
        if self.strategy.strategy_version_id == self.benchmark.strategy_version_id:
            raise ValueError("Strategy and Benchmark versions must be distinct")
        return self


class OOSRunFacts(DomainModel):
    """Persisted result, metric, cost, and action facts for one governed run."""

    run_id: UUID
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    processed_bars: int = Field(ge=0)
    trades: int = Field(ge=0)
    ending_equity: NonNegativeDecimal
    total_return: Decimal
    annualized_return: Decimal | None
    max_drawdown: Decimal
    annualized_volatility: Decimal | None
    sharpe_ratio: Decimal | None
    turnover: Decimal | None
    total_commission: NonNegativeDecimal
    total_slippage_cost: NonNegativeDecimal
    total_execution_cost: NonNegativeDecimal
    dividend_income: NonNegativeDecimal
    corporate_actions_applied: int = Field(ge=0)
    dividends_applied: int = Field(ge=0)
    splits_applied: int = Field(ge=0)

    @classmethod
    def from_run(
        cls,
        *,
        result: BacktestRunResult,
        metrics: BacktestMetrics,
        input_hash: str,
    ) -> OOSRunFacts:
        if result.result_hash is None:
            raise ValueError("A completed OOS run requires a result hash")
        return cls(
            run_id=result.run_id,
            input_hash=input_hash,
            result_hash=result.result_hash,
            metrics_hash=metrics.metrics_hash,
            processed_bars=result.processed_bars,
            trades=metrics.trades_count,
            ending_equity=metrics.end_equity,
            total_return=metrics.total_return,
            annualized_return=metrics.annualized_return,
            max_drawdown=metrics.max_drawdown,
            annualized_volatility=metrics.annualized_volatility,
            sharpe_ratio=metrics.sharpe_ratio,
            turnover=metrics.turnover,
            total_commission=result.total_commission,
            total_slippage_cost=result.total_slippage_cost,
            total_execution_cost=result.total_execution_cost,
            dividend_income=result.dividend_income,
            corporate_actions_applied=result.corporate_actions_applied,
            dividends_applied=result.dividends_applied,
            splits_applied=result.splits_applied,
        )


class OOSComparison(DomainModel):
    """Factual differences only; deliberately no rank, score, or approval."""

    performance: ResearchComparison
    execution_cost: ResearchMetricComparison
    dividend_income: ResearchMetricComparison


class OOSSplitResult(DomainModel):
    """One fixed split with child provenance and Benchmark-first run facts."""

    split_type: ResearchSplitType
    snapshot_id: UUID
    snapshot_hash: Sha256Hex
    parent_snapshot_id: UUID
    parent_snapshot_hash: Sha256Hex
    warmup_start: UtcDateTime
    evaluation_start: UtcDateTime
    evaluation_end: UtcDateTime
    benchmark: OOSRunFacts
    strategy: OOSRunFacts
    comparison: OOSComparison

    @model_validator(mode="after")
    def validate_pair(self) -> Self:
        if self.benchmark.run_id == self.strategy.run_id:
            raise ValueError("Benchmark and Strategy runs must be distinct")
        if self.snapshot_id == self.parent_snapshot_id:
            raise ValueError("OOS evaluation must use a child Snapshot")
        return self


def compute_oos_seal_hash(
    *, plan_hash: str, base_snapshot_hash: str, child_snapshot_hashes: tuple[str, ...]
) -> str:
    return _sha256(
        {
            "plan_hash": plan_hash,
            "base_snapshot_hash": base_snapshot_hash,
            "child_snapshot_hashes": list(child_snapshot_hashes),
        }
    )


class OOSExecutionSeal(DomainModel):
    """Last fail-closed identity check immediately before OOS execution."""

    plan_hash: Sha256Hex
    base_snapshot_hash: Sha256Hex
    child_snapshot_hashes: tuple[Sha256Hex, Sha256Hex, Sha256Hex]
    verified: Literal[True] = True
    seal_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_seal(self) -> Self:
        expected = compute_oos_seal_hash(
            plan_hash=self.plan_hash,
            base_snapshot_hash=self.base_snapshot_hash,
            child_snapshot_hashes=self.child_snapshot_hashes,
        )
        if self.seal_hash != expected:
            raise ValueError("OOS execution seal hash is inconsistent")
        return self


def compute_real_market_oos_result_hash(
    *,
    plan_hash: str,
    splits: tuple[OOSSplitResult, OOSSplitResult, OOSSplitResult],
    seal_hash: str,
) -> str:
    """Hash reproducible facts while excluding random run/experiment identities."""
    return _sha256(
        {
            "plan_hash": plan_hash,
            "seal_hash": seal_hash,
            "splits": [
                {
                    "split_type": item.split_type.value,
                    "snapshot_hash": item.snapshot_hash,
                    "benchmark": {
                        "input_hash": item.benchmark.input_hash,
                        "result_hash": item.benchmark.result_hash,
                        "metrics_hash": item.benchmark.metrics_hash,
                    },
                    "strategy": {
                        "input_hash": item.strategy.input_hash,
                        "result_hash": item.strategy.result_hash,
                        "metrics_hash": item.strategy.metrics_hash,
                    },
                    "comparison": item.comparison.model_dump(mode="json"),
                    "benchmark_cost": str(item.benchmark.total_execution_cost),
                    "strategy_cost": str(item.strategy.total_execution_cost),
                    "benchmark_dividend": str(item.benchmark.dividend_income),
                    "strategy_dividend": str(item.strategy.dividend_income),
                    "benchmark_actions": item.benchmark.corporate_actions_applied,
                    "strategy_actions": item.strategy.corporate_actions_applied,
                }
                for item in splits
            ],
        }
    )


class RealMarketOOSResult(DomainModel):
    """One completed six-run round in immutable chronological order."""

    experiment_id: UUID = Field(default_factory=uuid4)
    plan_hash: Sha256Hex
    development: OOSSplitResult
    validation: OOSSplitResult
    out_of_sample: OOSSplitResult
    oos_seal: OOSExecutionSeal
    result_hash: Sha256Hex
    created_at: UtcDateTime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if tuple(item.split_type for item in self.ordered_results) != (
            ResearchSplitType.DEVELOPMENT,
            ResearchSplitType.VALIDATION,
            ResearchSplitType.OUT_OF_SAMPLE,
        ):
            raise ValueError("OOS results are not in protocol order")
        run_ids = {
            facts.run_id
            for item in self.ordered_results
            for facts in (item.benchmark, item.strategy)
        }
        if len(run_ids) != 6:
            raise ValueError("A completed OOS round requires six distinct runs")
        expected = compute_real_market_oos_result_hash(
            plan_hash=self.plan_hash,
            splits=self.ordered_results,
            seal_hash=self.oos_seal.seal_hash,
        )
        if self.result_hash != expected:
            raise ValueError("Real-market OOS result hash is inconsistent")
        return self

    @property
    def ordered_results(
        self,
    ) -> tuple[OOSSplitResult, OOSSplitResult, OOSSplitResult]:
        return (self.development, self.validation, self.out_of_sample)


class OOSObservationRecord(DomainModel):
    """Durable fact that the strict 2024 OOS interval has been observed."""

    observation_id: UUID = Field(default_factory=uuid4)
    base_snapshot_id: UUID
    base_snapshot_hash: Sha256Hex
    oos_start: UtcDateTime
    oos_end: UtcDateTime
    strategy_version_id: UUID
    plan_hash: Sha256Hex
    result_hash: Sha256Hex
    statement: Literal["2024 has now been observed"] = "2024 has now been observed"
    observed_at: UtcDateTime = Field(default_factory=utc_now)


def compare_run_facts(
    *,
    performance: ResearchComparison,
    strategy: OOSRunFacts,
    benchmark: OOSRunFacts,
) -> OOSComparison:
    return OOSComparison(
        performance=performance,
        execution_cost=ResearchMetricComparison(
            strategy_value=strategy.total_execution_cost,
            benchmark_value=benchmark.total_execution_cost,
            delta=strategy.total_execution_cost - benchmark.total_execution_cost,
        ),
        dividend_income=ResearchMetricComparison(
            strategy_value=strategy.dividend_income,
            benchmark_value=benchmark.dividend_income,
            delta=strategy.dividend_income - benchmark.dividend_income,
        ),
    )


def execution_cost_provenance(plan: RealMarketOOSPlan) -> ExecutionCostProvenance:
    """Expose the canonical cost lock without duplicating its hash logic."""
    return ExecutionCostProvenance.from_config(plan.execution_costs)
