"""Immutable contracts for post-holdout performance attribution."""

from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal
from typing import Literal, Self

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonNegativeDecimal, UtcDateTime
from quantos.data.snapshot.hashing import canonical_json_bytes

HOLDOUT_ATTRIBUTION_VERSION: Literal[1] = 1
WHIPSAW_WINDOW_BARS: Literal[5] = 5


class ExposureFacts(DomainModel):
    evaluation_bars: int = Field(ge=1)
    invested_bars: int = Field(ge=0)
    cash_bars: int = Field(ge=0)
    percent_time_invested: Decimal
    percent_time_in_cash: Decimal
    average_capital_deployed: NonNegativeDecimal
    median_capital_deployed: NonNegativeDecimal
    maximum_capital_deployed: NonNegativeDecimal
    minimum_capital_deployed: NonNegativeDecimal

    @model_validator(mode="after")
    def validate_exposure(self) -> Self:
        if self.invested_bars + self.cash_bars != self.evaluation_bars:
            raise ValueError("Exposure bar counts do not reconcile.")
        if self.percent_time_invested + self.percent_time_in_cash != Decimal("1"):
            raise ValueError("Exposure fractions do not reconcile.")
        if self.maximum_capital_deployed > Decimal("1"):
            raise ValueError("Attribution found leveraged capital deployment.")
        return self


class SignalTransitionFacts(DomainModel):
    regime_on_bars: int = Field(ge=0)
    regime_off_bars: int = Field(ge=0)
    regime_transitions: int = Field(ge=0)
    entry_signals: int = Field(ge=0)
    exit_signals: int = Field(ge=0)
    target_one_intents: int = Field(ge=0)
    target_zero_intents: int = Field(ge=0)
    buy_trades: int = Field(ge=0)
    sell_trades: int = Field(ge=0)
    no_change_decisions: int = Field(ge=0)
    insufficient_capital_decisions: int = Field(ge=0)


class TradeExecutionFact(DomainModel):
    sequence: int = Field(ge=1)
    timestamp: UtcDateTime
    side: Literal["BUY", "SELL"]
    quantity: NonNegativeDecimal
    reference_price: NonNegativeDecimal
    execution_price: NonNegativeDecimal
    execution_notional: NonNegativeDecimal
    commission: NonNegativeDecimal
    slippage_cost: NonNegativeDecimal


class TradeCycleFact(DomainModel):
    cycle: int = Field(ge=1)
    entry_timestamp: UtcDateTime
    exit_timestamp: UtcDateTime
    quantity: NonNegativeDecimal
    holding_bars: int = Field(ge=1)
    holding_calendar_days: int = Field(ge=0)
    entry_notional: NonNegativeDecimal
    exit_notional: NonNegativeDecimal
    gross_price_pnl: Decimal
    commission: NonNegativeDecimal
    slippage_cost: NonNegativeDecimal
    net_trading_pnl: Decimal
    dividend_income: NonNegativeDecimal
    total_economic_contribution: Decimal
    whipsaw: bool


class DurationFacts(DomainModel):
    minimum_bars: int = Field(ge=0)
    maximum_bars: int = Field(ge=0)
    median_bars: Decimal
    average_bars: Decimal
    minimum_calendar_days: int = Field(ge=0)
    maximum_calendar_days: int = Field(ge=0)
    median_calendar_days: Decimal
    average_calendar_days: Decimal


class WhipsawFacts(DomainModel):
    definition_bars: Literal[5] = WHIPSAW_WINDOW_BARS
    cycle_count: int = Field(ge=0)
    share_of_closed_cycles: Decimal
    associated_realized_pnl: Decimal
    associated_execution_cost: NonNegativeDecimal


class ExecutionCostFacts(DomainModel):
    commission: NonNegativeDecimal
    slippage: NonNegativeDecimal
    total: NonNegativeDecimal
    total_turnover_notional: NonNegativeDecimal
    cost_to_initial_cash: NonNegativeDecimal
    cost_to_ending_equity: NonNegativeDecimal
    cost_to_turnover_notional: NonNegativeDecimal

    @model_validator(mode="after")
    def validate_costs(self) -> Self:
        if self.total != self.commission + self.slippage:
            raise ValueError("Execution-cost components do not reconcile.")
        return self


class DividendEntitlementFact(DomainModel):
    ex_date: date
    cash_amount_per_share: NonNegativeDecimal
    benchmark_held: bool
    benchmark_quantity: NonNegativeDecimal
    benchmark_cash_contribution: NonNegativeDecimal
    strategy_held: bool
    strategy_quantity: NonNegativeDecimal
    strategy_cash_contribution: NonNegativeDecimal


class DividendFacts(DomainModel):
    scheduled_count: int = Field(ge=0)
    benchmark_entitlement_count: int = Field(ge=0)
    strategy_entitlement_count: int = Field(ge=0)
    strategy_missed_entitlement_count: int = Field(ge=0)
    benchmark_income: NonNegativeDecimal
    strategy_income: NonNegativeDecimal
    actions: tuple[DividendEntitlementFact, ...]


class ParticipationSideFacts(DomainModel):
    positive_periods: int = Field(ge=0)
    negative_periods: int = Field(ge=0)
    flat_periods: int = Field(ge=0)
    average_underlying_return: Decimal | None
    median_underlying_return: Decimal | None


class MarketParticipationFacts(DomainModel):
    invested: ParticipationSideFacts
    cash: ParticipationSideFacts


class CashDragFacts(DomainModel):
    strategy_cash_bars: int = Field(ge=0)
    benchmark_invested_on_strategy_cash_bars: int = Field(ge=0)
    underlying_positive_cash_periods: int = Field(ge=0)
    underlying_negative_cash_periods: int = Field(ge=0)
    underlying_flat_cash_periods: int = Field(ge=0)


class SizingFacts(DomainModel):
    first_sized_quantity: NonNegativeDecimal
    first_deployed_ratio: NonNegativeDecimal
    minimum_cash: NonNegativeDecimal
    entry_minimum_quantity: NonNegativeDecimal
    entry_maximum_quantity: NonNegativeDecimal
    entry_median_quantity: NonNegativeDecimal
    entry_average_quantity: NonNegativeDecimal
    average_post_entry_cash_remainder: NonNegativeDecimal


class RiskReturnFacts(DomainModel):
    total_return: Decimal
    annualized_return: Decimal | None
    annualized_volatility: NonNegativeDecimal | None
    max_drawdown: Decimal
    sharpe_ratio: Decimal | None
    turnover: NonNegativeDecimal | None
    execution_cost: NonNegativeDecimal
    dividend_income: NonNegativeDecimal
    time_invested: Decimal
    average_capital_deployed: NonNegativeDecimal


class MonthlyRunFacts(DomainModel):
    realized_trading_pnl: Decimal
    dividend_income: NonNegativeDecimal
    execution_cost: NonNegativeDecimal
    end_of_month_equity: NonNegativeDecimal
    invested_fraction: Decimal


class MonthlyAttributionFact(DomainModel):
    month: str = Field(pattern=r"^2025-(0[1-9]|1[0-2])$")
    benchmark: MonthlyRunFacts
    strategy: MonthlyRunFacts


class DrawdownPeriodFact(DomainModel):
    peak_timestamp: UtcDateTime
    trough_timestamp: UtcDateTime
    drawdown: Decimal


class StrictHoldoutAttributionResult(DomainModel):
    attribution_version: Literal[1] = HOLDOUT_ATTRIBUTION_VERSION
    attribution_semantics: Literal["observed-formal-facts-v1"] = (
        "observed-formal-facts-v1"
    )
    formal_result_hash: Sha256Hex
    formal_benchmark_run_hash: Sha256Hex
    formal_strategy_run_hash: Sha256Hex
    frozen_snapshot_hash: Sha256Hex
    benchmark_exposure: ExposureFacts
    strategy_exposure: ExposureFacts
    signal_transitions: SignalTransitionFacts
    strategy_trades: tuple[TradeExecutionFact, ...]
    strategy_cycles: tuple[TradeCycleFact, ...]
    incomplete_cycle_count: int = Field(ge=0)
    holding_duration: DurationFacts
    whipsaw: WhipsawFacts
    benchmark_costs: ExecutionCostFacts
    strategy_costs: ExecutionCostFacts
    dividend: DividendFacts
    market_participation: MarketParticipationFacts
    cash_drag: CashDragFacts
    sizing: SizingFacts
    benchmark_risk_return: RiskReturnFacts
    strategy_risk_return: RiskReturnFacts
    monthly: tuple[MonthlyAttributionFact, ...]
    benchmark_max_drawdown_period: DrawdownPeriodFact
    strategy_max_drawdown_period: DrawdownPeriodFact
    strategy_highest_cost_month: str
    strategy_realized_pnl: Decimal
    strategy_unrealized_pnl: Decimal
    strategy_ending_gain: Decimal
    strategy_trading_gross_contribution: Decimal
    benchmark_realized_pnl: Decimal
    benchmark_unrealized_pnl: Decimal
    benchmark_ending_gain: Decimal
    no_negative_cash: Literal[True]
    no_leverage: Literal[True]
    backtest_run_delta: Literal[0]
    metrics_delta: Literal[0]
    observation_delta: Literal[0]
    provider_calls: Literal[0]
    production_side_effects: Literal[0]
    governance_side_effects: Literal[0]
    attribution_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if len(self.monthly) != 12:
            raise ValueError("Attribution must report every 2025 calendar month.")
        if self.attribution_hash != compute_attribution_hash(self):
            raise ValueError("Holdout attribution hash is inconsistent.")
        return self


def attribution_document(result: StrictHoldoutAttributionResult) -> dict[str, object]:
    return result.model_dump(mode="json", exclude={"attribution_hash"})


def compute_attribution_hash(result: StrictHoldoutAttributionResult) -> str:
    return hashlib.sha256(
        canonical_json_bytes(attribution_document(result))
    ).hexdigest()
