"""Versioned deterministic analytics over completed backtest facts."""

import hashlib
import math
import statistics
from collections.abc import Sequence
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from uuid import UUID

from quantos.backtest.exceptions import BacktestAnalyticsError
from quantos.backtest.models import BacktestRunResult, BacktestTradeRecord
from quantos.backtest.performance_models import (
    ANALYTICS_VERSION,
    BacktestMetrics,
    DailyEquityPoint,
    EquityCurve,
    EquityPoint,
    RealizedPnLEvent,
)
from quantos.data.calendar import TradingSession
from quantos.data.snapshot.hashing import canonical_json_bytes

CALENDAR_DAYS_PER_YEAR = Decimal("365.2425")
DEFAULT_TRADING_SESSIONS_PER_YEAR = 252
SECONDS_PER_DAY = Decimal("86400")
ZERO = Decimal("0")
METRIC_QUANTUM = Decimal("0.000000000000000001")


def build_equity_curve(
    *, run_id: UUID, points: Sequence[EquityPoint], initial_equity: Decimal
) -> EquityCurve:
    """Freeze the engine's one-point-per-market-timestamp accounting output."""
    frozen = tuple(points)
    if not frozen:
        raise BacktestAnalyticsError("A successful run requires EquityPoints.")
    return EquityCurve(
        run_id=run_id,
        points=frozen,
        initial_equity=initial_equity,
        final_equity=frozen[-1].equity,
        start=frozen[0].timestamp,
        end=frozen[-1].timestamp,
    )


class DailyEquitySampler:
    """Map points to explicit frozen Trading Sessions; never infer weekdays."""

    @staticmethod
    def sample(
        curve: EquityCurve,
        sessions: Sequence[TradingSession],
        exchanges: Sequence[str],
    ) -> tuple[tuple[DailyEquityPoint, ...], str | None]:
        unique_exchanges = tuple(sorted(set(exchanges)))
        if len(unique_exchanges) != 1:
            return (), "multiple_exchanges_not_supported"
        exchange = unique_exchanges[0]
        relevant = tuple(item for item in sessions if item.exchange == exchange)
        by_date: dict[date, EquityPoint] = {}
        for point in curve.points:
            matches = tuple(
                item
                for item in relevant
                if item.open_time <= point.timestamp <= item.close_time
            )
            if len(matches) != 1:
                raise BacktestAnalyticsError(
                    "An EquityPoint has no unique frozen Trading Session."
                )
            trading_date = matches[0].trading_date
            previous = by_date.get(trading_date)
            if previous is None or point.timestamp > previous.timestamp:
                by_date[trading_date] = point
        return (
            tuple(
                DailyEquityPoint(
                    trading_date=trading_date,
                    timestamp=point.timestamp,
                    equity=point.equity,
                )
                for trading_date, point in sorted(by_date.items())
            ),
            None,
        )


def metrics_document(metrics: BacktestMetrics) -> dict[str, object]:
    """Canonical analytics facts excluding run identity and the hash itself."""
    return {
        "analytics_version": metrics.analytics_version,
        "annualized_return": _optional_decimal(metrics.annualized_return),
        "annualized_return_reason": metrics.annualized_return_reason,
        "annualized_volatility": _optional_decimal(metrics.annualized_volatility),
        "breakeven_trades": metrics.breakeven_trades,
        "closed_trade_events": metrics.closed_trade_events,
        "end_equity": str(metrics.end_equity),
        "losing_trades": metrics.losing_trades,
        "max_drawdown": str(metrics.max_drawdown),
        "sharpe_ratio": _optional_decimal(metrics.sharpe_ratio),
        "sharpe_reason": metrics.sharpe_reason,
        "start_equity": str(metrics.start_equity),
        "total_return": str(metrics.total_return),
        "trades_count": metrics.trades_count,
        "turnover": _optional_decimal(metrics.turnover),
        "volatility_reason": metrics.volatility_reason,
        "win_rate": _optional_decimal(metrics.win_rate),
        "winning_trades": metrics.winning_trades,
    }


def compute_metrics_hash(metrics: BacktestMetrics) -> str:
    return hashlib.sha256(canonical_json_bytes(metrics_document(metrics))).hexdigest()


def _optional_decimal(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _finite_decimal(value: float) -> Decimal:
    if not math.isfinite(value):
        raise BacktestAnalyticsError("Analytics produced NaN or Infinity.")
    return _quantize_metric(Decimal(str(value)))


def _metric_decimal(value: Decimal | None) -> Decimal | None:
    if value is None:
        return None
    if not value.is_finite():
        raise BacktestAnalyticsError("Analytics produced NaN or Infinity.")
    return _quantize_metric(value)


def _quantize_metric(value: Decimal) -> Decimal:
    required_precision = max(50, value.adjusted() + 20)
    with localcontext() as context:
        context.prec = required_precision
        return value.quantize(METRIC_QUANTUM, rounding=ROUND_HALF_EVEN)


class PerformanceAnalyzer:
    """Pure analytics boundary; only approximate statistics use float math."""

    def analyze(
        self,
        *,
        result: BacktestRunResult,
        curve: EquityCurve,
        realized_pnl_events: Sequence[RealizedPnLEvent],
        trades: Sequence[BacktestTradeRecord],
        trading_sessions: Sequence[TradingSession],
        exchanges: Sequence[str],
    ) -> BacktestMetrics:
        if result.result_hash is None:
            raise BacktestAnalyticsError("Failed runs do not have performance metrics.")
        if result.run_id != curve.run_id:
            raise BacktestAnalyticsError("Run and EquityCurve identities differ.")
        total_return = curve.final_equity / curve.initial_equity - Decimal("1")
        annualized_return, annualized_reason = self._annualized_return(curve)
        max_drawdown = self._max_drawdown(curve)
        daily, daily_reason = DailyEquitySampler.sample(
            curve, trading_sessions, exchanges
        )
        daily_returns = self._daily_returns(daily)
        volatility, volatility_reason = self._annualized_volatility(
            daily_returns, daily_reason
        )
        sharpe, sharpe_reason = self._sharpe(daily_returns, daily_reason)
        wins = sum(event.realized_pnl > ZERO for event in realized_pnl_events)
        losses = sum(event.realized_pnl < ZERO for event in realized_pnl_events)
        breakeven = sum(event.realized_pnl == ZERO for event in realized_pnl_events)
        decisive = wins + losses
        win_rate = None if decisive == 0 else Decimal(wins) / Decimal(decisive)
        average_equity = sum(
            (point.equity for point in curve.points), start=ZERO
        ) / Decimal(len(curve.points))
        gross_traded_value = sum(
            (abs(item.trade.quantity * item.trade.price) for item in trades),
            start=ZERO,
        )
        turnover = (
            None if average_equity == ZERO else gross_traded_value / average_equity
        )
        values: dict[str, object] = {
            "run_id": result.run_id,
            "analytics_version": ANALYTICS_VERSION,
            "total_return": _metric_decimal(total_return),
            "annualized_return": _metric_decimal(annualized_return),
            "max_drawdown": _metric_decimal(max_drawdown),
            "annualized_volatility": _metric_decimal(volatility),
            "sharpe_ratio": _metric_decimal(sharpe),
            "trades_count": len(trades),
            "closed_trade_events": len(realized_pnl_events),
            "winning_trades": wins,
            "losing_trades": losses,
            "breakeven_trades": breakeven,
            "win_rate": _metric_decimal(win_rate),
            "turnover": _metric_decimal(turnover),
            "start_equity": _metric_decimal(curve.initial_equity),
            "end_equity": _metric_decimal(curve.final_equity),
            "annualized_return_reason": annualized_reason,
            "volatility_reason": volatility_reason,
            "sharpe_reason": sharpe_reason,
            "metrics_hash": "0" * 64,
        }
        provisional = BacktestMetrics.model_validate(values)
        values["metrics_hash"] = compute_metrics_hash(provisional)
        return BacktestMetrics.model_validate(values)

    @staticmethod
    def _annualized_return(curve: EquityCurve) -> tuple[Decimal | None, str | None]:
        elapsed_seconds = Decimal(str((curve.end - curve.start).total_seconds()))
        if elapsed_seconds <= ZERO:
            return None, "non_positive_market_duration"
        if curve.final_equity <= ZERO:
            return None, "non_positive_final_equity"
        years = elapsed_seconds / (CALENDAR_DAYS_PER_YEAR * SECONDS_PER_DAY)
        try:
            approximate = (
                math.pow(
                    float(curve.final_equity / curve.initial_equity),
                    1.0 / float(years),
                )
                - 1.0
            )
        except (OverflowError, ValueError) as error:
            raise BacktestAnalyticsError(
                "Annualized return exceeded the finite analytics boundary."
            ) from error
        return _finite_decimal(approximate), None

    @staticmethod
    def _max_drawdown(curve: EquityCurve) -> Decimal:
        peak = curve.initial_equity
        maximum_drawdown = ZERO
        for point in curve.points:
            if point.equity > peak:
                peak = point.equity
            drawdown = point.equity / peak - Decimal("1")
            if drawdown < maximum_drawdown:
                maximum_drawdown = drawdown
        return maximum_drawdown

    @staticmethod
    def _daily_returns(points: Sequence[DailyEquityPoint]) -> tuple[Decimal, ...]:
        return tuple(
            current.equity / previous.equity - Decimal("1")
            for previous, current in zip(points, points[1:])
            if previous.equity > ZERO
        )

    @staticmethod
    def _annualized_volatility(
        returns: Sequence[Decimal], unavailable_reason: str | None
    ) -> tuple[Decimal | None, str | None]:
        if unavailable_reason is not None:
            return None, unavailable_reason
        if len(returns) < 2:
            return None, "insufficient_daily_returns"
        deviation = statistics.stdev(float(item) for item in returns)
        value = deviation * math.sqrt(DEFAULT_TRADING_SESSIONS_PER_YEAR)
        return _finite_decimal(value), None

    @staticmethod
    def _sharpe(
        returns: Sequence[Decimal], unavailable_reason: str | None
    ) -> tuple[Decimal | None, str | None]:
        if unavailable_reason is not None:
            return None, unavailable_reason
        if len(returns) < 2:
            return None, "insufficient_daily_returns"
        float_returns = tuple(float(item) for item in returns)
        deviation = statistics.stdev(float_returns)
        if deviation == 0:
            return None, "zero_return_variance"
        value = (
            statistics.mean(float_returns)
            / deviation
            * math.sqrt(DEFAULT_TRADING_SESSIONS_PER_YEAR)
        )
        return _finite_decimal(value), None
