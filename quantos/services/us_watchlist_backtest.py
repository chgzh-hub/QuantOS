"""Deterministic Decimal-only offline research backtest for the 11 US stocks.

Strictly follows QuantOS research and backtesting safety rules:
- Decimal arithmetic only (no float contamination)
- Next-bar open execution (signal at Bar T close fills at Bar T+1 open)
- Adverse slippage (higher on buy, lower on sell) + explicit commission
- Long-only, cash-only, unlevered, whole-share floor sizing
- Identical execution and cost path for both Strategy and Buy-and-Hold Benchmark
- Chronological non-overlapping DEV / VAL / OOS splits with fresh portfolio state
- Fail-closed split guard on unadjusted raw datasets
- Fixed predeclared strategy hypotheses (no parameter optimization)
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from typing import Literal

from quantos.services.us_watchlist_downloader import (
    DEFAULT_US_WATCHLIST_DIR,
    DEFAULT_US_WATCHLIST_SYMBOLS,
)

_TEN_THOUSAND = Decimal("10000")
_HUNDRED = Decimal("100")


@dataclass(frozen=True, slots=True)
class DailyBar:
    trading_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


@dataclass(frozen=True, slots=True)
class StrategyHypothesis:
    symbol: str
    label: str
    fast_window: int
    slow_window: int
    effective_start: date | None = None
    sample_class: Literal["LONG_HORIZON", "POST_RESTRUCTURE", "SHORT_IPO"] = (
        "LONG_HORIZON"
    )


PREDECLARED_HYPOTHESES: dict[str, StrategyHypothesis] = {
    "AAPL": StrategyHypothesis("AAPL", "趋势过滤 SMA(20/120)", 20, 120),
    "MSFT": StrategyHypothesis("MSFT", "中长趋势 SMA(20/60)", 20, 60),
    "GOOGL": StrategyHypothesis("GOOGL", "中长趋势 SMA(20/60)", 20, 60),
    "AMZN": StrategyHypothesis("AMZN", "中长趋势 SMA(20/60)", 20, 60),
    "NVDA": StrategyHypothesis("NVDA", "中长趋势 SMA(20/60)", 20, 60),
    "META": StrategyHypothesis("META", "中长趋势 SMA(20/60)", 20, 60),
    "TSLA": StrategyHypothesis("TSLA", "宽周期趋势 SMA(30/90)", 30, 90),
    "PDD": StrategyHypothesis("PDD", "防御趋势 SMA(20/50)", 20, 50),
    "CRCL": StrategyHypothesis(
        "CRCL",
        "短样本观察 SMA(5/15)",
        5,
        15,
        effective_start=date(2025, 6, 5),
        sample_class="SHORT_IPO",
    ),
    "NBIS": StrategyHypothesis(
        "NBIS",
        "复牌后趋势 SMA(10/30)",
        10,
        30,
        effective_start=date(2024, 10, 21),
        sample_class="POST_RESTRUCTURE",
    ),
    "BRK.B": StrategyHypothesis("BRK.B", "长期压舱石 SMA(50/200)", 50, 200),
}


@dataclass(frozen=True, slots=True)
class SplitSpec:
    name: Literal["DEV", "VAL", "OOS", "OBSERVATION"]
    start: date
    end: date


@dataclass(frozen=True, slots=True)
class RunMetrics:
    total_return_pct: Decimal
    max_drawdown_pct: Decimal
    trades: int
    total_cost: Decimal
    ending_equity: Decimal


@dataclass(frozen=True, slots=True)
class SplitComparison:
    split: SplitSpec
    bars_in_split: int
    strategy: RunMetrics
    benchmark: RunMetrics
    excess_return_pct: Decimal


@dataclass(frozen=True, slots=True)
class SymbolBacktestResult:
    symbol: str
    hypothesis: StrategyHypothesis
    adjustment: Literal["raw", "split"]
    status: Literal["OK", "BLOCKED_RAW_SPLIT", "MISSING_FILE", "INSUFFICIENT_DATA"]
    splits: tuple[SplitComparison, ...]
    note: str | None = None


def _splits_for_hypothesis(hypothesis: StrategyHypothesis) -> tuple[SplitSpec, ...]:
    if hypothesis.sample_class == "SHORT_IPO":
        return (
            SplitSpec("OBSERVATION", date(2025, 6, 5), date(2026, 12, 31)),
        )
    if hypothesis.sample_class == "POST_RESTRUCTURE":
        return (
            SplitSpec("DEV", date(2024, 10, 21), date(2025, 12, 31)),
            SplitSpec("OOS", date(2026, 1, 1), date(2026, 12, 31)),
        )
    return (
        SplitSpec("DEV", date(2020, 7, 27), date(2023, 12, 31)),
        SplitSpec("VAL", date(2024, 1, 1), date(2025, 6, 30)),
        SplitSpec("OOS", date(2025, 7, 1), date(2026, 12, 31)),
    )


def _detect_unadjusted_split(bars: Sequence[DailyBar]) -> str | None:
    for idx in range(1, len(bars)):
        prev_close = bars[idx - 1].close
        curr_close = bars[idx].close
        if prev_close > 0:
            drop = (curr_close - prev_close) / prev_close
            if drop <= Decimal("-0.40"):
                return str(bars[idx].trading_date)
    return None


def _simulate_single_split(
    *,
    bars: Sequence[DailyBar],
    split: SplitSpec,
    mode: Literal["STRATEGY", "BENCHMARK"],
    fast_window: int,
    slow_window: int,
    initial_cash: Decimal,
    slippage_bps: Decimal,
    commission_bps: Decimal,
) -> tuple[int, RunMetrics]:
    """Run one isolated split with point-in-time warmup and next-bar open fills."""
    cash = initial_cash
    shares = Decimal("0")
    pending_target: Literal["LONG", "FLAT"] | None = None
    trades = 0
    total_cost = Decimal("0")
    peak_equity = initial_cash
    max_drawdown = Decimal("0")
    bars_in_split = 0

    slip_rate = slippage_bps / _TEN_THOUSAND
    comm_rate = commission_bps / _TEN_THOUSAND
    closes_so_far: list[Decimal] = []

    for bar in bars:
        if bar.trading_date > split.end:
            break
        in_split = bar.trading_date >= split.start

        if in_split:
            bars_in_split += 1
            # 1. Execute prior bar's pending intent at current bar OPEN only
            if pending_target == "LONG" and shares == 0:
                exec_price = bar.open * (Decimal("1") + slip_rate)
                unit_total = exec_price * (Decimal("1") + comm_rate)
                qty = (cash / unit_total).to_integral_value(rounding=ROUND_DOWN)
                if qty > 0:
                    notional = qty * exec_price
                    commission = notional * comm_rate
                    slippage_cost = qty * (exec_price - bar.open)
                    cash -= notional + commission
                    shares += qty
                    trades += 1
                    total_cost += commission + slippage_cost
            elif pending_target == "FLAT" and shares > 0:
                exec_price = bar.open * (Decimal("1") - slip_rate)
                notional = shares * exec_price
                commission = notional * comm_rate
                slippage_cost = shares * (bar.open - exec_price)
                cash += notional - commission
                shares = Decimal("0")
                trades += 1
                total_cost += commission + slippage_cost
            pending_target = None

        # 2. Observe current bar close (warmup populates history only)
        closes_so_far.append(bar.close)

        if in_split:
            # 3. Mark-to-market equity at bar close
            equity = cash + shares * bar.close
            if equity > peak_equity:
                peak_equity = equity
            if peak_equity > 0:
                dd = (peak_equity - equity) / peak_equity
                if dd > max_drawdown:
                    max_drawdown = dd

            # 4. Generate signal for NEXT bar open (never fills on current bar)
            if mode == "BENCHMARK":
                if shares == 0:
                    pending_target = "LONG"
            else:
                if len(closes_so_far) >= slow_window:
                    fast_sma = sum(
                        closes_so_far[-fast_window:], Decimal("0")
                    ) / Decimal(fast_window)
                    slow_sma = sum(
                        closes_so_far[-slow_window:], Decimal("0")
                    ) / Decimal(slow_window)
                    if fast_sma > slow_sma and shares == 0:
                        pending_target = "LONG"
                    elif fast_sma <= slow_sma and shares > 0:
                        pending_target = "FLAT"

    final_price = (
        closes_so_far[-1] if closes_so_far else Decimal("0")
    )
    ending_equity = cash + shares * final_price
    total_return = (
        ((ending_equity - initial_cash) / initial_cash) * _HUNDRED
        if initial_cash > 0
        else Decimal("0")
    )
    return bars_in_split, RunMetrics(
        total_return_pct=total_return.quantize(Decimal("0.01")),
        max_drawdown_pct=(max_drawdown * _HUNDRED).quantize(Decimal("0.01")),
        trades=trades,
        total_cost=total_cost.quantize(Decimal("0.01")),
        ending_equity=ending_equity.quantize(Decimal("0.01")),
    )


def load_watchlist_bars(
    *,
    symbol: str,
    data_dir: Path = DEFAULT_US_WATCHLIST_DIR,
    timeframe: Literal["1Day", "1Min"] = "1Day",
    adjustment: Literal["raw", "split"] = "raw",
) -> tuple[DailyBar, ...] | None:
    suffix = "" if adjustment == "raw" else f"_{adjustment}"
    path = data_dir / f"{symbol.replace('.', '_')}_{timeframe}{suffix}.json"
    if not path.exists():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    bars: list[DailyBar] = []
    for row in raw.get("bars", []):
        dt = datetime.fromisoformat(row["timestamp"]).date()
        bars.append(
            DailyBar(
                trading_date=dt,
                open=Decimal(row["open"]),
                high=Decimal(row["high"]),
                low=Decimal(row["low"]),
                close=Decimal(row["close"]),
                volume=Decimal(row["volume"]),
            )
        )
    bars.sort(key=lambda item: item.trading_date)
    return tuple(bars)


def run_us_watchlist_backtest(
    *,
    symbols: Sequence[str] = DEFAULT_US_WATCHLIST_SYMBOLS,
    data_dir: Path = DEFAULT_US_WATCHLIST_DIR,
    adjustment: Literal["raw", "split"] = "raw",
    initial_cash: Decimal = Decimal("100000"),
    slippage_bps: Decimal = Decimal("5"),
    commission_bps: Decimal = Decimal("1"),
) -> tuple[SymbolBacktestResult, ...]:
    """Run deterministic offline backtest & benchmark comparison for the watchlist."""
    results: list[SymbolBacktestResult] = []
    for raw_symbol in symbols:
        symbol = raw_symbol.strip().upper()
        hypothesis = PREDECLARED_HYPOTHESES.get(
            symbol,
            StrategyHypothesis(symbol, "默认趋势 SMA(20/60)", 20, 60),
        )
        bars = load_watchlist_bars(
            symbol=symbol,
            data_dir=data_dir,
            adjustment=adjustment,
        )
        if bars is None:
            results.append(
                SymbolBacktestResult(
                    symbol=symbol,
                    hypothesis=hypothesis,
                    adjustment=adjustment,
                    status="MISSING_FILE",
                    splits=(),
                    note="Dataset file not found; run fetch-us-watchlist first.",
                )
            )
            continue

        if hypothesis.effective_start is not None:
            bars = tuple(
                item for item in bars if item.trading_date >= hypothesis.effective_start
            )
        if len(bars) <= hypothesis.slow_window:
            results.append(
                SymbolBacktestResult(
                    symbol=symbol,
                    hypothesis=hypothesis,
                    adjustment=adjustment,
                    status="INSUFFICIENT_DATA",
                    splits=(),
                    note="Bars fewer than slow_window.",
                )
            )
            continue

        if adjustment == "raw":
            split_date = _detect_unadjusted_split(bars)
            if split_date is not None:
                results.append(
                    SymbolBacktestResult(
                        symbol=symbol,
                        hypothesis=hypothesis,
                        adjustment=adjustment,
                        status="BLOCKED_RAW_SPLIT",
                        splits=(),
                        note=(
                            f"Unadjusted split jump detected on {split_date}; "
                            "re-run with --adjustment split."
                        ),
                    )
                )
                continue

        comparisons: list[SplitComparison] = []
        for split in _splits_for_hypothesis(hypothesis):
            strat_bars, strat_metrics = _simulate_single_split(
                bars=bars,
                split=split,
                mode="STRATEGY",
                fast_window=hypothesis.fast_window,
                slow_window=hypothesis.slow_window,
                initial_cash=initial_cash,
                slippage_bps=slippage_bps,
                commission_bps=commission_bps,
            )
            if strat_bars == 0:
                continue
            _, bench_metrics = _simulate_single_split(
                bars=bars,
                split=split,
                mode="BENCHMARK",
                fast_window=hypothesis.fast_window,
                slow_window=hypothesis.slow_window,
                initial_cash=initial_cash,
                slippage_bps=slippage_bps,
                commission_bps=commission_bps,
            )
            comparisons.append(
                SplitComparison(
                    split=split,
                    bars_in_split=strat_bars,
                    strategy=strat_metrics,
                    benchmark=bench_metrics,
                    excess_return_pct=(
                        strat_metrics.total_return_pct - bench_metrics.total_return_pct
                    ).quantize(Decimal("0.01")),
                )
            )

        results.append(
            SymbolBacktestResult(
                symbol=symbol,
                hypothesis=hypothesis,
                adjustment=adjustment,
                status="OK",
                splits=tuple(comparisons),
            )
        )
    return tuple(results)


def render_watchlist_backtest_markdown(
    results: Sequence[SymbolBacktestResult],
    *,
    adjustment: Literal["raw", "split"],
    initial_cash: Decimal,
    slippage_bps: Decimal,
    commission_bps: Decimal,
) -> str:
    """Render an auditable Chinese Markdown research comparison report."""
    adj_desc = (
        "（Alpaca 拆股复权，未包含现金分红再投资）"
        if adjustment == "split"
        else "（未复权原始价格，含拆股标的自动 fail-closed 拦截）"
    )
    header_row = (
        "| 标的 | 预声明策略原型 | 阶段 | 区间 | 策略收益 | 基准收益 | "
        "超额收益 | 策略最大回撤 | 基准最大回撤 | 成交次数 | 交易成本(\\$) |"
    )
    sep_row = (
        "| :--- | :--- | :--- | :--- | ---: | ---: | "
        "---: | ---: | ---: | ---: | ---: |"
    )
    lines = [
        "# QuantOS 美股 11 股确定性研究回测报告（策略 vs 买入持有基准）",
        "",
        "> **安全与免责声明**：本报告为离线确定性研究回测结果，"
        "严禁将其描述为未来收益保证，亦不构成 QuantOS 治理审批或实盘授权。",
        "",
        "## 实验固定假设（全链路 Decimal，无未来函数）",
        f"- **数据复权口径**：`{adjustment}`{adj_desc}",
        f"- **每切分初始资金**：`${initial_cash}`"
        "（纯多头、全现金、无杠杆、向下取整合法股数）",
        "- **成交语义**：Bar T 收盘信号 → Bar T+1 开盘价成交"
        f"（买入滑点 `+{slippage_bps} bps`，卖出滑点 `-{slippage_bps} bps`，"
        f"双边佣金 `{commission_bps} bps`）",
        "- **基准对比**：每个切分均以完全一致的成本模型同步运行"
        "买入持有（Buy & Hold）基准。",
        "",
        "## 分标的、分阶段回测对比表",
        "",
        header_row,
        sep_row,
    ]
    blocked_notes: list[str] = []
    for res in results:
        if res.status != "OK":
            blocked_notes.append(f"- **{res.symbol}**（`{res.status}`）：{res.note}")
            continue
        for cmp in res.splits:
            lines.append(
                f"| `{res.symbol}` | {res.hypothesis.label} | `{cmp.split.name}` | "
                f"{cmp.split.start}..{cmp.split.end} | "
                f"{cmp.strategy.total_return_pct}% | "
                f"{cmp.benchmark.total_return_pct}% | "
                f"{cmp.excess_return_pct}% | -{cmp.strategy.max_drawdown_pct}% | "
                f"-{cmp.benchmark.max_drawdown_pct}% | {cmp.strategy.trades} | "
                f"{cmp.strategy.total_cost} |"
            )
    if blocked_notes:
        lines.extend(["", "## 被安全门禁拦截或跳过的标的", *blocked_notes])
    lines.append("")
    return "\n".join(lines)
