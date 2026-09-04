"""Immutable contracts for deterministic backtest runs."""

from typing import Self
from uuid import UUID, uuid4

from pydantic import Field, field_validator, model_validator

from quantos.core.enums import (
    AdjustmentType,
    BacktestExecutionMode,
    BacktestRunStatus,
    Timeframe,
)
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import GitCommitHex, Sha256Hex
from quantos.core.time import utc_now
from quantos.core.types import PositiveDecimal, UtcDateTime


class BacktestConfig(DomainModel):
    """Behavioral inputs for the first Bar-close-only backtest loop."""

    start: UtcDateTime
    end: UtcDateTime
    timeframe: Timeframe
    adjustment: AdjustmentType = AdjustmentType.NONE
    initial_cash: PositiveDecimal
    base_currency: str = "CNY"
    execution_mode: BacktestExecutionMode = BacktestExecutionMode.BAR_CLOSE
    seed: int = 0

    @field_validator("base_currency")
    @classmethod
    def validate_currency(cls, value: str) -> str:
        normalized = value.strip().upper()
        if len(normalized) != 3 or not normalized.isalpha():
            raise ValueError("base_currency must be a three-letter alphabetic code")
        return normalized

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.start >= self.end:
            raise ValueError("start must be earlier than end")
        return self


class BacktestDatasetProvenance(DomainModel):
    """Path-free dataset identity safe to expose to strategy runtime code."""

    snapshot_id: UUID
    snapshot_hash: Sha256Hex
    created_at: UtcDateTime
    instrument_fingerprint: Sha256Hex


class BacktestRunInput(DomainModel):
    """Complete reproducible identity for one requested research run."""

    run_id: UUID = Field(default_factory=uuid4)
    strategy_version_id: UUID
    strategy_spec_hash: Sha256Hex
    strategy_code_hash: Sha256Hex
    git_commit: GitCommitHex
    dataset_snapshot_id: UUID
    dataset_snapshot_hash: Sha256Hex
    config: BacktestConfig
    input_hash: Sha256Hex
    created_at: UtcDateTime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_input_hash(self) -> Self:
        from quantos.backtest.hashing import compute_backtest_input_hash

        if self.input_hash != compute_backtest_input_hash(
            strategy_version_id=self.strategy_version_id,
            strategy_spec_hash=self.strategy_spec_hash,
            strategy_code_hash=self.strategy_code_hash,
            git_commit=self.git_commit,
            dataset_snapshot_id=self.dataset_snapshot_id,
            dataset_snapshot_hash=self.dataset_snapshot_hash,
            config=self.config,
        ):
            raise ValueError("input_hash does not match the canonical run inputs")
        return self


class BacktestTraceEntry(DomainModel):
    """Minimal deterministic trace entry without strategy payloads."""

    sequence: int = Field(ge=1)
    timestamp: UtcDateTime
    event_type: str = Field(min_length=1)
    symbol: str = Field(min_length=1)


class BacktestRunResult(DomainModel):
    """Small run summary; no orders, trades, portfolio, or PnL are implied."""

    run_id: UUID
    input_hash: Sha256Hex
    strategy_version_id: UUID
    dataset_snapshot_id: UUID
    status: BacktestRunStatus
    started_at: UtcDateTime
    finished_at: UtcDateTime
    processed_bars: int = Field(ge=0)
    emitted_signals: int = Field(ge=0)
    emitted_order_intents: int = Field(ge=0)
    error_code: str | None = None
    error_message: str | None = None
    result_hash: Sha256Hex | None = None

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if self.finished_at < self.started_at:
            raise ValueError("finished_at must not be earlier than started_at")
        has_error = self.error_code is not None or self.error_message is not None
        if (self.error_code is None) != (self.error_message is None):
            raise ValueError("error_code and error_message must be set together")
        if self.status is BacktestRunStatus.SUCCEEDED:
            if has_error or self.result_hash is None:
                raise ValueError("successful runs require result_hash and no error")
        elif self.result_hash is not None:
            raise ValueError("only successful runs may have result_hash")
        return self
