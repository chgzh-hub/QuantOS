"""Full synthetic TARGET_PERCENT risk/sizing/execution/accounting tests."""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from quantos.backtest import (
    BacktestContext,
    BacktestEngine,
    BacktestExecution,
    BacktestStrategy,
    CommissionModelType,
    CommissionSpec,
    ExecutionCostConfig,
    SlippageModelType,
    SlippageSpec,
)
from quantos.core.enums import (
    OrderIntentType,
    OrderType,
    PositionSizingMode,
    PositionSizingStatus,
    Side,
    Timeframe,
)
from quantos.core.models import Bar, OrderIntent, StrategyVersion
from quantos.strategy.research import (
    FullyInvestedBuyAndHoldBenchmark,
    FullyInvestedBuyAndHoldParameters,
    SimpleTrendFilterTargetPercentParameters,
    SimpleTrendFilterTargetPercentResearch,
)
from tests.unit.backtest.helpers import (
    NoOpStrategy,
    make_config,
    make_run_input,
    make_strategy_version,
    snapshot_fixture,
)

UTC = timezone.utc
START = datetime(2026, 2, 2, 2, tzinfo=UTC)


def bars(prices: tuple[str, ...]) -> tuple[Bar, ...]:
    return tuple(
        Bar(
            symbol="TEST_A",
            exchange="TESTEX",
            timestamp=START + timedelta(days=index),
            open=Decimal(price),
            high=Decimal(price),
            low=Decimal(price),
            close=Decimal(price),
            volume=Decimal("1000"),
            timeframe=Timeframe.ONE_DAY,
        )
        for index, price in enumerate(prices)
    )


class TargetOnce(NoOpStrategy):
    def __init__(self, version: StrategyVersion, target: Decimal = Decimal("1")):
        self._version = version
        self._target = target
        self._emitted = False

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        if self._emitted:
            return
        context.emit_order_intent(
            OrderIntent(
                strategy_id=str(self._version.strategy_id),
                symbol=bar.symbol,
                side=Side.BUY,
                order_type=OrderType.MARKET,
                intent_type=OrderIntentType.TARGET_PERCENT,
                target_percent=self._target,
                created_at=bar.timestamp,
            )
        )
        self._emitted = True


def execute(
    tmp_path: Path,
    strategy: BacktestStrategy,
    version: StrategyVersion,
    market_bars: tuple[Bar, ...],
    *,
    initial_cash: Decimal = Decimal("1000"),
    costs: ExecutionCostConfig | None = None,
) -> BacktestExecution:
    end = market_bars[-1].timestamp + timedelta(days=1)
    fixture = snapshot_fixture(
        tmp_path,
        bars=market_bars,
        start=market_bars[0].timestamp - timedelta(hours=1),
        end=end,
        lot_size=Decimal("1"),
    )
    config = make_config(
        start=market_bars[0].timestamp - timedelta(hours=1),
        end=end,
        initial_cash=initial_cash,
        base_currency="USD",
        execution_costs=costs or ExecutionCostConfig.zero(),
        position_sizing_mode=PositionSizingMode.TARGET_PERCENT,
        position_sizing_version=1,
    )
    return asyncio.run(
        BacktestEngine(fixture.provider).execute(
            run_input=make_run_input(version, fixture.snapshot, config),
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=strategy,
        )
    )


def test_target_is_sized_at_t_plus_one_gap_up_price_not_signal_price(
    tmp_path: Path,
) -> None:
    version = make_strategy_version()
    result = execute(
        tmp_path,
        TargetOnce(version),
        version,
        bars(("100", "120")),
    )

    assert result.trades[0].trade.timestamp == START + timedelta(days=1)
    assert result.trades[0].trade.price == Decimal("120")
    assert result.trades[0].trade.quantity == Decimal("8")
    assert result.position_sizing_decisions[0].reference_price == Decimal("120")
    assert result.final_portfolio.cash == Decimal("40")


def test_target_is_sized_at_t_plus_one_gap_down_price(tmp_path: Path) -> None:
    version = make_strategy_version()
    result = execute(
        tmp_path,
        TargetOnce(version),
        version,
        bars(("100", "80")),
    )

    assert result.trades[0].trade.price == Decimal("80")
    assert result.trades[0].trade.quantity == Decimal("12")
    assert result.final_portfolio.cash == Decimal("40")


def test_full_pipeline_applies_slippage_commission_and_exact_cash_guard(
    tmp_path: Path,
) -> None:
    version = make_strategy_version()
    costs = ExecutionCostConfig(
        commission=CommissionSpec(
            model_type=CommissionModelType.PROPORTIONAL,
            rate=Decimal("0.01"),
        ),
        slippage=SlippageSpec(
            model_type=SlippageModelType.BPS,
            bps=Decimal("100"),
        ),
    )
    result = execute(
        tmp_path,
        TargetOnce(version),
        version,
        bars(("90", "100")),
        costs=costs,
    )

    assert result.risk_decisions[0].decision.value == "pass"
    assert result.position_sizing_decisions[0].simulated_price == Decimal("101")
    assert result.trades[0].trade.quantity == Decimal("9")
    assert result.trades[0].trade.commission == Decimal("9.09")
    assert result.final_portfolio.cash == Decimal("81.91")
    assert result.final_portfolio.cash >= Decimal("0")


def test_fully_invested_benchmark_uses_capital_not_one_share(tmp_path: Path) -> None:
    version = make_strategy_version()
    runtime = FullyInvestedBuyAndHoldBenchmark(FullyInvestedBuyAndHoldParameters())
    result = execute(
        tmp_path,
        runtime,
        version,
        bars(("100", "101", "102")),
        initial_cash=Decimal("10000"),
    )

    assert result.trades[0].trade.quantity == Decimal("99")
    assert result.trades[0].trade.quantity != Decimal("1")
    assert result.final_portfolio.cash == Decimal("1")
    assert len(result.position_sizing_decisions) == 1


def test_target_percent_trend_enters_and_exits_through_normal_path(
    tmp_path: Path,
) -> None:
    version = make_strategy_version()
    runtime = SimpleTrendFilterTargetPercentResearch(
        SimpleTrendFilterTargetPercentParameters(
            sma_period=2,
            target_percent=Decimal("1"),
        )
    )
    result = execute(
        tmp_path,
        runtime,
        version,
        bars(("100", "110", "120", "90", "80")),
    )

    assert [item.trade.side for item in result.trades] == [Side.BUY, Side.SELL]
    assert [item.trade.quantity for item in result.trades] == [
        Decimal("8"),
        Decimal("8"),
    ]
    assert [item.status for item in result.position_sizing_decisions] == [
        PositionSizingStatus.EXECUTE,
        PositionSizingStatus.LIQUIDATE,
    ]
    assert result.final_portfolio.positions == ()


def test_same_target_input_is_deterministic_but_run_ids_remain_distinct(
    tmp_path: Path,
) -> None:
    market_bars = bars(("100", "120"))
    end = market_bars[-1].timestamp + timedelta(days=1)
    fixture = snapshot_fixture(
        tmp_path,
        bars=market_bars,
        start=market_bars[0].timestamp - timedelta(hours=1),
        end=end,
        lot_size=Decimal("1"),
    )
    version = make_strategy_version()
    config = make_config(
        start=market_bars[0].timestamp - timedelta(hours=1),
        end=end,
        initial_cash=Decimal("1000"),
        base_currency="USD",
        position_sizing_mode=PositionSizingMode.TARGET_PERCENT,
        position_sizing_version=1,
    )
    first_input = make_run_input(version, fixture.snapshot, config)
    second_input = make_run_input(version, fixture.snapshot, config)
    first = asyncio.run(
        BacktestEngine(fixture.provider).execute(
            run_input=first_input,
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=TargetOnce(version),
        )
    )
    second = asyncio.run(
        BacktestEngine(fixture.provider).execute(
            run_input=second_input,
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=TargetOnce(version),
        )
    )

    assert first.result.run_id != second.result.run_id
    assert first.result.input_hash == second.result.input_hash
    assert first.result.result_hash == second.result.result_hash
    assert first.position_sizing_decisions[0].model_dump(exclude={"intent_id"}) == (
        second.position_sizing_decisions[0].model_dump(exclude={"intent_id"})
    )
