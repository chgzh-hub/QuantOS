"""Immutable contracts for strict unseen holdout pre-registration."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from quantos.backtest.corporate_actions import CORPORATE_ACTION_ACCOUNTING_VERSION
from quantos.backtest.costs import (
    ExecutionCostConfig,
    compute_execution_cost_hash,
    execution_cost_document,
)
from quantos.backtest.models import BACKTEST_INPUT_HASH_VERSION
from quantos.backtest.performance_models import ANALYTICS_VERSION
from quantos.backtest.sizing import POSITION_SIZING_VERSION
from quantos.core.enums import (
    AdjustmentType,
    AssetType,
    BacktestExecutionMode,
    CorporateActionAccountingMode,
    PositionSizingMode,
    StrategyStatus,
    Timeframe,
)
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import GitCommitHex, SemanticVersion, Sha256Hex
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, PositiveDecimal, UtcDateTime
from quantos.data.snapshot.hashing import canonical_json_bytes

UTC = timezone.utc
STRICT_HOLDOUT_PROTOCOL_VERSION: Literal[1] = 1
HOLDOUT_RESERVATION_VERSION: Literal[1] = 1
HOLDOUT_ARTIFACT_SCHEMA_VERSION: Literal[1] = 1
HOLDOUT_START = datetime(2025, 1, 1, tzinfo=UTC)
HOLDOUT_END = datetime(2026, 1, 1, tzinfo=UTC)
OBSERVED_2024_START = datetime(2024, 1, 1, tzinfo=UTC)
OBSERVED_2024_END = HOLDOUT_START
STRICT_HOLDOUT_HYPOTHESIS = (
    "在完全相同的 long-only、cash-only、fully-invested capital-allocation、"
    "transaction-cost、corporate-action 和 NEXT_BAR_CLOSE execution assumptions "
    "下，SimpleTrendFilterTargetPercent(sma_period=5, target_percent=1) 在 2025 "
    "SPY/ARCX daily holdout 上与 FullyInvestedBuyAndHold Benchmark 的"
    "风险收益事实表现如何？"
)
STRATEGY_RUNTIME_ID = "simple_trend_filter_target_percent"
BENCHMARK_RUNTIME_ID = "fully_invested_buy_and_hold"
RUNTIME_VERSION = "1.0.0"
HOLDOUT_METRICS = (
    "processed_bars",
    "trades",
    "ending_equity",
    "total_return",
    "annualized_return",
    "max_drawdown",
    "annualized_volatility",
    "sharpe_ratio",
    "turnover",
    "total_execution_cost",
    "dividend_income",
    "corporate_actions_applied",
    "capital_utilization_facts",
)
HOLDOUT_COMPARISONS = (
    "total_return_delta",
    "annualized_return_delta",
    "max_drawdown_delta",
    "annualized_volatility_delta",
    "sharpe_ratio_delta",
    "turnover_delta",
    "total_execution_cost_delta",
    "dividend_income_delta",
)
DATASET_QUALIFICATION_GATES = (
    "authoritative_expected_sessions",
    "received_equals_expected",
    "missing_zero",
    "duplicate_zero",
    "invalid_zero",
    "calendar_integrity",
    "instrument_mapping",
    "raw_none_adjustment",
    "authoritative_corporate_actions",
    "snapshot_determinism",
    "disk_reload",
    "offline_read",
    "supported_corporate_actions_only",
)
INTERPRETATION_CONSTRAINTS = (
    "facts_only_no_return_pass_fail",
    "no_composite_score",
    "no_parameter_retuning",
    "no_automatic_strategy_approval",
    "no_live_eligibility",
    "no_performance_guarantee",
)
REQUIRED_COMPONENTS = (
    "raw_ohlcv",
    "corporate_actions",
    "authoritative_arcx_trading_calendar",
    "instrument_master",
)


class HoldoutObservationState(StrEnum):
    """Data/evaluation lifecycle without implying acquisition or approval."""

    NOT_FETCHED = "not_fetched"
    FETCHED_NOT_EVALUATED = "fetched_not_evaluated"
    EVALUATED = "evaluated"


class HoldoutReservationState(StrEnum):
    """Current immutable reservation fact."""

    RESERVED_UNOBSERVED = "reserved_unobserved"


class HoldoutInstrument(DomainModel):
    symbol: Literal["SPY"] = "SPY"
    exchange: Literal["ARCX"] = "ARCX"
    asset_type: Literal[AssetType.ETF] = AssetType.ETF
    currency: Literal["USD"] = "USD"
    timeframe: Literal[Timeframe.ONE_DAY] = Timeframe.ONE_DAY


class HoldoutObservation(DomainModel):
    instrument: HoldoutInstrument = Field(default_factory=HoldoutInstrument)
    start: UtcDateTime
    end: UtcDateTime
    state: HoldoutObservationState

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.end <= self.start:
            raise ValueError("Holdout observation range must be positive")
        return self


class HoldoutRuntimeLock(DomainModel):
    strategy_version_id: UUID
    strategy_status: Literal[StrategyStatus.TESTING] = StrategyStatus.TESTING
    strategy_specification_hash: Sha256Hex
    strategy_code_hash: Sha256Hex
    git_commit: GitCommitHex
    runtime_id: NonEmptyStr
    runtime_version: SemanticVersion
    runtime_parameter_hash: Sha256Hex
    parameters: tuple[tuple[NonEmptyStr, str | int], ...] = ()


class HoldoutAcquisitionSpecification(DomainModel):
    provider: Literal["tiingo"] = "tiingo"
    instrument: HoldoutInstrument = Field(default_factory=HoldoutInstrument)
    start: UtcDateTime = HOLDOUT_START
    end: UtcDateTime = HOLDOUT_END
    adjustment: Literal[AdjustmentType.NONE] = AdjustmentType.NONE
    required_components: tuple[str, ...] = REQUIRED_COMPONENTS


class StrictHoldoutResearchProtocol(DomainModel):
    """Complete behavior lock created before holdout data acquisition."""

    protocol_id: UUID = Field(default_factory=uuid4)
    protocol_version: Literal[1] = STRICT_HOLDOUT_PROTOCOL_VERSION
    name: NonEmptyStr
    created_at: UtcDateTime = Field(default_factory=utc_now)
    created_by: NonEmptyStr
    hypothesis: NonEmptyStr
    instrument: HoldoutInstrument = Field(default_factory=HoldoutInstrument)
    evaluation_start: UtcDateTime = HOLDOUT_START
    evaluation_end: UtcDateTime = HOLDOUT_END
    minimum_history_bars: Literal[5] = 5
    backtest_input_hash_version: Literal[4] = BACKTEST_INPUT_HASH_VERSION
    analytics_version: Literal[1] = 1
    warmup_source_end: UtcDateTime = HOLDOUT_START
    acquisition: HoldoutAcquisitionSpecification
    strategy: HoldoutRuntimeLock
    benchmark: HoldoutRuntimeLock
    initial_cash: PositiveDecimal
    base_currency: Literal["USD"] = "USD"
    position_sizing_mode: Literal[PositionSizingMode.TARGET_PERCENT] = (
        PositionSizingMode.TARGET_PERCENT
    )
    position_sizing_version: Literal[1] = 1
    execution_mode: Literal[BacktestExecutionMode.NEXT_BAR_CLOSE] = (
        BacktestExecutionMode.NEXT_BAR_CLOSE
    )
    execution_costs: ExecutionCostConfig
    execution_cost_hash: Sha256Hex
    adjustment: Literal[AdjustmentType.NONE] = AdjustmentType.NONE
    corporate_action_accounting: Literal[
        CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
    ] = CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
    corporate_action_accounting_version: Literal[1] = (
        CORPORATE_ACTION_ACCOUNTING_VERSION
    )
    dividend_semantics: tuple[str, ...]
    split_semantics: tuple[str, ...]
    metrics: tuple[str, ...]
    comparisons: tuple[str, ...]
    dataset_qualification_gates: tuple[str, ...]
    required_dataset_eligibility: Literal["eligible_for_economic_backtest_research"] = (
        "eligible_for_economic_backtest_research"
    )
    interpretation_constraints: tuple[str, ...]
    observation_history: tuple[HoldoutObservation, HoldoutObservation]
    protocol_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        name: str,
        created_by: str,
        strategy: HoldoutRuntimeLock,
        benchmark: HoldoutRuntimeLock,
        execution_costs: ExecutionCostConfig,
    ) -> StrictHoldoutResearchProtocol:
        values: dict[str, object] = {
            "protocol_id": uuid4(),
            "protocol_version": STRICT_HOLDOUT_PROTOCOL_VERSION,
            "name": name,
            "created_at": utc_now(),
            "created_by": created_by,
            "hypothesis": STRICT_HOLDOUT_HYPOTHESIS,
            "instrument": HoldoutInstrument(),
            "evaluation_start": HOLDOUT_START,
            "evaluation_end": HOLDOUT_END,
            "minimum_history_bars": 5,
            "backtest_input_hash_version": BACKTEST_INPUT_HASH_VERSION,
            "analytics_version": ANALYTICS_VERSION,
            "warmup_source_end": HOLDOUT_START,
            "acquisition": HoldoutAcquisitionSpecification(),
            "strategy": strategy,
            "benchmark": benchmark,
            "initial_cash": Decimal("10000"),
            "base_currency": "USD",
            "position_sizing_mode": PositionSizingMode.TARGET_PERCENT,
            "position_sizing_version": POSITION_SIZING_VERSION,
            "execution_mode": BacktestExecutionMode.NEXT_BAR_CLOSE,
            "execution_costs": execution_costs,
            "execution_cost_hash": compute_execution_cost_hash(execution_costs),
            "adjustment": AdjustmentType.NONE,
            "corporate_action_accounting": (
                CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
            ),
            "corporate_action_accounting_version": (
                CORPORATE_ACTION_ACCOUNTING_VERSION
            ),
            "dividend_semantics": (
                "gross_dividend",
                "no_withholding_tax",
                "no_drip",
                "no_dividend_fee",
                "separate_from_trade_realized_pnl",
            ),
            "split_semantics": (
                "split_and_reverse_split_accounting",
                "pending_executable_state_fails_closed",
                "fractional_residual_full_liquidation",
            ),
            "metrics": HOLDOUT_METRICS,
            "comparisons": HOLDOUT_COMPARISONS,
            "dataset_qualification_gates": DATASET_QUALIFICATION_GATES,
            "required_dataset_eligibility": ("eligible_for_economic_backtest_research"),
            "interpretation_constraints": INTERPRETATION_CONSTRAINTS,
            "observation_history": (
                HoldoutObservation(
                    start=OBSERVED_2024_START,
                    end=OBSERVED_2024_END,
                    state=HoldoutObservationState.EVALUATED,
                ),
                HoldoutObservation(
                    start=HOLDOUT_START,
                    end=HOLDOUT_END,
                    state=HoldoutObservationState.NOT_FETCHED,
                ),
            ),
        }
        provisional = cls.model_construct(**cast(Any, values), protocol_hash="0" * 64)
        values["protocol_hash"] = compute_strict_holdout_protocol_hash(provisional)
        return cls.model_validate(values)

    @model_validator(mode="after")
    def validate_protocol(self) -> Self:
        if (
            self.evaluation_start != HOLDOUT_START
            or self.evaluation_end != HOLDOUT_END
            or self.warmup_source_end != HOLDOUT_START
            or self.acquisition.start != HOLDOUT_START
            or self.acquisition.end != HOLDOUT_END
        ):
            raise ValueError("Strict holdout range changed")
        if self.analytics_version != ANALYTICS_VERSION:
            raise ValueError("Strict holdout analytics version changed")
        if self.hypothesis != STRICT_HOLDOUT_HYPOTHESIS:
            raise ValueError("Strict holdout hypothesis changed")
        if self.strategy.runtime_id != STRATEGY_RUNTIME_ID or (
            self.strategy.runtime_version != RUNTIME_VERSION
        ):
            raise ValueError("Strict holdout strategy runtime changed")
        if self.strategy.parameters != (
            ("sma_period", 5),
            ("target_percent", "1"),
        ):
            raise ValueError("Strict holdout strategy parameters changed")
        if self.benchmark.runtime_id != BENCHMARK_RUNTIME_ID or (
            self.benchmark.runtime_version != RUNTIME_VERSION
        ):
            raise ValueError("Strict holdout benchmark runtime changed")
        if self.benchmark.parameters:
            raise ValueError("Strict holdout benchmark has unexpected parameters")
        if self.strategy.strategy_version_id == self.benchmark.strategy_version_id:
            raise ValueError("Strategy and Benchmark versions must be distinct")
        if self.initial_cash != Decimal("10000"):
            raise ValueError("Strict holdout initial cash changed")
        if self.execution_cost_hash != compute_execution_cost_hash(
            self.execution_costs
        ):
            raise ValueError("Strict holdout execution cost hash changed")
        if execution_cost_document(self.execution_costs) != {
            "commission_model": "proportional",
            "commission_rate": "0.001",
            "model_version": 1,
            "slippage_bps": "5",
            "slippage_model": "bps",
        }:
            raise ValueError("Strict holdout execution costs changed")
        if self.metrics != HOLDOUT_METRICS:
            raise ValueError("Strict holdout metrics changed")
        if self.comparisons != HOLDOUT_COMPARISONS:
            raise ValueError("Strict holdout comparisons changed")
        if self.dataset_qualification_gates != DATASET_QUALIFICATION_GATES:
            raise ValueError("Strict holdout dataset gates changed")
        if self.interpretation_constraints != INTERPRETATION_CONSTRAINTS:
            raise ValueError("Strict holdout interpretation changed")
        if tuple(item.state for item in self.observation_history) != (
            HoldoutObservationState.EVALUATED,
            HoldoutObservationState.NOT_FETCHED,
        ):
            raise ValueError("Strict holdout observation history changed")
        if self.protocol_hash != compute_strict_holdout_protocol_hash(self):
            raise ValueError("Strict holdout protocol hash is inconsistent")
        return self


def strict_holdout_protocol_document(
    protocol: StrictHoldoutResearchProtocol,
) -> dict[str, object]:
    """Return behavioral identity excluding metadata and future result identities."""
    return protocol.model_dump(
        mode="json",
        exclude={
            "protocol_id",
            "created_at",
            "created_by",
            "name",
            "protocol_hash",
        },
    )


def compute_strict_holdout_protocol_hash(
    protocol: StrictHoldoutResearchProtocol,
) -> str:
    return hashlib.sha256(
        canonical_json_bytes(strict_holdout_protocol_document(protocol))
    ).hexdigest()


class HoldoutReservation(DomainModel):
    reservation_id: UUID = Field(default_factory=uuid4)
    reservation_version: Literal[1] = HOLDOUT_RESERVATION_VERSION
    created_at: UtcDateTime = Field(default_factory=utc_now)
    instrument: HoldoutInstrument = Field(default_factory=HoldoutInstrument)
    start: UtcDateTime = HOLDOUT_START
    end: UtcDateTime = HOLDOUT_END
    purpose: Literal["strict_holdout"] = "strict_holdout"
    state: Literal[HoldoutReservationState.RESERVED_UNOBSERVED] = (
        HoldoutReservationState.RESERVED_UNOBSERVED
    )
    observation_state: Literal[HoldoutObservationState.NOT_FETCHED] = (
        HoldoutObservationState.NOT_FETCHED
    )
    protocol_hash: Sha256Hex
    reservation_hash: Sha256Hex

    @classmethod
    def create(cls, protocol: StrictHoldoutResearchProtocol) -> HoldoutReservation:
        values: dict[str, object] = {
            "reservation_id": uuid4(),
            "reservation_version": HOLDOUT_RESERVATION_VERSION,
            "created_at": utc_now(),
            "instrument": protocol.instrument,
            "start": protocol.evaluation_start,
            "end": protocol.evaluation_end,
            "purpose": "strict_holdout",
            "state": HoldoutReservationState.RESERVED_UNOBSERVED,
            "observation_state": HoldoutObservationState.NOT_FETCHED,
            "protocol_hash": protocol.protocol_hash,
        }
        provisional = cls.model_construct(
            **cast(Any, values), reservation_hash="0" * 64
        )
        values["reservation_hash"] = compute_holdout_reservation_hash(provisional)
        return cls.model_validate(values)

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        if self.start != HOLDOUT_START or self.end != HOLDOUT_END:
            raise ValueError("Holdout reservation range changed")
        if self.reservation_hash != compute_holdout_reservation_hash(self):
            raise ValueError("Holdout reservation hash is inconsistent")
        return self


def compute_holdout_reservation_hash(reservation: HoldoutReservation) -> str:
    document = reservation.model_dump(
        mode="json",
        exclude={"reservation_id", "created_at", "reservation_hash"},
    )
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()


class HoldoutProtocolLockArtifact(DomainModel):
    schema_version: Literal[1] = HOLDOUT_ARTIFACT_SCHEMA_VERSION
    protocol: StrictHoldoutResearchProtocol
    reservation: HoldoutReservation
    artifact_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        protocol: StrictHoldoutResearchProtocol,
        reservation: HoldoutReservation,
    ) -> HoldoutProtocolLockArtifact:
        values: dict[str, object] = {
            "schema_version": HOLDOUT_ARTIFACT_SCHEMA_VERSION,
            "protocol": protocol,
            "reservation": reservation,
        }
        provisional = cls.model_construct(**cast(Any, values), artifact_hash="0" * 64)
        values["artifact_hash"] = compute_holdout_artifact_hash(provisional)
        return cls.model_validate(values)

    @model_validator(mode="after")
    def validate_artifact(self) -> Self:
        if self.reservation.protocol_hash != self.protocol.protocol_hash:
            raise ValueError("Reservation belongs to another protocol")
        if self.artifact_hash != compute_holdout_artifact_hash(self):
            raise ValueError("Holdout lock artifact hash is inconsistent")
        return self


def compute_holdout_artifact_hash(artifact: HoldoutProtocolLockArtifact) -> str:
    document = artifact.model_dump(mode="json", exclude={"artifact_hash"})
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()
