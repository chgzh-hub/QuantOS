"""Unit tests for immutable post-holdout attribution facts."""

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Literal
from uuid import UUID

from quantos.backtest.performance_models import (
    CorporateActionAppliedEvent,
    EquityCurve,
    EquityPoint,
)
from quantos.core.enums import CorporateActionType
from quantos.research.holdout_attribution_models import (
    StrictHoldoutAttributionResult,
    TradeExecutionFact,
    compute_attribution_hash,
)
from quantos.research.holdout_attribution_service import (
    _costs,
    _cycles,
    _dividends,
    _duration,
    _exposure,
    _monthly_run,
)

UTC = timezone.utc
RUN_ID = UUID("00000000-0000-0000-0000-000000001501")


def _point(month: int, *, cash: str, market: str, realized: str = "0") -> EquityPoint:
    cash_value = Decimal(cash)
    market_value = Decimal(market)
    return EquityPoint(
        timestamp=datetime(2025, month, 15, 21, tzinfo=UTC),
        cash=cash_value,
        market_value=market_value,
        equity=cash_value + market_value,
        realized_pnl=Decimal(realized),
        unrealized_pnl=Decimal("0"),
    )


def _curve(points: tuple[EquityPoint, ...], initial: str = "100") -> EquityCurve:
    return EquityCurve(
        run_id=RUN_ID,
        points=points,
        initial_equity=Decimal(initial),
        final_equity=points[-1].equity,
        start=points[0].timestamp,
        end=points[-1].timestamp,
    )


def _trade(
    sequence: int, month: int, side: Literal["BUY", "SELL"]
) -> TradeExecutionFact:
    return TradeExecutionFact(
        sequence=sequence,
        timestamp=datetime(2025, month, 15, 21, tzinfo=UTC),
        side=side,
        quantity=Decimal("2"),
        reference_price=Decimal("10") if side == "BUY" else Decimal("12"),
        execution_price=Decimal("10.005") if side == "BUY" else Decimal("11.994"),
        execution_notional=Decimal("20.010") if side == "BUY" else Decimal("23.988"),
        commission=Decimal("0.020010") if side == "BUY" else Decimal("0.023988"),
        slippage_cost=Decimal("0.010") if side == "BUY" else Decimal("0.012"),
    )


def _event(action_id: str, *, quantity: str) -> CorporateActionAppliedEvent:
    amount = Decimal("1.5")
    held = Decimal(quantity)
    income = held * amount
    return CorporateActionAppliedEvent(
        sequence=1,
        action_id=UUID(action_id),
        action_type=CorporateActionType.CASH_DIVIDEND,
        instrument_id=UUID("00000000-0000-0000-0000-000000001601"),
        symbol="SPY",
        exchange="ARCX",
        effective_date=date(2025, 3, 21),
        effective_timestamp=datetime(2025, 3, 21, 13, 30, tzinfo=UTC),
        quantity_before=held,
        quantity_after=held,
        average_cost_before=None if held == 0 else Decimal("10"),
        average_cost_after=None if held == 0 else Decimal("10"),
        cash_before=Decimal("5"),
        cash_after=Decimal("5") + income,
        cash_amount_per_share=amount,
        dividend_income=income,
        source_action_hash="1" * 64,
    )


def test_exposure_counts_ratios_and_rejects_leverage() -> None:
    curve = _curve(
        (
            _point(1, cash="100", market="0"),
            _point(2, cash="50", market="50"),
            _point(3, cash="0", market="100"),
        )
    )
    facts = _exposure(curve)
    assert (facts.invested_bars, facts.cash_bars) == (2, 1)
    assert facts.average_capital_deployed == Decimal("0.5")
    assert facts.maximum_capital_deployed == Decimal("1")
    assert facts.maximum_capital_deployed <= Decimal("1")


def test_cycles_pair_deterministically_and_report_incomplete_cycle() -> None:
    curve = _curve(
        tuple(_point(month, cash="100", market="0") for month in range(1, 4))
    )
    entry = _trade(1, 1, "BUY")
    exit_trade = _trade(2, 2, "SELL")
    cycles, incomplete = _cycles((entry, exit_trade), curve, ())
    assert incomplete == 0
    assert len(cycles) == 1
    assert cycles[0].holding_bars == 1
    assert cycles[0].gross_price_pnl == Decimal("4")
    assert cycles[0].whipsaw is True
    _, incomplete = _cycles((entry,), curve, ())
    assert incomplete == 1


def test_duration_and_whipsaw_window_are_fixed() -> None:
    curve = _curve(
        tuple(_point(month, cash="100", market="0") for month in range(1, 4))
    )
    cycles, _ = _cycles((_trade(1, 1, "BUY"), _trade(2, 2, "SELL")), curve, ())
    duration = _duration(cycles)
    assert duration.minimum_bars == duration.maximum_bars == 1
    assert duration.average_bars == Decimal("1")


def test_execution_cost_components_reconcile() -> None:
    trades = (_trade(1, 1, "BUY"), _trade(2, 2, "SELL"))
    facts = _costs(trades, initial_cash=Decimal("100"), ending_equity=Decimal("103"))
    assert facts.commission == Decimal("0.043998")
    assert facts.slippage == Decimal("0.022")
    assert facts.total == facts.commission + facts.slippage
    assert facts.total_turnover_notional == Decimal("43.998")


def test_dividend_entitlements_and_totals_reconcile() -> None:
    action_id = "00000000-0000-0000-0000-000000001777"
    facts = _dividends(
        (_event(action_id, quantity="2"),),
        (_event(action_id, quantity="0"),),
    )
    assert facts.scheduled_count == 1
    assert facts.benchmark_entitlement_count == 1
    assert facts.strategy_entitlement_count == 0
    assert facts.strategy_missed_entitlement_count == 1
    assert facts.benchmark_income == Decimal("3.0")


def test_monthly_attribution_represents_all_twelve_months() -> None:
    points = tuple(
        _point(month, cash="100", market="0", realized=str(month))
        for month in range(1, 13)
    )
    monthly = _monthly_run(_curve(points), (), ())
    assert len(monthly) == 12
    assert sum(
        (item.realized_trading_pnl for item in monthly), Decimal("0")
    ) == Decimal("12")
    assert all(item.execution_cost == 0 for item in monthly)


def test_attribution_hash_and_zero_side_effect_contract_are_deterministic() -> None:
    values = {
        "attribution_version": 1,
        "attribution_semantics": "observed-formal-facts-v1",
        "formal_result_hash": "1" * 64,
        "formal_benchmark_run_hash": "2" * 64,
        "formal_strategy_run_hash": "3" * 64,
        "frozen_snapshot_hash": "4" * 64,
        "backtest_run_delta": 0,
        "metrics_delta": 0,
        "observation_delta": 0,
        "provider_calls": 0,
        "production_side_effects": 0,
        "governance_side_effects": 0,
    }
    first = StrictHoldoutAttributionResult.model_construct(
        **values,  # type: ignore[arg-type]
        attribution_hash="0" * 64,
    )
    second = StrictHoldoutAttributionResult.model_construct(
        **values,  # type: ignore[arg-type]
        attribution_hash="f" * 64,
    )
    assert compute_attribution_hash(first) == compute_attribution_hash(second)


def test_analysis_script_has_no_backtest_or_provider_execution_path() -> None:
    source = (Path(__file__).parents[3] / "scripts/analyze_2025_holdout.py").read_text()
    forbidden = (
        "BacktestService(",
        "BacktestEngine(",
        "Tiingo",
        "AlphaVantage",
        "execute_formal(",
        "execute_replay(",
    )
    assert not any(value in source for value in forbidden)
