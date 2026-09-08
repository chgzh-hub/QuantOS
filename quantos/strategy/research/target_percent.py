"""Target-percent research runtimes with new immutable identities."""

from decimal import Decimal

from pydantic import Field, StrictInt

from quantos.backtest import BacktestContext, BacktestStrategy
from quantos.core.enums import OrderIntentType, OrderType, Side, SignalType
from quantos.core.models import Bar, OrderIntent, Signal
from quantos.data.snapshot import InstrumentKey
from quantos.strategy.runtime import StrategyParameters

ZERO = Decimal("0")
ONE = Decimal("1")


class FullyInvestedBuyAndHoldParameters(StrategyParameters):
    """The first release has no tunable parameter: its target is exactly one."""


class FullyInvestedBuyAndHoldBenchmark:
    """Request 100% allocation once, then hold without dividend reinvestment."""

    def __init__(self, parameters: FullyInvestedBuyAndHoldParameters) -> None:
        self.parameters = parameters
        self._submitted: set[tuple[str, str]] = set()

    async def on_start(self, context: BacktestContext) -> None:
        return None

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        identity = (bar.symbol, bar.exchange)
        if identity in self._submitted:
            return
        if context.get_position(bar.symbol, bar.exchange) is not None:
            return
        _emit_target(
            context,
            bar,
            target_percent=ONE,
            side=Side.BUY,
            reason=("FULLY_INVESTED_BENCHMARK_ENTRY"),
        )
        self._submitted.add(identity)

    async def on_finish(self, context: BacktestContext) -> None:
        return None


class SimpleTrendFilterTargetPercentParameters(StrategyParameters):
    """Unambiguous SMA and allocation parameters for the new runtime."""

    sma_period: StrictInt = Field(gt=1)
    target_percent: Decimal = Field(ge=ZERO, le=ONE)


class SimpleTrendFilterTargetPercentResearch:
    """Use target allocation for entry and target zero for exit."""

    def __init__(self, parameters: SimpleTrendFilterTargetPercentParameters) -> None:
        self.parameters = parameters

    async def on_start(self, context: BacktestContext) -> None:
        return None

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        instrument = InstrumentKey(symbol=bar.symbol, exchange=bar.exchange)
        sma = context.indicators.sma(instrument, self.parameters.sma_period)
        if not sma.ready:
            return
        assert sma.value is not None
        position = context.get_position(bar.symbol, bar.exchange)
        if position is None and bar.close > sma.value:
            _emit_target(
                context,
                bar,
                target_percent=self.parameters.target_percent,
                side=Side.BUY,
                reason="CLOSE_ABOVE_VISIBLE_SMA_TARGET_PERCENT",
            )
        elif position is not None and bar.close <= sma.value:
            _emit_target(
                context,
                bar,
                target_percent=ZERO,
                side=Side.SELL,
                reason="CLOSE_AT_OR_BELOW_VISIBLE_SMA_TARGET_FLAT",
            )

    async def on_finish(self, context: BacktestContext) -> None:
        return None


def _emit_target(
    context: BacktestContext,
    bar: Bar,
    *,
    target_percent: Decimal,
    side: Side,
    reason: str,
) -> None:
    context.emit_signal(
        Signal(
            strategy_id=str(context.strategy_id),
            strategy_version=context.strategy_version,
            symbol=bar.symbol,
            timestamp=bar.timestamp,
            signal_type=SignalType.TARGET_PERCENT,
            value=target_percent,
            reason=reason,
        )
    )
    context.emit_order_intent(
        OrderIntent(
            strategy_id=str(context.strategy_id),
            symbol=bar.symbol,
            side=side,
            order_type=OrderType.MARKET,
            intent_type=OrderIntentType.TARGET_PERCENT,
            target_percent=target_percent,
            created_at=bar.timestamp,
        )
    )


def fully_invested_buy_and_hold_factory(
    parameters: StrategyParameters,
) -> BacktestStrategy:
    if not isinstance(parameters, FullyInvestedBuyAndHoldParameters):
        raise TypeError(
            "Fully invested benchmark requires FullyInvestedBuyAndHoldParameters"
        )
    return FullyInvestedBuyAndHoldBenchmark(parameters)


def simple_trend_filter_target_percent_factory(
    parameters: StrategyParameters,
) -> BacktestStrategy:
    if not isinstance(parameters, SimpleTrendFilterTargetPercentParameters):
        raise TypeError(
            "Target-percent trend requires SimpleTrendFilterTargetPercentParameters"
        )
    return SimpleTrendFilterTargetPercentResearch(parameters)
