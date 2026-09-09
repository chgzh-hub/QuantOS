"""Pure post-mortem attribution over already-persisted formal facts."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal
from statistics import median
from typing import Literal, Sequence

from quantos.backtest.performance_models import CorporateActionAppliedEvent, EquityCurve
from quantos.backtest.sizing import PositionSizingDecision
from quantos.core.enums import PositionSizingStatus
from quantos.core.models import Bar
from quantos.research.holdout_attribution_models import (
    CashDragFacts,
    DividendEntitlementFact,
    DividendFacts,
    DrawdownPeriodFact,
    DurationFacts,
    ExecutionCostFacts,
    ExposureFacts,
    MarketParticipationFacts,
    MonthlyAttributionFact,
    MonthlyRunFacts,
    ParticipationSideFacts,
    RiskReturnFacts,
    SignalTransitionFacts,
    SizingFacts,
    StrictHoldoutAttributionResult,
    TradeCycleFact,
    TradeExecutionFact,
    WhipsawFacts,
    compute_attribution_hash,
)
from quantos.research.holdout_execution_models import (
    StrictHoldoutEvaluationResult,
    StrictHoldoutRunFacts,
)

ZERO = Decimal("0")
ONE = Decimal("1")
COMMISSION_RATE = Decimal("0.001")
SMA_PERIOD = 5


def _mean(values: Sequence[Decimal]) -> Decimal:
    return sum(values, ZERO) / Decimal(len(values))


def _median(values: Sequence[Decimal]) -> Decimal:
    return Decimal(median(values))


def _exposure(curve: EquityCurve) -> ExposureFacts:
    ratios = tuple(point.market_value / point.equity for point in curve.points)
    invested = sum(point.market_value > ZERO for point in curve.points)
    count = len(curve.points)
    return ExposureFacts(
        evaluation_bars=count,
        invested_bars=invested,
        cash_bars=count - invested,
        percent_time_invested=Decimal(invested) / Decimal(count),
        percent_time_in_cash=Decimal(count - invested) / Decimal(count),
        average_capital_deployed=_mean(ratios),
        median_capital_deployed=_median(ratios),
        maximum_capital_deployed=max(ratios),
        minimum_capital_deployed=min(ratios),
    )


def _trades(
    decisions: Sequence[PositionSizingDecision],
) -> tuple[TradeExecutionFact, ...]:
    facts: list[TradeExecutionFact] = []
    for decision in decisions:
        if decision.delta_quantity == ZERO:
            continue
        quantity = abs(decision.delta_quantity)
        side: Literal["BUY", "SELL"] = (
            "BUY" if decision.delta_quantity > ZERO else "SELL"
        )
        facts.append(
            TradeExecutionFact(
                sequence=len(facts) + 1,
                timestamp=decision.timestamp,
                side=side,
                quantity=quantity,
                reference_price=decision.reference_price,
                execution_price=decision.simulated_price,
                execution_notional=quantity * decision.simulated_price,
                commission=quantity * decision.simulated_price * COMMISSION_RATE,
                slippage_cost=quantity
                * abs(decision.simulated_price - decision.reference_price),
            )
        )
    return tuple(facts)


def _cycles(
    trades: Sequence[TradeExecutionFact],
    curve: EquityCurve,
    events: Sequence[CorporateActionAppliedEvent],
) -> tuple[tuple[TradeCycleFact, ...], int]:
    by_timestamp = {point.timestamp: index for index, point in enumerate(curve.points)}
    opened: TradeExecutionFact | None = None
    cycles: list[TradeCycleFact] = []
    for trade in trades:
        if trade.side == "BUY":
            if opened is not None:
                raise ValueError("Overlapping long-only entry facts are unsupported.")
            opened = trade
            continue
        if opened is None:
            raise ValueError("A formal SELL fact has no preceding BUY fact.")
        if opened.quantity != trade.quantity:
            raise ValueError("A formal cycle changed quantity before liquidation.")
        holding_bars = by_timestamp[trade.timestamp] - by_timestamp[opened.timestamp]
        if holding_bars < 1:
            raise ValueError("A formal cycle must span at least one evaluation Bar.")
        commission = opened.commission + trade.commission
        slippage = opened.slippage_cost + trade.slippage_cost
        gross = opened.quantity * (trade.reference_price - opened.reference_price)
        net = gross - commission - slippage
        dividends = sum(
            (
                event.dividend_income
                for event in events
                if opened.timestamp.date()
                <= event.effective_date
                <= trade.timestamp.date()
            ),
            ZERO,
        )
        cycles.append(
            TradeCycleFact(
                cycle=len(cycles) + 1,
                entry_timestamp=opened.timestamp,
                exit_timestamp=trade.timestamp,
                quantity=opened.quantity,
                holding_bars=holding_bars,
                holding_calendar_days=(
                    trade.timestamp.date() - opened.timestamp.date()
                ).days,
                entry_notional=opened.execution_notional,
                exit_notional=trade.execution_notional,
                gross_price_pnl=gross,
                commission=commission,
                slippage_cost=slippage,
                net_trading_pnl=net,
                dividend_income=dividends,
                total_economic_contribution=net + dividends,
                whipsaw=holding_bars <= SMA_PERIOD,
            )
        )
        opened = None
    return tuple(cycles), int(opened is not None)


def _duration(cycles: Sequence[TradeCycleFact]) -> DurationFacts:
    bars = tuple(Decimal(item.holding_bars) for item in cycles)
    days = tuple(Decimal(item.holding_calendar_days) for item in cycles)
    if not bars:
        return DurationFacts(
            minimum_bars=0,
            maximum_bars=0,
            median_bars=ZERO,
            average_bars=ZERO,
            minimum_calendar_days=0,
            maximum_calendar_days=0,
            median_calendar_days=ZERO,
            average_calendar_days=ZERO,
        )
    return DurationFacts(
        minimum_bars=int(min(bars)),
        maximum_bars=int(max(bars)),
        median_bars=_median(bars),
        average_bars=_mean(bars),
        minimum_calendar_days=int(min(days)),
        maximum_calendar_days=int(max(days)),
        median_calendar_days=_median(days),
        average_calendar_days=_mean(days),
    )


def _costs(
    trades: Sequence[TradeExecutionFact],
    *,
    initial_cash: Decimal,
    ending_equity: Decimal,
) -> ExecutionCostFacts:
    commission = sum((item.commission for item in trades), ZERO)
    slippage = sum((item.slippage_cost for item in trades), ZERO)
    total = commission + slippage
    notional = sum((item.execution_notional for item in trades), ZERO)
    return ExecutionCostFacts(
        commission=commission,
        slippage=slippage,
        total=total,
        total_turnover_notional=notional,
        cost_to_initial_cash=total / initial_cash,
        cost_to_ending_equity=total / ending_equity,
        cost_to_turnover_notional=ZERO if notional == ZERO else total / notional,
    )


def _regimes(all_bars: Sequence[Bar], evaluation: Sequence[Bar]) -> tuple[bool, ...]:
    positions = {bar.timestamp: index for index, bar in enumerate(all_bars)}
    states: list[bool] = []
    for bar in evaluation:
        index = positions[bar.timestamp]
        window = all_bars[index - SMA_PERIOD + 1 : index + 1]
        if len(window) != SMA_PERIOD:
            raise ValueError("Frozen SMA5 warmup facts are incomplete.")
        sma = sum((item.close for item in window), ZERO) / Decimal(SMA_PERIOD)
        states.append(bar.close > sma)
    return tuple(states)


def _participation(bars: Sequence[Bar], curve: EquityCurve) -> MarketParticipationFacts:
    invested_returns: list[Decimal] = []
    cash_returns: list[Decimal] = []
    for index in range(1, len(bars)):
        value = bars[index].close / bars[index - 1].close - ONE
        was_invested = curve.points[index - 1].market_value > ZERO
        (invested_returns if was_invested else cash_returns).append(value)
    return MarketParticipationFacts(
        invested=_participation_side(invested_returns),
        cash=_participation_side(cash_returns),
    )


def _participation_side(values: Sequence[Decimal]) -> ParticipationSideFacts:
    return ParticipationSideFacts(
        positive_periods=sum(value > ZERO for value in values),
        negative_periods=sum(value < ZERO for value in values),
        flat_periods=sum(value == ZERO for value in values),
        average_underlying_return=_mean(values) if values else None,
        median_underlying_return=_median(values) if values else None,
    )


def _dividends(
    benchmark_events: Sequence[CorporateActionAppliedEvent],
    strategy_events: Sequence[CorporateActionAppliedEvent],
) -> DividendFacts:
    benchmark = {item.action_id: item for item in benchmark_events}
    strategy = {item.action_id: item for item in strategy_events}
    if benchmark.keys() != strategy.keys():
        raise ValueError("Formal runs used different dividend schedules.")
    actions = tuple(
        DividendEntitlementFact(
            ex_date=benchmark[action_id].effective_date,
            cash_amount_per_share=benchmark[action_id].cash_amount_per_share or ZERO,
            benchmark_held=benchmark[action_id].quantity_before > ZERO,
            benchmark_quantity=benchmark[action_id].quantity_before,
            benchmark_cash_contribution=benchmark[action_id].dividend_income,
            strategy_held=strategy[action_id].quantity_before > ZERO,
            strategy_quantity=strategy[action_id].quantity_before,
            strategy_cash_contribution=strategy[action_id].dividend_income,
        )
        for action_id in sorted(
            benchmark, key=lambda key: benchmark[key].effective_date
        )
    )
    return DividendFacts(
        scheduled_count=len(actions),
        benchmark_entitlement_count=sum(item.benchmark_held for item in actions),
        strategy_entitlement_count=sum(item.strategy_held for item in actions),
        strategy_missed_entitlement_count=sum(
            not item.strategy_held for item in actions
        ),
        benchmark_income=sum(
            (item.benchmark_cash_contribution for item in actions), ZERO
        ),
        strategy_income=sum(
            (item.strategy_cash_contribution for item in actions), ZERO
        ),
        actions=actions,
    )


def _monthly_run(
    curve: EquityCurve,
    trades: Sequence[TradeExecutionFact],
    events: Sequence[CorporateActionAppliedEvent],
) -> tuple[MonthlyRunFacts, ...]:
    result: list[MonthlyRunFacts] = []
    previous_realized = ZERO
    for month in range(1, 13):
        points = tuple(
            point for point in curve.points if point.timestamp.month == month
        )
        if not points:
            raise ValueError("A 2025 calendar month has no formal equity facts.")
        realized = points[-1].realized_pnl - previous_realized
        previous_realized = points[-1].realized_pnl
        result.append(
            MonthlyRunFacts(
                realized_trading_pnl=realized,
                dividend_income=sum(
                    (
                        item.dividend_income
                        for item in events
                        if item.effective_date.month == month
                    ),
                    ZERO,
                ),
                execution_cost=sum(
                    (
                        item.commission + item.slippage_cost
                        for item in trades
                        if item.timestamp.month == month
                    ),
                    ZERO,
                ),
                end_of_month_equity=points[-1].equity,
                invested_fraction=Decimal(
                    sum(point.market_value > ZERO for point in points)
                )
                / Decimal(len(points)),
            )
        )
    return tuple(result)


def _drawdown(curve: EquityCurve) -> DrawdownPeriodFact:
    peak_equity = curve.initial_equity
    peak_timestamp = curve.points[0].timestamp
    worst = ZERO
    worst_peak = peak_timestamp
    worst_trough = peak_timestamp
    for point in curve.points:
        if point.equity > peak_equity:
            peak_equity = point.equity
            peak_timestamp = point.timestamp
        drawdown = point.equity / peak_equity - ONE
        if drawdown < worst:
            worst = drawdown
            worst_peak = peak_timestamp
            worst_trough = point.timestamp
    return DrawdownPeriodFact(
        peak_timestamp=worst_peak, trough_timestamp=worst_trough, drawdown=worst
    )


def _risk_return(
    facts: StrictHoldoutRunFacts, exposure: ExposureFacts
) -> RiskReturnFacts:
    return RiskReturnFacts(
        total_return=facts.total_return,
        annualized_return=facts.annualized_return,
        annualized_volatility=facts.annualized_volatility,
        max_drawdown=facts.max_drawdown,
        sharpe_ratio=facts.sharpe_ratio,
        turnover=facts.turnover,
        execution_cost=facts.total_execution_cost,
        dividend_income=facts.dividend_income,
        time_invested=exposure.percent_time_invested,
        average_capital_deployed=exposure.average_capital_deployed,
    )


def build_holdout_attribution(
    *,
    formal: StrictHoldoutEvaluationResult,
    benchmark_curve: EquityCurve,
    strategy_curve: EquityCurve,
    benchmark_decisions: Sequence[PositionSizingDecision],
    strategy_decisions: Sequence[PositionSizingDecision],
    benchmark_events: Sequence[CorporateActionAppliedEvent],
    strategy_events: Sequence[CorporateActionAppliedEvent],
    all_frozen_bars: Sequence[Bar],
    evaluation_bars: Sequence[Bar],
) -> StrictHoldoutAttributionResult:
    """Derive accounting facts without invoking Strategy or Backtest runtime."""
    benchmark_exposure = _exposure(benchmark_curve)
    strategy_exposure = _exposure(strategy_curve)
    benchmark_trades = _trades(benchmark_decisions)
    strategy_trades = _trades(strategy_decisions)
    cycles, incomplete = _cycles(strategy_trades, strategy_curve, strategy_events)
    benchmark_costs = _costs(
        benchmark_trades,
        initial_cash=formal.benchmark.initial_cash,
        ending_equity=formal.benchmark.ending_equity,
    )
    strategy_costs = _costs(
        strategy_trades,
        initial_cash=formal.strategy.initial_cash,
        ending_equity=formal.strategy.ending_equity,
    )
    regimes = _regimes(all_frozen_bars, evaluation_bars)
    statuses = Counter(item.status for item in strategy_decisions)
    targets = Counter(item.target_percent for item in strategy_decisions)
    signal_facts = SignalTransitionFacts(
        regime_on_bars=sum(regimes),
        regime_off_bars=len(regimes) - sum(regimes),
        regime_transitions=sum(
            left != right for left, right in zip(regimes, regimes[1:])
        ),
        entry_signals=targets[ONE],
        exit_signals=targets[ZERO],
        target_one_intents=targets[ONE],
        target_zero_intents=targets[ZERO],
        buy_trades=sum(item.side == "BUY" for item in strategy_trades),
        sell_trades=sum(item.side == "SELL" for item in strategy_trades),
        no_change_decisions=statuses[PositionSizingStatus.NO_CHANGE],
        insufficient_capital_decisions=statuses[
            PositionSizingStatus.INSUFFICIENT_CAPITAL
        ],
    )
    dividend = _dividends(benchmark_events, strategy_events)
    participation = _participation(evaluation_bars, strategy_curve)
    curve_by_time = {point.timestamp: point for point in strategy_curve.points}
    entry_decisions = tuple(
        item for item in strategy_decisions if item.delta_quantity > ZERO
    )
    entry_quantities = tuple(item.delta_quantity for item in entry_decisions)
    post_entry_cash = tuple(
        curve_by_time[item.timestamp].cash for item in entry_decisions
    )
    first_deployed_ratio = formal.strategy.capital_allocation.deployed_capital_ratio
    if first_deployed_ratio is None:
        raise ValueError("Formal first-deployment ratio is absent.")
    benchmark_monthly = _monthly_run(
        benchmark_curve, benchmark_trades, benchmark_events
    )
    strategy_monthly = _monthly_run(strategy_curve, strategy_trades, strategy_events)
    monthly = tuple(
        MonthlyAttributionFact(
            month=f"2025-{index:02d}",
            benchmark=benchmark_monthly[index - 1],
            strategy=strategy_monthly[index - 1],
        )
        for index in range(1, 13)
    )
    whipsaws = tuple(item for item in cycles if item.whipsaw)
    highest_cost_month = max(
        monthly, key=lambda item: item.strategy.execution_cost
    ).month
    values: dict[str, object] = {
        "formal_result_hash": formal.result_hash,
        "formal_benchmark_run_hash": formal.benchmark.result_hash,
        "formal_strategy_run_hash": formal.strategy.result_hash,
        "frozen_snapshot_hash": formal.snapshot_hash,
        "benchmark_exposure": benchmark_exposure,
        "strategy_exposure": strategy_exposure,
        "signal_transitions": signal_facts,
        "strategy_trades": strategy_trades,
        "strategy_cycles": cycles,
        "incomplete_cycle_count": incomplete,
        "holding_duration": _duration(cycles),
        "whipsaw": WhipsawFacts(
            cycle_count=len(whipsaws),
            share_of_closed_cycles=Decimal(len(whipsaws)) / Decimal(len(cycles)),
            associated_realized_pnl=sum(
                (item.net_trading_pnl for item in whipsaws), ZERO
            ),
            associated_execution_cost=sum(
                (item.commission + item.slippage_cost for item in whipsaws), ZERO
            ),
        ),
        "benchmark_costs": benchmark_costs,
        "strategy_costs": strategy_costs,
        "dividend": dividend,
        "market_participation": participation,
        "cash_drag": CashDragFacts(
            strategy_cash_bars=strategy_exposure.cash_bars,
            benchmark_invested_on_strategy_cash_bars=sum(
                s.market_value == ZERO and b.market_value > ZERO
                for s, b in zip(strategy_curve.points, benchmark_curve.points)
            ),
            underlying_positive_cash_periods=participation.cash.positive_periods,
            underlying_negative_cash_periods=participation.cash.negative_periods,
            underlying_flat_cash_periods=participation.cash.flat_periods,
        ),
        "sizing": SizingFacts(
            first_sized_quantity=entry_decisions[0].sized_target_quantity,
            first_deployed_ratio=first_deployed_ratio,
            minimum_cash=min(point.cash for point in strategy_curve.points),
            entry_minimum_quantity=min(entry_quantities),
            entry_maximum_quantity=max(entry_quantities),
            entry_median_quantity=_median(entry_quantities),
            entry_average_quantity=_mean(entry_quantities),
            average_post_entry_cash_remainder=_mean(post_entry_cash),
        ),
        "benchmark_risk_return": _risk_return(formal.benchmark, benchmark_exposure),
        "strategy_risk_return": _risk_return(formal.strategy, strategy_exposure),
        "monthly": monthly,
        "benchmark_max_drawdown_period": _drawdown(benchmark_curve),
        "strategy_max_drawdown_period": _drawdown(strategy_curve),
        "strategy_highest_cost_month": highest_cost_month,
        "strategy_realized_pnl": formal.strategy.realized_pnl,
        "strategy_unrealized_pnl": formal.strategy.unrealized_pnl,
        "strategy_ending_gain": formal.strategy.ending_equity
        - formal.strategy.initial_cash,
        "strategy_trading_gross_contribution": sum(
            (item.gross_price_pnl for item in cycles), ZERO
        ),
        "benchmark_realized_pnl": formal.benchmark.realized_pnl,
        "benchmark_unrealized_pnl": formal.benchmark.unrealized_pnl,
        "benchmark_ending_gain": formal.benchmark.ending_equity
        - formal.benchmark.initial_cash,
        "no_negative_cash": all(point.cash >= ZERO for point in strategy_curve.points),
        "no_leverage": strategy_exposure.maximum_capital_deployed <= ONE,
        "backtest_run_delta": 0,
        "metrics_delta": 0,
        "observation_delta": 0,
        "provider_calls": 0,
        "production_side_effects": 0,
        "governance_side_effects": 0,
    }
    provisional = StrictHoldoutAttributionResult.model_construct(
        **values,  # type: ignore[arg-type]
        attribution_hash="0" * 64,
    )
    values["attribution_hash"] = compute_attribution_hash(provisional)
    result = StrictHoldoutAttributionResult.model_validate(values)
    if (
        benchmark_costs.total != formal.benchmark.total_execution_cost
        or strategy_costs.total != formal.strategy.total_execution_cost
    ):
        raise ValueError("Derived execution costs differ from the formal result.")
    if (
        dividend.benchmark_income != formal.benchmark.dividend_income
        or dividend.strategy_income != formal.strategy.dividend_income
    ):
        raise ValueError("Derived dividend income differs from the formal result.")
    if (
        sum((item.strategy.realized_trading_pnl for item in monthly), ZERO)
        != formal.strategy.realized_pnl
    ):
        raise ValueError("Monthly realized PnL does not reconcile.")
    return result
