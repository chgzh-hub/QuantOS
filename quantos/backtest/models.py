"""Immutable contracts for deterministic backtest runs and accounting views."""

from decimal import Decimal
from typing import Literal, Self
from uuid import UUID, uuid4

from pydantic import Field, field_validator, model_validator

from quantos.backtest.corporate_actions import (
    CORPORATE_ACTION_ACCOUNTING_VERSION,
    NO_CORPORATE_ACTION_COMPONENT_HASH,
)
from quantos.backtest.costs import ExecutionCostConfig, SimulatedFill
from quantos.core.enums import (
    AdjustmentType,
    BacktestExecutionMode,
    BacktestRunStatus,
    CorporateActionAccountingMode,
    PositionSide,
    PositionSizingMode,
    Timeframe,
)
from quantos.core.models import Order, Trade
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

BACKTEST_INPUT_HASH_VERSION: Literal[4] = 4


class BacktestInstrumentScope(DomainModel):
    """One explicit instrument boundary for an independent-capital run."""

    symbol: NonEmptyStr
    exchange: NonEmptyStr

    @field_validator("symbol", "exchange")
    @classmethod
    def normalize_identity(cls, value: str) -> str:
        return value.strip().upper()


class BacktestConfig(DomainModel):
    """Behavioral inputs for a next-eligible-Bar-close simulation."""

    start: UtcDateTime
    end: UtcDateTime
    timeframe: Timeframe
    adjustment: AdjustmentType = AdjustmentType.NONE
    initial_cash: PositiveDecimal
    base_currency: str = "CNY"
    execution_mode: BacktestExecutionMode = BacktestExecutionMode.NEXT_BAR_CLOSE
    position_sizing_mode: PositionSizingMode | None = None
    position_sizing_version: Literal[1] | None = None
    corporate_action_accounting: CorporateActionAccountingMode = (
        CorporateActionAccountingMode.NONE
    )
    instrument_scope: BacktestInstrumentScope | None = None
    seed: int = 0
    execution_costs: ExecutionCostConfig = Field(
        default_factory=ExecutionCostConfig.zero
    )

    @field_validator("base_currency")
    @classmethod
    def validate_currency(cls, value: str) -> str:
        normalized = value.strip().upper()
        if len(normalized) != 3 or not normalized.isalpha():
            raise ValueError("base_currency must be a three-letter alphabetic code")
        return normalized

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if (self.position_sizing_mode is None) != (
            self.position_sizing_version is None
        ):
            raise ValueError(
                "position sizing mode and semantics version must be declared together"
            )
        if (
            self.corporate_action_accounting
            is CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
            and self.adjustment is not AdjustmentType.NONE
        ):
            raise ValueError(
                "Explicit Corporate Action accounting requires raw/NONE data"
            )

        if self.start >= self.end:
            raise ValueError("start must be earlier than end")
        return self


class BacktestDatasetProvenance(DomainModel):
    """Path-free dataset identity safe to expose to strategy runtime code."""

    snapshot_id: UUID
    snapshot_hash: Sha256Hex
    created_at: UtcDateTime
    instrument_fingerprint: Sha256Hex


class BacktestPositionSnapshot(DomainModel):
    """Frozen long-only position facts for strategy and result inspection."""

    symbol: NonEmptyStr
    exchange: NonEmptyStr
    quantity: PositiveDecimal
    average_price: NonNegativeDecimal
    market_price: NonNegativeDecimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    position_side: PositionSide = PositionSide.LONG

    @model_validator(mode="after")
    def validate_long_only(self) -> Self:
        if self.position_side is not PositionSide.LONG:
            raise ValueError("Backtest positions must be LONG in M0-18")
        return self


class BacktestPortfolioSnapshot(DomainModel):
    """Immutable single-currency accounting view; zero positions are omitted."""

    timestamp: UtcDateTime | None
    base_currency: str
    initial_cash: PositiveDecimal
    cash: NonNegativeDecimal
    market_value: NonNegativeDecimal
    equity: NonNegativeDecimal
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    dividend_income: NonNegativeDecimal = Decimal("0")
    positions: tuple[BacktestPositionSnapshot, ...] = ()

    @model_validator(mode="after")
    def validate_accounting(self) -> Self:
        identities = {(item.symbol, item.exchange) for item in self.positions}
        if len(identities) != len(self.positions):
            raise ValueError("Portfolio positions must have unique identities")
        calculated_value = sum(
            (item.quantity * item.market_price for item in self.positions),
            start=Decimal("0"),
        )
        calculated_unrealized = sum(
            (item.unrealized_pnl for item in self.positions),
            start=Decimal("0"),
        )
        if self.market_value != calculated_value:
            raise ValueError("market_value must equal the sum of marked positions")
        if self.unrealized_pnl != calculated_unrealized:
            raise ValueError("unrealized_pnl must equal the sum of positions")
        if self.equity != self.cash + self.market_value:
            raise ValueError("equity must equal cash plus market_value")
        if self.equity - self.initial_cash != (
            self.realized_pnl + self.unrealized_pnl + self.dividend_income
        ):
            raise ValueError("portfolio PnL conservation failed")
        return self

    def get_position(
        self, symbol: str, exchange: str | None = None
    ) -> BacktestPositionSnapshot | None:
        matches = tuple(
            item
            for item in self.positions
            if item.symbol == symbol and (exchange is None or item.exchange == exchange)
        )
        return matches[0] if len(matches) == 1 else None


class BacktestOrderRecord(DomainModel):
    """Clearly labelled simulated Order plus deterministic runtime sequence."""

    simulation_mode: Literal["backtest_simulated"] = "backtest_simulated"
    sequence: int = Field(ge=1)
    exchange: NonEmptyStr
    timeframe: Timeframe
    intent_created_at: UtcDateTime
    order: Order

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        if self.order.created_at != self.intent_created_at:
            raise ValueError("Order creation time must match its originating Intent")
        return self

    def with_order(self, order: Order) -> "BacktestOrderRecord":
        if order.order_id != self.order.order_id:
            raise ValueError("Simulated Order identity cannot change")
        return BacktestOrderRecord.model_validate({**self.model_dump(), "order": order})


class BacktestTradeRecord(DomainModel):
    """Clearly labelled simulated Trade with deterministic Order sequence."""

    simulation_mode: Literal["backtest_simulated"] = "backtest_simulated"
    sequence: int = Field(ge=1)
    exchange: NonEmptyStr
    timeframe: Timeframe
    trade: Trade
    simulated_fill: SimulatedFill | None = None

    @model_validator(mode="after")
    def validate_fill(self) -> Self:
        if self.simulated_fill is None:
            return self
        fill = self.simulated_fill
        if (
            fill.side is not self.trade.side
            or fill.fill_price != self.trade.price
            or fill.quantity != self.trade.quantity
            or fill.commission != self.trade.commission
            or fill.timestamp != self.trade.timestamp
        ):
            raise ValueError("SimulatedFill and Trade facts differ")
        return self


class BacktestRunInput(DomainModel):
    """Complete reproducible identity for one requested research run."""

    run_id: UUID = Field(default_factory=uuid4)
    strategy_version_id: UUID
    strategy_spec_hash: Sha256Hex
    strategy_code_hash: Sha256Hex
    git_commit: GitCommitHex
    input_hash_version: Literal[4] = BACKTEST_INPUT_HASH_VERSION
    runtime_id: StrategyCode
    runtime_version: SemanticVersion
    runtime_parameter_hash: Sha256Hex
    dataset_snapshot_id: UUID
    dataset_snapshot_hash: Sha256Hex
    corporate_action_component_hash: Sha256Hex = NO_CORPORATE_ACTION_COMPONENT_HASH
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
            runtime_id=self.runtime_id,
            runtime_version=self.runtime_version,
            runtime_parameter_hash=self.runtime_parameter_hash,
            dataset_snapshot_id=self.dataset_snapshot_id,
            dataset_snapshot_hash=self.dataset_snapshot_hash,
            corporate_action_component_hash=self.corporate_action_component_hash,
            config=self.config,
        ):
            raise ValueError("input_hash does not match the canonical run inputs")
        return self


class BacktestTraceEntry(DomainModel):
    """Minimal deterministic trace entry without strategy payloads or UUIDs."""

    sequence: int = Field(ge=1)
    timestamp: UtcDateTime
    event_type: str = Field(min_length=1)
    symbol: str = Field(min_length=1)


class BacktestRunResult(DomainModel):
    """Run and accounting summary without metrics or a persisted equity curve."""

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
    risk_passed_intents: int = Field(ge=0)
    risk_rejected_intents: int = Field(ge=0)
    orders_created: int = Field(ge=0)
    orders_filled: int = Field(ge=0)
    orders_rejected: int = Field(ge=0)
    orders_cancelled: int = Field(ge=0)
    trades_count: int = Field(ge=0)
    ending_cash: NonNegativeDecimal
    market_value: NonNegativeDecimal
    ending_equity: NonNegativeDecimal
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    dividend_income: NonNegativeDecimal = Decimal("0")
    corporate_action_accounting: CorporateActionAccountingMode = (
        CorporateActionAccountingMode.NONE
    )
    corporate_action_accounting_version: Literal[1] = (
        CORPORATE_ACTION_ACCOUNTING_VERSION
    )
    corporate_action_component_hash: Sha256Hex = NO_CORPORATE_ACTION_COMPONENT_HASH
    corporate_actions_applied: int = Field(default=0, ge=0)
    dividends_applied: int = Field(default=0, ge=0)
    splits_applied: int = Field(default=0, ge=0)
    open_positions_count: int = Field(ge=0)
    total_commission: NonNegativeDecimal = Decimal("0")
    total_slippage_cost: NonNegativeDecimal = Decimal("0")
    total_execution_cost: NonNegativeDecimal = Decimal("0")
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
        if self.ending_equity != self.ending_cash + self.market_value:
            raise ValueError("ending equity must equal cash plus market value")
        if self.corporate_actions_applied != (
            self.dividends_applied + self.splits_applied
        ):
            raise ValueError("Corporate Action result counts are inconsistent")
        if self.corporate_action_accounting is CorporateActionAccountingMode.NONE and (
            self.corporate_actions_applied != 0
            or self.dividend_income != Decimal("0")
            or self.corporate_action_component_hash
            != NO_CORPORATE_ACTION_COMPONENT_HASH
        ):
            raise ValueError("NONE accounting result contains action effects")
        if (
            self.corporate_action_accounting
            is CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
            and self.corporate_action_component_hash
            == NO_CORPORATE_ACTION_COMPONENT_HASH
        ):
            raise ValueError("Explicit accounting requires action component provenance")
        if self.total_execution_cost != (
            self.total_commission + self.total_slippage_cost
        ):
            raise ValueError("total execution cost must equal commission plus slippage")
        return self
