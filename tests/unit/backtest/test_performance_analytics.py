"""Deterministic M0-19 equity-curve and performance analytics tests."""

import math
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from quantos.backtest.analytics import DailyEquitySampler, PerformanceAnalyzer
from quantos.backtest.exceptions import BacktestAnalyticsError
from quantos.backtest.models import BacktestRunResult, BacktestTradeRecord
from quantos.backtest.performance_models import (
    ANALYTICS_VERSION,
    BacktestMetrics,
    EquityCurve,
    EquityPoint,
    RealizedPnLEvent,
)
from quantos.core.enums import BacktestRunStatus, Side, Timeframe
from quantos.core.models import Trade
from quantos.data.calendar import TradingSession

UTC = timezone.utc
START = datetime(2024, 1, 2, 2, tzinfo=UTC)
RUN_ID = UUID("00000000-0000-0000-0000-000000000019")


def point(moment: datetime, equity: str) -> EquityPoint:
    value = Decimal(equity)
    return EquityPoint(
        timestamp=moment,
        cash=value,
        market_value=Decimal("0"),
        equity=value,
        realized_pnl=value - Decimal("100"),
        unrealized_pnl=Decimal("0"),
    )


def curve(
    values: tuple[str, ...], *, step: timedelta = timedelta(days=1)
) -> EquityCurve:
    points = tuple(
        point(START + step * index, value) for index, value in enumerate(values)
    )
    return EquityCurve(
        run_id=RUN_ID,
        points=points,
        initial_equity=Decimal("100"),
        final_equity=points[-1].equity,
        start=points[0].timestamp,
        end=points[-1].timestamp,
    )


def run_result(value: EquityCurve, *, trades_count: int = 0) -> BacktestRunResult:
    return BacktestRunResult(
        run_id=value.run_id,
        input_hash="1" * 64,
        strategy_version_id=uuid4(),
        dataset_snapshot_id=uuid4(),
        status=BacktestRunStatus.SUCCEEDED,
        started_at=value.start,
        finished_at=value.end,
        processed_bars=len(value.points),
        emitted_signals=0,
        emitted_order_intents=0,
        risk_passed_intents=0,
        risk_rejected_intents=0,
        orders_created=trades_count,
        orders_filled=trades_count,
        orders_rejected=0,
        orders_cancelled=0,
        trades_count=trades_count,
        ending_cash=value.final_equity,
        market_value=Decimal("0"),
        ending_equity=value.final_equity,
        realized_pnl=value.final_equity - value.initial_equity,
        unrealized_pnl=Decimal("0"),
        open_positions_count=0,
        result_hash="2" * 64,
    )


def sessions_for(
    value: EquityCurve, exchange: str = "TESTEX"
) -> tuple[TradingSession, ...]:
    return tuple(
        TradingSession(
            exchange=exchange,
            trading_date=item.timestamp.date(),
            open_time=item.timestamp - timedelta(hours=1),
            close_time=item.timestamp + timedelta(hours=1),
        )
        for item in value.points
    )


def realized(value: str, sequence: int) -> RealizedPnLEvent:
    return RealizedPnLEvent(
        sequence=sequence,
        trade_id=uuid4(),
        symbol="TEST_A",
        timestamp=START + timedelta(days=sequence),
        realized_pnl=Decimal(value),
    )


def trade_record(quantity: str, price: str, sequence: int) -> BacktestTradeRecord:
    return BacktestTradeRecord(
        sequence=sequence,
        exchange="TESTEX",
        timeframe=Timeframe.ONE_DAY,
        trade=Trade(
            order_id=uuid4(),
            symbol="TEST_A",
            side=Side.BUY,
            quantity=Decimal(quantity),
            price=Decimal(price),
            timestamp=START + timedelta(days=sequence),
            commission=Decimal("0"),
        ),
    )


def analyze(
    value: EquityCurve,
    *,
    events: tuple[RealizedPnLEvent, ...] = (),
    trades: tuple[BacktestTradeRecord, ...] = (),
    exchanges: tuple[str, ...] = ("TESTEX",),
) -> BacktestMetrics:
    return PerformanceAnalyzer().analyze(
        result=run_result(value, trades_count=len(trades)),
        curve=value,
        realized_pnl_events=events,
        trades=trades,
        trading_sessions=sessions_for(value),
        exchanges=exchanges,
    )


def test_total_return_is_exact_decimal_ratio() -> None:
    metrics = analyze(curve(("100", "110")))

    assert metrics.total_return == Decimal("0.1")
    assert isinstance(metrics.total_return, Decimal)


def test_two_calendar_year_cagr_is_approximately_ten_percent() -> None:
    metrics = analyze(curve(("100", "121"), step=timedelta(days=730.485)))

    assert metrics.annualized_return is not None
    assert float(metrics.annualized_return) == pytest.approx(0.1, abs=1e-12)


def test_max_drawdown_is_negative_peak_to_trough_ratio() -> None:
    metrics = analyze(curve(("100", "120", "90", "110")))

    assert metrics.max_drawdown == Decimal("-0.25")


def test_daily_sampler_uses_last_point_in_explicit_session() -> None:
    first = point(START, "100")
    later = point(START + timedelta(hours=1), "105")
    next_day = point(START + timedelta(days=1), "110")
    value = EquityCurve(
        run_id=RUN_ID,
        points=(first, later, next_day),
        initial_equity=Decimal("100"),
        final_equity=Decimal("110"),
        start=first.timestamp,
        end=next_day.timestamp,
    )
    sessions = (
        TradingSession(
            exchange="TESTEX",
            trading_date=date(2024, 1, 2),
            open_time=START - timedelta(hours=1),
            close_time=START + timedelta(hours=2),
        ),
        TradingSession(
            exchange="TESTEX",
            trading_date=date(2024, 1, 3),
            open_time=next_day.timestamp - timedelta(hours=1),
            close_time=next_day.timestamp + timedelta(hours=1),
        ),
    )

    daily, reason = DailyEquitySampler.sample(value, sessions, ("TESTEX",))

    assert reason is None
    assert [item.equity for item in daily] == [Decimal("105"), Decimal("110")]


def test_daily_sampler_accepts_market_close_timestamp() -> None:
    value = curve(("100",))
    session = TradingSession(
        exchange="TESTEX",
        trading_date=date(2024, 1, 2),
        open_time=START - timedelta(hours=6),
        close_time=START,
    )

    daily, reason = DailyEquitySampler.sample(value, (session,), ("TESTEX",))

    assert reason is None
    assert len(daily) == 1
    assert daily[0].equity == Decimal("100")


def test_multiple_exchanges_disable_only_daily_statistics() -> None:
    metrics = analyze(curve(("100", "105", "103")), exchanges=("A", "B"))

    assert metrics.total_return == Decimal("0.03")
    assert metrics.annualized_volatility is None
    assert metrics.volatility_reason == "multiple_exchanges_not_supported"
    assert metrics.sharpe_ratio is None
    assert metrics.sharpe_reason == "multiple_exchanges_not_supported"


def test_volatility_and_sharpe_follow_daily_sample_convention() -> None:
    metrics = analyze(curve(("100", "110", "104.5", "114.95")))
    returns = (0.1, -0.05, 0.1)
    expected_std = __import__("statistics").stdev(returns)

    assert metrics.annualized_volatility is not None
    assert float(metrics.annualized_volatility) == pytest.approx(
        expected_std * math.sqrt(252), rel=1e-12
    )
    assert metrics.sharpe_ratio is not None
    assert float(metrics.sharpe_ratio) == pytest.approx(
        (__import__("statistics").mean(returns) / expected_std) * math.sqrt(252),
        rel=1e-12,
    )


def test_insufficient_and_zero_variance_returns_are_none() -> None:
    one_return = analyze(curve(("100", "110")))
    zero_variance = analyze(curve(("100", "110", "121")))

    assert one_return.annualized_volatility is None
    assert one_return.sharpe_ratio is None
    assert one_return.sharpe_reason == "insufficient_daily_returns"
    assert zero_variance.sharpe_ratio is None
    assert zero_variance.sharpe_reason == "zero_return_variance"


def test_win_rate_excludes_breakeven_and_buy_is_not_an_event() -> None:
    events = tuple(
        realized(item, index) for index, item in enumerate(("10", "-5", "0", "3"), 1)
    )
    metrics = analyze(curve(("100", "110")), events=events)

    assert metrics.closed_trade_events == 4
    assert metrics.winning_trades == 2
    assert metrics.losing_trades == 1
    assert metrics.breakeven_trades == 1
    assert metrics.win_rate == Decimal("0.666666666666666667")


def test_turnover_uses_gross_trade_value_over_curve_mean() -> None:
    trades = (trade_record("2", "10", 1), trade_record("1", "20", 2))
    metrics = analyze(curve(("100", "120")), trades=trades)

    assert metrics.turnover == Decimal("0.363636363636363636")


def test_metrics_hash_is_deterministic_and_excludes_run_id() -> None:
    value = curve(("100", "110", "108"))
    first = analyze(value)
    other_run = value.model_copy(update={"run_id": uuid4()})
    second = analyze(other_run)

    assert first.analytics_version == ANALYTICS_VERSION
    assert first.metrics_hash == second.metrics_hash


def test_non_finite_float_boundary_fails_closed() -> None:
    from quantos.backtest import analytics

    with pytest.raises(BacktestAnalyticsError, match="NaN or Infinity"):
        analytics._finite_decimal(float("inf"))
