"""Immutable contracts for backtest equity, analytics, and persisted results."""

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID, uuid4

from pydantic import Field, field_validator, model_validator

from quantos.backtest.costs import (
    ZERO_EXECUTION_COST_HASH,
    CommissionModelType,
    ExecutionCostConfig,
    ExecutionCostProvenance,
    SlippageModelType,
)
from quantos.core.enums import BacktestRunStatus, CorporateActionType
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import (
    GitCommitHex,
    SemanticVersion,
    Sha256Hex,
    StrategyCode,
)
from quantos.core.time import utc_now
from quantos.core.types import (
    NonEmptyStr,
    NonNegativeDecimal,
    PositiveDecimal,
    UtcDateTime,
)

ANALYTICS_VERSION = 1
EQUITY_CURVE_SCHEMA_VERSION = 1


class BacktestArtifactType(StrEnum):
    """Small supported artifact registry."""

    EQUITY_CURVE = "equity_curve"
    RESULT_SUMMARY = "result_summary"


class BacktestReproducibilityStatus(StrEnum):
    """Comparison outcomes for two persisted research runs."""

    SAME_INPUT_SAME_RESULT = "same_input_same_result"
    SAME_INPUT_DIFFERENT_RESULT = "same_input_different_result"
    DIFFERENT_INPUT = "different_input"


class EquityPoint(DomainModel):
    """One exact end-of-global-timestamp portfolio mark."""

    timestamp: UtcDateTime
    cash: NonNegativeDecimal
    market_value: NonNegativeDecimal
    equity: NonNegativeDecimal
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    dividend_income: NonNegativeDecimal = Decimal("0")

    @model_validator(mode="after")
    def validate_accounting(self) -> Self:
        if self.equity != self.cash + self.market_value:
            raise ValueError("equity must equal cash plus market_value")
        return self


class EquityCurve(DomainModel):
    """Frozen actual-market-timestamp curve; initial equity is a separate basis."""

    run_id: UUID
    points: tuple[EquityPoint, ...] = Field(min_length=1)
    initial_equity: PositiveDecimal
    final_equity: NonNegativeDecimal
    start: UtcDateTime
    end: UtcDateTime

    @model_validator(mode="after")
    def validate_curve(self) -> Self:
        timestamps = tuple(point.timestamp for point in self.points)
        if any(right <= left for left, right in zip(timestamps, timestamps[1:])):
            raise ValueError("EquityPoint timestamps must be strictly increasing")
        if self.start != timestamps[0] or self.end != timestamps[-1]:
            raise ValueError("EquityCurve boundaries must match its points")
        if self.final_equity != self.points[-1].equity:
            raise ValueError("final_equity must match the last EquityPoint")
        return self


class DailyEquityPoint(DomainModel):
    """Last observed equity for one explicit Snapshot trading date."""

    trading_date: date
    timestamp: UtcDateTime
    equity: NonNegativeDecimal


class CorporateActionAppliedEvent(DomainModel):
    """Immutable before/after accounting evidence for one frozen action."""

    sequence: int = Field(ge=1)
    action_id: UUID
    action_type: CorporateActionType
    instrument_id: UUID
    symbol: NonEmptyStr
    exchange: NonEmptyStr
    effective_date: date
    effective_timestamp: UtcDateTime
    quantity_before: NonNegativeDecimal
    quantity_after: NonNegativeDecimal
    average_cost_before: NonNegativeDecimal | None = None
    average_cost_after: NonNegativeDecimal | None = None
    cash_before: NonNegativeDecimal
    cash_after: NonNegativeDecimal
    cash_amount_per_share: PositiveDecimal | None = None
    split_factor: PositiveDecimal | None = None
    dividend_income: NonNegativeDecimal = Decimal("0")
    source_action_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_action_effect(self) -> Self:
        no_position = self.quantity_before == Decimal("0")
        if no_position != (self.average_cost_before is None):
            raise ValueError("Before quantity and average cost are inconsistent")
        if (self.quantity_after == Decimal("0")) != (self.average_cost_after is None):
            raise ValueError("After quantity and average cost are inconsistent")
        if self.action_type is CorporateActionType.CASH_DIVIDEND:
            if self.cash_amount_per_share is None or self.split_factor is not None:
                raise ValueError("Cash-dividend event fields are inconsistent")
            if self.quantity_after != self.quantity_before:
                raise ValueError("Cash dividend must not change quantity")
            if self.average_cost_after != self.average_cost_before:
                raise ValueError("Cash dividend must not change average cost")
            if self.cash_after - self.cash_before != self.dividend_income:
                raise ValueError("Dividend cash movement is inconsistent")
        elif self.action_type in {
            CorporateActionType.SPLIT,
            CorporateActionType.REVERSE_SPLIT,
        }:
            if self.split_factor is None or self.cash_amount_per_share is not None:
                raise ValueError("Split event fields are inconsistent")
            if self.cash_after != self.cash_before or self.dividend_income != Decimal(
                "0"
            ):
                raise ValueError("Split must not change cash or dividend income")
            if self.quantity_after != self.quantity_before * self.split_factor:
                raise ValueError("Split quantity transformation is inconsistent")
            if not no_position:
                assert self.average_cost_before is not None
                if self.average_cost_after != (
                    self.average_cost_before / self.split_factor
                ):
                    raise ValueError(
                        "Split average-cost transformation is inconsistent"
                    )
        else:
            raise ValueError("Unsupported Corporate Action event type")
        return self


class RealizedPnLEvent(DomainModel):
    """Deterministic realized PnL produced only by a simulated SELL Trade."""

    sequence: int = Field(ge=1)
    trade_id: UUID
    symbol: NonEmptyStr
    timestamp: UtcDateTime
    realized_pnl: Decimal


class BacktestMetrics(DomainModel):
    """Versioned analytics interpretation kept separate from execution identity."""

    run_id: UUID
    analytics_version: int = ANALYTICS_VERSION
    total_return: Decimal
    annualized_return: Decimal | None
    max_drawdown: Decimal
    annualized_volatility: NonNegativeDecimal | None
    sharpe_ratio: Decimal | None
    trades_count: int = Field(ge=0)
    closed_trade_events: int = Field(ge=0)
    winning_trades: int = Field(ge=0)
    losing_trades: int = Field(ge=0)
    breakeven_trades: int = Field(ge=0)
    win_rate: NonNegativeDecimal | None
    turnover: NonNegativeDecimal | None
    start_equity: PositiveDecimal
    end_equity: NonNegativeDecimal
    annualized_return_reason: str | None = None
    volatility_reason: str | None = None
    sharpe_reason: str | None = None
    metrics_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_counts_and_reasons(self) -> Self:
        if self.analytics_version != ANALYTICS_VERSION:
            raise ValueError("Unsupported analytics_version")
        if self.closed_trade_events != (
            self.winning_trades + self.losing_trades + self.breakeven_trades
        ):
            raise ValueError("Closed trade event counts are inconsistent")
        if self.win_rate is not None and self.win_rate > Decimal("1"):
            raise ValueError("win_rate must not exceed one")
        optional_pairs = (
            (self.annualized_return, self.annualized_return_reason),
            (self.annualized_volatility, self.volatility_reason),
            (self.sharpe_ratio, self.sharpe_reason),
        )
        for value, reason in optional_pairs:
            if (value is None) != (reason is not None):
                raise ValueError("Optional analytics values require exactly one reason")
        return self


class BacktestArtifactMetadata(DomainModel):
    """Database-safe artifact identity using only a relative path."""

    artifact_id: UUID = Field(default_factory=uuid4)
    run_id: UUID
    artifact_type: BacktestArtifactType
    relative_path: NonEmptyStr
    content_hash: Sha256Hex
    schema_version: int = Field(ge=1)
    record_count: int = Field(ge=1)
    created_at: UtcDateTime = Field(default_factory=utc_now)

    @field_validator("relative_path")
    @classmethod
    def validate_relative_path(cls, value: str) -> str:
        if value.startswith("/") or ".." in value.split("/"):
            raise ValueError("Artifact path must be safe and relative")
        expected_prefix = "backtests/"
        if not value.startswith(expected_prefix):
            raise ValueError("Artifact path must be below backtests/")
        return value


class PersistedBacktestRun(DomainModel):
    """Immutable PostgreSQL run metadata with complete research provenance."""

    run_id: UUID
    strategy_id: UUID
    strategy_version: NonEmptyStr
    strategy_version_id: UUID
    strategy_spec_hash: Sha256Hex
    strategy_code_hash: Sha256Hex
    git_commit: GitCommitHex
    input_hash_version: int = Field(default=1, ge=1)
    runtime_id: StrategyCode | None = None
    runtime_version: SemanticVersion | None = None
    runtime_parameter_hash: Sha256Hex | None = None
    execution_cost_version: Literal[1] = 1
    execution_cost_hash: Sha256Hex = ZERO_EXECUTION_COST_HASH
    commission_model: CommissionModelType = CommissionModelType.NONE
    commission_rate: NonNegativeDecimal = Decimal("0")
    slippage_model: SlippageModelType = SlippageModelType.NONE
    slippage_bps: NonNegativeDecimal = Decimal("0")
    dataset_snapshot_id: UUID
    dataset_snapshot_hash: Sha256Hex
    config_hash: Sha256Hex
    input_hash: Sha256Hex
    result_hash: Sha256Hex | None
    status: BacktestRunStatus
    started_at: UtcDateTime
    finished_at: UtcDateTime
    processed_bars: int = Field(ge=0)
    trades_count: int = Field(ge=0)
    total_commission: NonNegativeDecimal = Decimal("0")
    total_slippage_cost: NonNegativeDecimal = Decimal("0")
    total_execution_cost: NonNegativeDecimal = Decimal("0")
    error_code: str | None = None
    safe_error_message: str | None = None
    created_at: UtcDateTime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_terminal_result(self) -> Self:
        config = ExecutionCostConfig.model_validate(
            {
                "model_version": self.execution_cost_version,
                "commission": {
                    "model_type": self.commission_model,
                    "rate": self.commission_rate,
                },
                "slippage": {
                    "model_type": self.slippage_model,
                    "bps": self.slippage_bps,
                },
            }
        )
        provenance = ExecutionCostProvenance.from_config(config)
        if provenance.execution_cost_hash != self.execution_cost_hash:
            raise ValueError("Persisted execution cost hash is inconsistent")
        if self.total_execution_cost != (
            self.total_commission + self.total_slippage_cost
        ):
            raise ValueError("Persisted execution cost summary is inconsistent")
        runtime_values = (
            self.runtime_id,
            self.runtime_version,
            self.runtime_parameter_hash,
        )
        if any(value is None for value in runtime_values) and any(
            value is not None for value in runtime_values
        ):
            raise ValueError("Runtime provenance fields must be set together")
        if self.input_hash_version >= 2 and any(
            value is None for value in runtime_values
        ):
            raise ValueError("Input hash version 2 requires runtime provenance")
        has_error = self.error_code is not None or self.safe_error_message is not None
        if (self.error_code is None) != (self.safe_error_message is None):
            raise ValueError("Run error fields must be set together")
        if self.status is BacktestRunStatus.SUCCEEDED:
            if self.result_hash is None or has_error:
                raise ValueError("Successful persisted runs require a result hash")
        elif self.status is BacktestRunStatus.FAILED:
            if self.result_hash is not None or not has_error:
                raise ValueError("Failed persisted runs require only a safe error")
        else:
            raise ValueError("Only terminal runs may be persisted in M0-19")
        return self


class PersistedBacktestResult(DomainModel):
    """Receipt returned after files and PostgreSQL metadata commit."""

    run_id: UUID
    input_hash: Sha256Hex
    result_hash: Sha256Hex | None
    metrics_hash: Sha256Hex | None
    artifact_ids: tuple[UUID, ...]
    persisted_at: UtcDateTime = Field(default_factory=utc_now)


class BacktestReproducibilityResult(DomainModel):
    """Explicit deterministic comparison without silently accepting divergence."""

    run_a_id: UUID
    run_b_id: UUID
    status: BacktestReproducibilityStatus
    reproducible: bool
