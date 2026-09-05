"""Transparent price-above-SMA research hypothesis runtime."""

from decimal import Decimal

from pydantic import Field, StrictInt

from quantos.backtest import BacktestContext, BacktestStrategy
from quantos.core.enums import OrderIntentType, OrderType, Side, SignalType
from quantos.core.models import Bar, OrderIntent, Signal
from quantos.data.snapshot import InstrumentKey
from quantos.strategy.runtime import StrategyParameters


class SimpleTrendFilterParameters(StrategyParameters):
    """Two fixed behavior parameters with no optimization facility."""

    sma_period: StrictInt = Field(gt=1)
    quantity: Decimal = Field(gt=Decimal("0"))


class SimpleTrendFilterResearch:
    """Hold long only while current close is above its visible SMA."""

    def __init__(self, parameters: SimpleTrendFilterParameters) -> None:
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
        if position is None:
            if bar.close > sma.value and not context.orders.has_pending(
                instrument, Side.BUY
            ):
                _emit(context, bar, Side.BUY, self.parameters.quantity)
            return
        if bar.close <= sma.value and not context.orders.has_pending(
            instrument, Side.SELL
        ):
            _emit(context, bar, Side.SELL, position.quantity)

    async def on_finish(self, context: BacktestContext) -> None:
        return None


def _emit(
    context: BacktestContext,
    bar: Bar,
    side: Side,
    quantity: Decimal,
) -> None:
    signal_type = SignalType.BUY if side is Side.BUY else SignalType.SELL
    context.emit_signal(
        Signal(
            strategy_id=str(context.strategy_id),
            strategy_version=context.strategy_version,
            symbol=bar.symbol,
            timestamp=bar.timestamp,
            signal_type=signal_type,
            value=quantity,
            reason=(
                "CLOSE_ABOVE_VISIBLE_SMA"
                if side is Side.BUY
                else "CLOSE_AT_OR_BELOW_VISIBLE_SMA"
            ),
        )
    )
    context.emit_order_intent(
        OrderIntent(
            strategy_id=str(context.strategy_id),
            symbol=bar.symbol,
            side=side,
            order_type=OrderType.MARKET,
            intent_type=OrderIntentType.QUANTITY,
            quantity=quantity,
            created_at=bar.timestamp,
        )
    )


def simple_trend_filter_factory(parameters: StrategyParameters) -> BacktestStrategy:
    if not isinstance(parameters, SimpleTrendFilterParameters):
        raise TypeError("Trend filter requires SimpleTrendFilterParameters")
    return SimpleTrendFilterResearch(parameters)
