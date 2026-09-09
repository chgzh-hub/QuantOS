"""Immutable contracts for one sealed 2025 strict-holdout execution."""

from __future__ import annotations

import hashlib
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from quantos.core.enums import (
    BacktestExecutionMode,
    CorporateActionAccountingMode,
    PositionSizingMode,
)
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonNegativeDecimal, UnitDecimal, UtcDateTime
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.holdout_dataset_models import (
    BoundHoldoutDataset,
    HoldoutDatasetEligibility,
    HoldoutDatasetQualification,
)
from quantos.research.holdout_models import (
    HOLDOUT_END,
    HOLDOUT_START,
    HoldoutObservationState,
    StrictHoldoutResearchProtocol,
)
from quantos.research.models import ResearchMetricComparison

AUTHORIZATION_VERSION: Literal[1] = 1
EXECUTION_SEAL_VERSION: Literal[1] = 1
HOLDOUT_RESULT_VERSION: Literal[1] = 1
HOLDOUT_OBSERVATION_VERSION: Literal[1] = 1
HOLDOUT_LIFECYCLE_VERSION: Literal[1] = 1


def _sha256(document: object) -> str:
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()


class HoldoutExecutionPurpose(StrEnum):
    STRICT_HOLDOUT_EXECUTION = "strict_holdout_execution"


class HoldoutExecutionRound(StrEnum):
    FORMAL_HOLDOUT_EXECUTION = "formal_holdout_execution"
    DETERMINISTIC_REPLAY = "deterministic_replay"


class HoldoutEvaluationLifecycle(StrEnum):
    FETCHED_NOT_EVALUATED = "fetched_not_evaluated"
    EVALUATION_ATTEMPTED_INCOMPLETE = "evaluation_attempted_incomplete"
    EVALUATED = "evaluated"


class BoundHoldoutExecutionAuthorization(DomainModel):
    """One-purpose authorization that cannot bypass another reserved range."""

    authorization_id: UUID = Field(default_factory=uuid4)
    authorization_version: Literal[1] = AUTHORIZATION_VERSION
    created_at: UtcDateTime
    protocol_hash: Sha256Hex
    bound_dataset_hash: Sha256Hex
    qualification_hash: Sha256Hex
    snapshot_id: UUID
    snapshot_hash: Sha256Hex
    symbol: Literal["SPY"] = "SPY"
    exchange: Literal["ARCX"] = "ARCX"
    evaluation_start: UtcDateTime = HOLDOUT_START
    evaluation_end: UtcDateTime = HOLDOUT_END
    strategy_version_id: UUID
    benchmark_version_id: UUID
    execution_mode: Literal[BacktestExecutionMode.NEXT_BAR_CLOSE]
    execution_cost_hash: Sha256Hex
    position_sizing_mode: Literal[PositionSizingMode.TARGET_PERCENT]
    position_sizing_version: Literal[1]
    purpose: Literal[HoldoutExecutionPurpose.STRICT_HOLDOUT_EXECUTION] = (
        HoldoutExecutionPurpose.STRICT_HOLDOUT_EXECUTION
    )
    authorization_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        protocol: StrictHoldoutResearchProtocol,
        qualification: HoldoutDatasetQualification,
        binding: BoundHoldoutDataset,
        created_at: datetime,
    ) -> BoundHoldoutExecutionAuthorization:
        values: dict[str, object] = {
            "authorization_id": uuid4(),
            "authorization_version": AUTHORIZATION_VERSION,
            "created_at": created_at,
            "protocol_hash": protocol.protocol_hash,
            "bound_dataset_hash": binding.bound_dataset_hash,
            "qualification_hash": qualification.qualification_hash,
            "snapshot_id": binding.snapshot_id,
            "snapshot_hash": binding.snapshot_hash,
            "symbol": protocol.instrument.symbol,
            "exchange": protocol.instrument.exchange,
            "evaluation_start": protocol.evaluation_start,
            "evaluation_end": protocol.evaluation_end,
            "strategy_version_id": protocol.strategy.strategy_version_id,
            "benchmark_version_id": protocol.benchmark.strategy_version_id,
            "execution_mode": protocol.execution_mode,
            "execution_cost_hash": protocol.execution_cost_hash,
            "position_sizing_mode": protocol.position_sizing_mode,
            "position_sizing_version": protocol.position_sizing_version,
            "purpose": HoldoutExecutionPurpose.STRICT_HOLDOUT_EXECUTION,
        }
        provisional = cls.model_construct(
            **cast(Any, values), authorization_hash="0" * 64
        )
        values["authorization_hash"] = compute_authorization_hash(provisional)
        authorization = cls.model_validate(values)
        authorization.require_exact_binding(protocol, qualification, binding)
        return authorization

    @model_validator(mode="after")
    def validate_authorization(self) -> Self:
        if (
            self.evaluation_start != HOLDOUT_START
            or self.evaluation_end != HOLDOUT_END
            or self.strategy_version_id == self.benchmark_version_id
        ):
            raise ValueError("Holdout execution authorization scope changed.")
        if self.authorization_hash != compute_authorization_hash(self):
            raise ValueError("Holdout execution authorization hash is inconsistent.")
        return self

    def require_exact_binding(
        self,
        protocol: StrictHoldoutResearchProtocol,
        qualification: HoldoutDatasetQualification,
        binding: BoundHoldoutDataset,
    ) -> None:
        expected = (
            protocol.protocol_hash,
            binding.bound_dataset_hash,
            qualification.qualification_hash,
            binding.snapshot_id,
            binding.snapshot_hash,
            protocol.instrument.symbol,
            protocol.instrument.exchange,
            protocol.evaluation_start,
            protocol.evaluation_end,
            protocol.strategy.strategy_version_id,
            protocol.benchmark.strategy_version_id,
            protocol.execution_mode,
            protocol.execution_cost_hash,
            protocol.position_sizing_mode,
            protocol.position_sizing_version,
        )
        actual = (
            self.protocol_hash,
            self.bound_dataset_hash,
            self.qualification_hash,
            self.snapshot_id,
            self.snapshot_hash,
            self.symbol,
            self.exchange,
            self.evaluation_start,
            self.evaluation_end,
            self.strategy_version_id,
            self.benchmark_version_id,
            self.execution_mode,
            self.execution_cost_hash,
            self.position_sizing_mode,
            self.position_sizing_version,
        )
        if actual != expected:
            raise ValueError("Authorization does not match the exact frozen binding.")
        if (
            qualification.eligibility
            is not HoldoutDatasetEligibility.ELIGIBLE_FOR_ECONOMIC_BACKTEST_RESEARCH
            or binding.final_state is not HoldoutObservationState.FETCHED_NOT_EVALUATED
        ):
            raise ValueError("Bound Holdout Dataset is not execution-eligible.")


def authorization_document(
    authorization: BoundHoldoutExecutionAuthorization,
) -> dict[str, object]:
    return authorization.model_dump(
        mode="json",
        exclude={"authorization_id", "created_at", "authorization_hash"},
    )


def compute_authorization_hash(
    authorization: BoundHoldoutExecutionAuthorization,
) -> str:
    return _sha256(authorization_document(authorization))


class StrictHoldoutExecutionSeal(DomainModel):
    """Complete deterministic identity frozen before the first formal Bar."""

    seal_version: Literal[1] = EXECUTION_SEAL_VERSION
    sealed_at: UtcDateTime
    authorization_hash: Sha256Hex
    protocol_hash: Sha256Hex
    bound_dataset_hash: Sha256Hex
    qualification_hash: Sha256Hex
    snapshot_hash: Sha256Hex
    strategy_version_id: UUID
    strategy_specification_hash: Sha256Hex
    strategy_code_hash: Sha256Hex
    strategy_runtime_hash: Sha256Hex
    benchmark_version_id: UUID
    benchmark_specification_hash: Sha256Hex
    benchmark_code_hash: Sha256Hex
    benchmark_runtime_hash: Sha256Hex
    execution_cost_hash: Sha256Hex
    position_sizing_mode: Literal[PositionSizingMode.TARGET_PERCENT]
    position_sizing_version: Literal[1]
    corporate_action_accounting: Literal[
        CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
    ]
    corporate_action_accounting_version: Literal[1]
    execution_mode: Literal[BacktestExecutionMode.NEXT_BAR_CLOSE]
    warmup_required: Literal[5]
    evaluation_start: UtcDateTime
    evaluation_end: UtcDateTime
    metrics: tuple[str, ...]
    comparisons: tuple[str, ...]
    seal_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        protocol: StrictHoldoutResearchProtocol,
        qualification: HoldoutDatasetQualification,
        binding: BoundHoldoutDataset,
        authorization: BoundHoldoutExecutionAuthorization,
        sealed_at: datetime,
    ) -> StrictHoldoutExecutionSeal:
        authorization.require_exact_binding(protocol, qualification, binding)
        values: dict[str, object] = {
            "seal_version": EXECUTION_SEAL_VERSION,
            "sealed_at": sealed_at,
            "authorization_hash": authorization.authorization_hash,
            "protocol_hash": protocol.protocol_hash,
            "bound_dataset_hash": binding.bound_dataset_hash,
            "qualification_hash": qualification.qualification_hash,
            "snapshot_hash": binding.snapshot_hash,
            "strategy_version_id": protocol.strategy.strategy_version_id,
            "strategy_specification_hash": (
                protocol.strategy.strategy_specification_hash
            ),
            "strategy_code_hash": protocol.strategy.strategy_code_hash,
            "strategy_runtime_hash": protocol.strategy.runtime_parameter_hash,
            "benchmark_version_id": protocol.benchmark.strategy_version_id,
            "benchmark_specification_hash": (
                protocol.benchmark.strategy_specification_hash
            ),
            "benchmark_code_hash": protocol.benchmark.strategy_code_hash,
            "benchmark_runtime_hash": protocol.benchmark.runtime_parameter_hash,
            "execution_cost_hash": protocol.execution_cost_hash,
            "position_sizing_mode": protocol.position_sizing_mode,
            "position_sizing_version": protocol.position_sizing_version,
            "corporate_action_accounting": protocol.corporate_action_accounting,
            "corporate_action_accounting_version": (
                protocol.corporate_action_accounting_version
            ),
            "execution_mode": protocol.execution_mode,
            "warmup_required": protocol.minimum_history_bars,
            "evaluation_start": protocol.evaluation_start,
            "evaluation_end": protocol.evaluation_end,
            "metrics": protocol.metrics,
            "comparisons": protocol.comparisons,
        }
        provisional = cls.model_construct(**cast(Any, values), seal_hash="0" * 64)
        values["seal_hash"] = compute_execution_seal_hash(provisional)
        return cls.model_validate(values)

    @model_validator(mode="after")
    def validate_seal(self) -> Self:
        if (
            self.evaluation_start != HOLDOUT_START
            or self.evaluation_end != HOLDOUT_END
            or self.seal_hash != compute_execution_seal_hash(self)
        ):
            raise ValueError("Strict Holdout execution seal is inconsistent.")
        return self

    def require_current(
        self,
        protocol: StrictHoldoutResearchProtocol,
        qualification: HoldoutDatasetQualification,
        binding: BoundHoldoutDataset,
        authorization: BoundHoldoutExecutionAuthorization,
    ) -> None:
        expected = StrictHoldoutExecutionSeal.create(
            protocol=protocol,
            qualification=qualification,
            binding=binding,
            authorization=authorization,
            sealed_at=self.sealed_at,
        )
        if expected != self:
            raise ValueError("Execution identities drifted after sealing.")


def execution_seal_document(seal: StrictHoldoutExecutionSeal) -> dict[str, object]:
    return seal.model_dump(mode="json", exclude={"sealed_at", "seal_hash"})


def compute_execution_seal_hash(seal: StrictHoldoutExecutionSeal) -> str:
    return _sha256(execution_seal_document(seal))


class CapitalAllocationFacts(DomainModel):
    initial_allocation_target: UnitDecimal | None
    first_sized_quantity: NonNegativeDecimal | None
    first_execution_notional: NonNegativeDecimal | None
    post_entry_cash: NonNegativeDecimal | None
    deployed_capital_ratio: NonNegativeDecimal | None
    minimum_cash: NonNegativeDecimal
    lot_size: NonNegativeDecimal | None


class StrictHoldoutRunFacts(DomainModel):
    run_id: UUID
    started_at: UtcDateTime
    finished_at: UtcDateTime
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    processed_bars: int = Field(ge=0)
    trades: int = Field(ge=0)
    ending_equity: NonNegativeDecimal
    total_return: Decimal
    annualized_return: Decimal | None
    max_drawdown: Decimal
    annualized_volatility: NonNegativeDecimal | None
    sharpe_ratio: Decimal | None
    turnover: NonNegativeDecimal | None
    total_commission: NonNegativeDecimal
    total_slippage_cost: NonNegativeDecimal
    total_execution_cost: NonNegativeDecimal
    dividend_income: NonNegativeDecimal
    corporate_action_schedule_count: int = Field(ge=0)
    corporate_actions_applied: int = Field(ge=0)
    dividends_applied: int = Field(ge=0)
    splits_applied: int = Field(ge=0)
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    initial_cash: NonNegativeDecimal
    ending_cash: NonNegativeDecimal
    market_value: NonNegativeDecimal
    capital_allocation: CapitalAllocationFacts
    same_bar_safe: Literal[True] = True
    portfolio_conservation: Literal[True] = True

    @model_validator(mode="after")
    def validate_economic_invariants(self) -> Self:
        if self.finished_at < self.started_at:
            raise ValueError("Run finish precedes start.")
        if self.total_execution_cost != (
            self.total_commission + self.total_slippage_cost
        ):
            raise ValueError("Execution costs were not conserved.")
        if self.corporate_actions_applied != (
            self.dividends_applied + self.splits_applied
        ):
            raise ValueError("Corporate Action counts are inconsistent.")
        if self.ending_equity != self.ending_cash + self.market_value:
            raise ValueError("Ending equity components are inconsistent.")
        if self.ending_equity - self.initial_cash != (
            self.realized_pnl + self.unrealized_pnl + self.dividend_income
        ):
            raise ValueError("Portfolio conservation failed.")
        return self


def run_economic_document(facts: StrictHoldoutRunFacts) -> dict[str, object]:
    return facts.model_dump(
        mode="json",
        exclude={"run_id", "started_at", "finished_at"},
    )


class StrictHoldoutComparison(DomainModel):
    total_return: ResearchMetricComparison
    annualized_return: ResearchMetricComparison
    max_drawdown: ResearchMetricComparison
    annualized_volatility: ResearchMetricComparison
    sharpe_ratio: ResearchMetricComparison
    turnover: ResearchMetricComparison
    total_execution_cost: ResearchMetricComparison
    dividend_income: ResearchMetricComparison


def _comparison(
    strategy_value: Decimal | None,
    benchmark_value: Decimal | None,
) -> ResearchMetricComparison:
    return ResearchMetricComparison(
        strategy_value=strategy_value,
        benchmark_value=benchmark_value,
        delta=(
            None
            if strategy_value is None or benchmark_value is None
            else strategy_value - benchmark_value
        ),
    )


def compare_holdout_runs(
    strategy: StrictHoldoutRunFacts,
    benchmark: StrictHoldoutRunFacts,
) -> StrictHoldoutComparison:
    return StrictHoldoutComparison(
        total_return=_comparison(strategy.total_return, benchmark.total_return),
        annualized_return=_comparison(
            strategy.annualized_return, benchmark.annualized_return
        ),
        max_drawdown=_comparison(strategy.max_drawdown, benchmark.max_drawdown),
        annualized_volatility=_comparison(
            strategy.annualized_volatility, benchmark.annualized_volatility
        ),
        sharpe_ratio=_comparison(strategy.sharpe_ratio, benchmark.sharpe_ratio),
        turnover=_comparison(strategy.turnover, benchmark.turnover),
        total_execution_cost=_comparison(
            strategy.total_execution_cost, benchmark.total_execution_cost
        ),
        dividend_income=_comparison(
            strategy.dividend_income, benchmark.dividend_income
        ),
    )


class StrictHoldoutEvaluationResult(DomainModel):
    result_id: UUID = Field(default_factory=uuid4)
    result_version: Literal[1] = HOLDOUT_RESULT_VERSION
    round_type: HoldoutExecutionRound
    created_at: UtcDateTime
    protocol_hash: Sha256Hex
    bound_dataset_hash: Sha256Hex
    snapshot_hash: Sha256Hex
    seal_hash: Sha256Hex
    benchmark: StrictHoldoutRunFacts
    strategy: StrictHoldoutRunFacts
    comparison: StrictHoldoutComparison
    result_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        round_type: HoldoutExecutionRound,
        created_at: datetime,
        seal: StrictHoldoutExecutionSeal,
        benchmark: StrictHoldoutRunFacts,
        strategy: StrictHoldoutRunFacts,
        comparison: StrictHoldoutComparison,
    ) -> StrictHoldoutEvaluationResult:
        values: dict[str, object] = {
            "result_id": uuid4(),
            "result_version": HOLDOUT_RESULT_VERSION,
            "round_type": round_type,
            "created_at": created_at,
            "protocol_hash": seal.protocol_hash,
            "bound_dataset_hash": seal.bound_dataset_hash,
            "snapshot_hash": seal.snapshot_hash,
            "seal_hash": seal.seal_hash,
            "benchmark": benchmark,
            "strategy": strategy,
            "comparison": comparison,
        }
        provisional = cls.model_construct(**cast(Any, values), result_hash="0" * 64)
        values["result_hash"] = compute_holdout_result_hash(provisional)
        return cls.model_validate(values)

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if self.benchmark.run_id == self.strategy.run_id:
            raise ValueError("Benchmark and Strategy Run IDs must differ.")
        if self.result_hash != compute_holdout_result_hash(self):
            raise ValueError("Strict Holdout result hash is inconsistent.")
        return self


def holdout_result_document(
    result: StrictHoldoutEvaluationResult,
) -> dict[str, object]:
    return {
        "result_version": result.result_version,
        "protocol_hash": result.protocol_hash,
        "bound_dataset_hash": result.bound_dataset_hash,
        "snapshot_hash": result.snapshot_hash,
        "seal_hash": result.seal_hash,
        "benchmark": run_economic_document(result.benchmark),
        "strategy": run_economic_document(result.strategy),
        "comparison": result.comparison.model_dump(mode="json"),
    }


def compute_holdout_result_hash(result: StrictHoldoutEvaluationResult) -> str:
    return _sha256(holdout_result_document(result))


class StrictHoldoutObservationRecord(DomainModel):
    observation_id: UUID = Field(default_factory=uuid4)
    observation_version: Literal[1] = HOLDOUT_OBSERVATION_VERSION
    protocol_hash: Sha256Hex
    bound_dataset_hash: Sha256Hex
    seal_hash: Sha256Hex
    evaluation_start: UtcDateTime = HOLDOUT_START
    evaluation_end: UtcDateTime = HOLDOUT_END
    strategy_version_id: UUID
    benchmark_version_id: UUID
    observed_at: UtcDateTime
    result_hash: Sha256Hex
    statement: Literal["2025 has now been evaluated"] = "2025 has now been evaluated"
    observation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        result: StrictHoldoutEvaluationResult,
        seal: StrictHoldoutExecutionSeal,
        observed_at: datetime,
    ) -> StrictHoldoutObservationRecord:
        values: dict[str, object] = {
            "observation_id": uuid4(),
            "observation_version": HOLDOUT_OBSERVATION_VERSION,
            "protocol_hash": result.protocol_hash,
            "bound_dataset_hash": result.bound_dataset_hash,
            "seal_hash": result.seal_hash,
            "evaluation_start": HOLDOUT_START,
            "evaluation_end": HOLDOUT_END,
            "strategy_version_id": seal.strategy_version_id,
            "benchmark_version_id": seal.benchmark_version_id,
            "observed_at": observed_at,
            "result_hash": result.result_hash,
            "statement": "2025 has now been evaluated",
        }
        provisional = cls.model_construct(
            **cast(Any, values), observation_hash="0" * 64
        )
        values["observation_hash"] = compute_observation_hash(provisional)
        return cls.model_validate(values)

    @model_validator(mode="after")
    def validate_observation(self) -> Self:
        if (
            self.evaluation_start != HOLDOUT_START
            or self.evaluation_end != HOLDOUT_END
            or self.observation_hash != compute_observation_hash(self)
        ):
            raise ValueError("Strict Holdout observation is inconsistent.")
        return self


def observation_document(
    observation: StrictHoldoutObservationRecord,
) -> dict[str, object]:
    return observation.model_dump(
        mode="json",
        exclude={"observation_id", "observed_at", "observation_hash"},
    )


def compute_observation_hash(observation: StrictHoldoutObservationRecord) -> str:
    return _sha256(observation_document(observation))


class HoldoutEvaluationAttempt(DomainModel):
    lifecycle_version: Literal[1] = HOLDOUT_LIFECYCLE_VERSION
    authorization_hash: Sha256Hex
    seal_hash: Sha256Hex
    started_at: UtcDateTime
    state: Literal[HoldoutEvaluationLifecycle.EVALUATION_ATTEMPTED_INCOMPLETE] = (
        HoldoutEvaluationLifecycle.EVALUATION_ATTEMPTED_INCOMPLETE
    )
    attempt_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        authorization_hash: str,
        seal_hash: str,
        started_at: datetime,
    ) -> HoldoutEvaluationAttempt:
        values: dict[str, object] = {
            "lifecycle_version": HOLDOUT_LIFECYCLE_VERSION,
            "authorization_hash": authorization_hash,
            "seal_hash": seal_hash,
            "started_at": started_at,
            "state": HoldoutEvaluationLifecycle.EVALUATION_ATTEMPTED_INCOMPLETE,
        }
        provisional = cls.model_construct(**cast(Any, values), attempt_hash="0" * 64)
        values["attempt_hash"] = _sha256(
            provisional.model_dump(mode="json", exclude={"started_at", "attempt_hash"})
        )
        return cls.model_validate(values)

    @model_validator(mode="after")
    def validate_attempt(self) -> Self:
        expected = _sha256(
            self.model_dump(mode="json", exclude={"started_at", "attempt_hash"})
        )
        if self.attempt_hash != expected:
            raise ValueError("Holdout attempt hash is inconsistent.")
        return self


class HoldoutEvaluationCompletion(DomainModel):
    lifecycle_version: Literal[1] = HOLDOUT_LIFECYCLE_VERSION
    attempt_hash: Sha256Hex
    result_hash: Sha256Hex
    observation_hash: Sha256Hex
    completed_at: UtcDateTime
    state: Literal[HoldoutEvaluationLifecycle.EVALUATED] = (
        HoldoutEvaluationLifecycle.EVALUATED
    )
    completion_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        attempt: HoldoutEvaluationAttempt,
        result: StrictHoldoutEvaluationResult,
        observation: StrictHoldoutObservationRecord,
        completed_at: datetime,
    ) -> HoldoutEvaluationCompletion:
        values: dict[str, object] = {
            "lifecycle_version": HOLDOUT_LIFECYCLE_VERSION,
            "attempt_hash": attempt.attempt_hash,
            "result_hash": result.result_hash,
            "observation_hash": observation.observation_hash,
            "completed_at": completed_at,
            "state": HoldoutEvaluationLifecycle.EVALUATED,
        }
        provisional = cls.model_construct(**cast(Any, values), completion_hash="0" * 64)
        values["completion_hash"] = _sha256(
            provisional.model_dump(
                mode="json", exclude={"completed_at", "completion_hash"}
            )
        )
        return cls.model_validate(values)

    @model_validator(mode="after")
    def validate_completion(self) -> Self:
        expected = _sha256(
            self.model_dump(mode="json", exclude={"completed_at", "completion_hash"})
        )
        if self.completion_hash != expected:
            raise ValueError("Holdout completion hash is inconsistent.")
        return self
