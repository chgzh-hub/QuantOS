"""Deterministic Decimal-only multi-strategy comparison lab for TSLA.

Evaluates 5 predeclared, structurally distinct strategy archetypes against
TSLA Buy-and-Hold under identical execution, slippage, commission, and
chronological split rules (no parameter grid search, no look-ahead bias):
1. Turtle Donchian 20/10 Breakout (Richard Dennis / Curtis Faith)
2. Volatility-Targeted Momentum (AQR / Rob Carver framework)
3. RSI(2) Trend-Filtered Mean Reversion (Larry Connors)
4. Chandelier ATR Trailing-Stop Trend (Chuck LeBeau)
5. QuantOS TSLA Regime-Hybrid V1 (3-regime trend + vol-scaling + 200D bear guard)
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from typing import Literal

from quantos.services.us_watchlist_backtest import (
    DailyBar,
    SplitSpec,
    load_watchlist_bars,
)
from quantos.services.us_watchlist_downloader import DEFAULT_US_WATCHLIST_DIR

_TEN_THOUSAND = Decimal("10000")
_HUNDRED = Decimal("100")
_SQRT_252 = Decimal("15.874507866387544")


@dataclass(frozen=True, slots=True)
class StrategyLabMetrics:
    strategy_id: str
    strategy_name: str
    total_return_pct: Decimal
    max_drawdown_pct: Decimal
    calmar_ratio: Decimal | None
    trades: int
    total_cost: Decimal
    ending_equity: Decimal


@dataclass(frozen=True, slots=True)
class TslaSplitLabResult:
    split: SplitSpec
    bars_in_split: int
    metrics: tuple[StrategyLabMetrics, ...]


def _sma(values: Sequence[Decimal], window: int) -> Decimal | None:
    if len(values) < window:
        return None
    return sum(values[-window:], Decimal("0")) / Decimal(window)


def _atr(bars: Sequence[DailyBar], window: int = 14) -> Decimal | None:
    if len(bars) < window + 1:
        return None
    trs: list[Decimal] = []
    for idx in range(len(bars) - window, len(bars)):
        curr = bars[idx]
        prev_close = bars[idx - 1].close
        tr = max(
            curr.high - curr.low,
            abs(curr.high - prev_close),
            abs(curr.low - prev_close),
        )
        trs.append(tr)
    return sum(trs, Decimal("0")) / Decimal(window)


def _rsi(closes: Sequence[Decimal], window: int = 2) -> Decimal | None:
    if len(closes) < window + 1:
        return None
    gains = Decimal("0")
    losses = Decimal("0")
    for idx in range(len(closes) - window, len(closes)):
        diff = closes[idx] - closes[idx - 1]
        if diff > 0:
            gains += diff
        elif diff < 0:
            losses += -diff
    if losses == 0:
        return Decimal("100")
    if gains == 0:
        return Decimal("0")
    rs = (gains / Decimal(window)) / (losses / Decimal(window))
    return Decimal("100") - (Decimal("100") / (Decimal("1") + rs))


def _annualized_vol(closes: Sequence[Decimal], window: int = 20) -> Decimal | None:
    if len(closes) < window + 1:
        return None
    rets: list[Decimal] = []
    for idx in range(len(closes) - window, len(closes)):
        prev = closes[idx - 1]
        if prev <= 0:
            return None
        rets.append((closes[idx] - prev) / prev)
    mean = sum(rets, Decimal("0")) / Decimal(len(rets))
    var = sum((r - mean) * (r - mean) for r in rets) / Decimal(len(rets))
    if var <= 0:
        return Decimal("0")
    return var.sqrt() * _SQRT_252


def _target_weight_for_strategy(
    *,
    strategy_id: str,
    history: Sequence[DailyBar],
    closes: Sequence[Decimal],
    currently_long: bool,
    chandelier_peak: Decimal | None,
) -> tuple[Decimal, Decimal | None]:
    """Compute target portfolio weight [0, 1] at Bar T close (fills at Bar T+1 open)."""
    bar = history[-1]
    if strategy_id == "BENCHMARK_BH":
        return Decimal("1"), chandelier_peak

    if strategy_id == "TURTLE_DONCHIAN_20_10":
        if len(history) < 21:
            return Decimal("0"), None
        prior_20_high = max(item.high for item in history[-21:-1])
        prior_10_low = min(item.low for item in history[-11:-1])
        if not currently_long and bar.close > prior_20_high:
            return Decimal("1"), None
        if currently_long and bar.close < prior_10_low:
            return Decimal("0"), None
        return (Decimal("1") if currently_long else Decimal("0")), None

    if strategy_id == "VOL_TARGET_MOMENTUM":
        sma100 = _sma(closes, 100)
        vol20 = _annualized_vol(closes, 20)
        if sma100 is None or vol20 is None or len(closes) < 61:
            return Decimal("0"), None
        mom60 = bar.close - closes[-61]
        if mom60 > 0 and bar.close > sma100:
            if vol20 <= Decimal("0.01"):
                return Decimal("1"), None
            weight = min(Decimal("1"), Decimal("0.35") / vol20)
            return weight.quantize(Decimal("0.01")), None
        return Decimal("0"), None

    if strategy_id == "CONNORS_RSI2_PULLBACK":
        sma200 = _sma(closes, 200)
        sma5 = _sma(closes, 5)
        rsi2 = _rsi(closes, 2)
        if sma200 is None or sma5 is None or rsi2 is None:
            return Decimal("0"), None
        if bar.close < sma200:
            return Decimal("0"), None
        if not currently_long and rsi2 < Decimal("15"):
            return Decimal("1"), None
        if currently_long and (bar.close > sma5 or rsi2 > Decimal("70")):
            return Decimal("0"), None
        return (Decimal("1") if currently_long else Decimal("0")), None

    if strategy_id == "CHANDELIER_ATR_TREND":
        sma50 = _sma(closes, 50)
        atr14 = _atr(history, 14)
        if sma50 is None or atr14 is None:
            return Decimal("0"), None
        if not currently_long:
            if bar.close > sma50:
                return Decimal("1"), bar.close
            return Decimal("0"), None
        new_peak = (
            bar.close
            if chandelier_peak is None
            else max(chandelier_peak, bar.close)
        )
        stop_level = new_peak - (Decimal("3.0") * atr14)
        if bar.close < stop_level:
            return Decimal("0"), None
        return Decimal("1"), new_peak

    if strategy_id == "QUANTOS_TSLA_REGIME_HYBRID":
        sma50 = _sma(closes, 50)
        sma200 = _sma(closes, 200)
        vol20 = _annualized_vol(closes, 20)
        if sma50 is None or sma200 is None or vol20 is None or len(history) < 20:
            return Decimal("0"), None
        if bar.close <= sma200:
            return Decimal("0"), None
        donchian_mid = (
            max(item.high for item in history[-20:])
            + min(item.low for item in history[-20:])
        ) / Decimal("2")
        if bar.close > sma50 and bar.close > donchian_mid:
            if vol20 <= Decimal("0.01"):
                return Decimal("1"), None
            weight = min(Decimal("1"), Decimal("0.45") / vol20)
            return max(Decimal("0.40"), weight.quantize(Decimal("0.01"))), None
        return Decimal("0.35"), None

    raise ValueError(f"UNKNOWN_TSLA_STRATEGY:{strategy_id}")


STRATEGY_CATALOG: tuple[tuple[str, str], ...] = (
    ("BENCHMARK_BH", "基准：TSLA 买入持有 (Buy & Hold)"),
    ("TURTLE_DONCHIAN_20_10", "经典海龟突破 Donchian(20/10)"),
    ("VOL_TARGET_MOMENTUM", "AQR 动量 + 35% 目标波动率缩放"),
    ("CONNORS_RSI2_PULLBACK", "Connors RSI(2) 趋势内恐慌回归"),
    ("CHANDELIER_ATR_TREND", "LeBeau 吊灯 ATR(14) 追踪止损"),
    ("QUANTOS_TSLA_REGIME_HYBRID", "QuantOS 定制 TSLA 三态混合策略 V1"),
)


def _simulate_strategy(
    *,
    bars: Sequence[DailyBar],
    split: SplitSpec,
    strategy_id: str,
    strategy_name: str,
    initial_cash: Decimal,
    slippage_bps: Decimal,
    commission_bps: Decimal,
    rebalance_deadband: Decimal = Decimal("0.10"),
) -> tuple[int, StrategyLabMetrics]:
    """Simulate one strategy with next-bar open fills and fractional-free sizing."""
    cash = initial_cash
    shares = Decimal("0")
    pending_weight: Decimal | None = None
    chandelier_peak: Decimal | None = None
    trades = 0
    total_cost = Decimal("0")
    peak_equity = initial_cash
    max_drawdown = Decimal("0")
    bars_in_split = 0

    slip_rate = slippage_bps / _TEN_THOUSAND
    comm_rate = commission_bps / _TEN_THOUSAND
    history: list[DailyBar] = []
    closes: list[Decimal] = []

    for bar in bars:
        if bar.trading_date > split.end:
            break
        in_split = bar.trading_date >= split.start

        if in_split:
            bars_in_split += 1
            if pending_weight is not None:
                equity_at_open = cash + shares * bar.open
                current_weight = (
                    (shares * bar.open) / equity_at_open
                    if equity_at_open > 0
                    else Decimal("0")
                )
                should_rebalance = (
                    (pending_weight == 0 and shares > 0)
                    or (pending_weight > 0 and shares == 0)
                    or abs(pending_weight - current_weight) >= rebalance_deadband
                )
                if should_rebalance:
                    if pending_weight == 0 and shares > 0:
                        exec_price = bar.open * (Decimal("1") - slip_rate)
                        notional = shares * exec_price
                        commission = notional * comm_rate
                        slip_cost = shares * (bar.open - exec_price)
                        cash += notional - commission
                        shares = Decimal("0")
                        trades += 1
                        total_cost += commission + slip_cost
                    else:
                        target_dollars = equity_at_open * pending_weight
                        current_dollars = shares * bar.open
                        diff_dollars = target_dollars - current_dollars
                        if diff_dollars > 0:
                            exec_price = bar.open * (Decimal("1") + slip_rate)
                            unit_total = exec_price * (Decimal("1") + comm_rate)
                            affordable = min(cash, diff_dollars)
                            qty = (affordable / unit_total).to_integral_value(
                                rounding=ROUND_DOWN
                            )
                            if qty > 0:
                                notional = qty * exec_price
                                commission = notional * comm_rate
                                slip_cost = qty * (exec_price - bar.open)
                                cash -= notional + commission
                                shares += qty
                                trades += 1
                                total_cost += commission + slip_cost
                        elif diff_dollars < 0 and shares > 0:
                            exec_price = bar.open * (Decimal("1") - slip_rate)
                            sell_qty = min(
                                shares,
                                ((-diff_dollars) / bar.open).to_integral_value(
                                    rounding=ROUND_DOWN
                                ),
                            )
                            if sell_qty > 0:
                                notional = sell_qty * exec_price
                                commission = notional * comm_rate
                                slip_cost = sell_qty * (bar.open - exec_price)
                                cash += notional - commission
                                shares -= sell_qty
                                trades += 1
                                total_cost += commission + slip_cost
                pending_weight = None

        history.append(bar)
        closes.append(bar.close)

        if in_split:
            equity = cash + shares * bar.close
            if equity > peak_equity:
                peak_equity = equity
            if peak_equity > 0:
                dd = (peak_equity - equity) / peak_equity
                if dd > max_drawdown:
                    max_drawdown = dd

            pending_weight, chandelier_peak = _target_weight_for_strategy(
                strategy_id=strategy_id,
                history=history,
                closes=closes,
                currently_long=shares > 0,
                chandelier_peak=chandelier_peak,
            )

    final_close = closes[-1] if closes else Decimal("0")
    ending_equity = cash + shares * final_close
    total_return_pct = (
        ((ending_equity - initial_cash) / initial_cash) * _HUNDRED
        if initial_cash > 0
        else Decimal("0")
    )
    dd_pct = max_drawdown * _HUNDRED
    calmar = (
        (total_return_pct / dd_pct).quantize(Decimal("0.01"))
        if dd_pct > Decimal("0.01")
        else None
    )
    return bars_in_split, StrategyLabMetrics(
        strategy_id=strategy_id,
        strategy_name=strategy_name,
        total_return_pct=total_return_pct.quantize(Decimal("0.01")),
        max_drawdown_pct=dd_pct.quantize(Decimal("0.01")),
        calmar_ratio=calmar,
        trades=trades,
        total_cost=total_cost.quantize(Decimal("0.01")),
        ending_equity=ending_equity.quantize(Decimal("0.01")),
    )


def run_tsla_strategy_comparison(
    *,
    data_dir: Path = DEFAULT_US_WATCHLIST_DIR,
    adjustment: Literal["split"] = "split",
    initial_cash: Decimal = Decimal("100000"),
    slippage_bps: Decimal = Decimal("5"),
    commission_bps: Decimal = Decimal("1"),
) -> tuple[TslaSplitLabResult, ...]:
    """Run all predeclared strategies on TSLA split-adjusted history."""
    bars = load_watchlist_bars(
        symbol="TSLA",
        data_dir=data_dir,
        adjustment=adjustment,
    )
    if bars is None or len(bars) < 220:
        raise FileNotFoundError(
            "TSLA_1Day_split.json missing or insufficient (< 220 bars); "
            "run fetch-us-watchlist --adjustment split first."
        )

    splits = (
        SplitSpec("DEV", date(2020, 7, 27), date(2023, 12, 31)),
        SplitSpec("VAL", date(2024, 1, 1), date(2025, 6, 30)),
        SplitSpec("OOS", date(2025, 7, 1), date(2026, 12, 31)),
        SplitSpec("OBSERVATION", date(2020, 7, 27), date(2026, 12, 31)),
    )

    results: list[TslaSplitLabResult] = []
    for split in splits:
        split_metrics: list[StrategyLabMetrics] = []
        bars_count = 0
        for strategy_id, strategy_name in STRATEGY_CATALOG:
            bars_count, metrics = _simulate_strategy(
                bars=bars,
                split=split,
                strategy_id=strategy_id,
                strategy_name=strategy_name,
                initial_cash=initial_cash,
                slippage_bps=slippage_bps,
                commission_bps=commission_bps,
            )
            split_metrics.append(metrics)
        results.append(
            TslaSplitLabResult(
                split=split,
                bars_in_split=bars_count,
                metrics=tuple(split_metrics),
            )
        )
    return tuple(results)


def render_tsla_comparison_markdown(
    results: Sequence[TslaSplitLabResult],
    *,
    initial_cash: Decimal,
    slippage_bps: Decimal,
    commission_bps: Decimal,
) -> str:
    """Render auditable TSLA multi-strategy Markdown comparison report."""
    lines = [
        "# TSLA（特斯拉）五大经典与定制量化策略横向回测对比报告",
        "",
        "> **研究诚信与安全声明**：由于 `2025-07-01..2026-12-22` 已在前序研究观测，"
        "本报告中该区间属于**已观测历史验证期**，不得再称为严格未见 OOS。"
        "所有策略参数均事前固定、未做网格寻优；历史表现不代表或保证未来收益。",
        "",
        "## 统一实验条件（全链路 Decimal，无未来函数）",
        "- **标的与数据**：`TSLA`（Alpaca 拆股复权 `1Day`，`2020-07-27..2026-12-22`）",
        f"- **初始资金**：每阶段独立 `${initial_cash}`（纯多头、全现金、无杠杆）",
        "- **撮合与成本**：Bar T 收盘产生目标仓位 → Bar T+1 开盘价成交"
        f"（滑点 `±{slippage_bps} bps`，佣金 `{commission_bps} bps`）",
        "",
    ]
    label_map = {
        "DEV": "阶段 1：DEV（2020-07-27..2023-12-31，含 2021 暴涨与 2022 暴跌）",
        "VAL": "阶段 2：VAL（2024-01-01..2025-06-30，宽幅震荡与反弹）",
        "OOS": "阶段 3：已观测验证期（2025-07-01..2026-12-22）",
        "OBSERVATION": "全周期汇总（2020-07-27..2026-12-22，超 6.4 年复利对比）",
    }
    header = (
        "| 策略 | 总收益 | 最大回撤 | 收益/回撤比 | 成交次数 | "
        "交易成本(\\$) | 期末净值(\\$) |"
    )
    sep = "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |"

    for split_res in results:
        title = label_map.get(split_res.split.name, split_res.split.name)
        lines.extend([f"## {title}", "", header, sep])
        for m in split_res.metrics:
            calmar_str = str(m.calmar_ratio) if m.calmar_ratio is not None else "-"
            lines.append(
                f"| {m.strategy_name} | {m.total_return_pct}% | "
                f"-{m.max_drawdown_pct}% | {calmar_str} | {m.trades} | "
                f"{m.total_cost} | {m.ending_equity} |"
            )
        lines.append("")
    return "\n".join(lines)
