"""Mechanism benchmark executed through the normal governed backtest path."""

from decimal import Decimal

from pydantic import Field

from quantos.backtest import BacktestContext, BacktestStrategy
from quantos.core.enums import OrderIntentType, OrderType, Side, SignalType
from quantos.core.models import Bar, OrderIntent, Signal
from quantos.data.snapshot import InstrumentKey
from quantos.strategy.runtime import StrategyParameters


class BuyAndHoldParameters(StrategyParameters):
    """Fixed benchmark quantity; this is not capital optimization."""

    quantity: Decimal = Field(gt=Decimal("0"))


class BuyAndHoldBenchmark:
    """Submit one fixed BUY per scoped Instrument and hold to the end."""

    def __init__(self, parameters: BuyAndHoldParameters) -> None:
        self.parameters = parameters
        self._submitted: set[tuple[str, str]] = set()

    async def on_start(self, context: BacktestContext) -> None:
        return None

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        identity = (bar.symbol, bar.exchange)
        instrument = InstrumentKey(symbol=bar.symbol, exchange=bar.exchange)
        if identity in self._submitted:
            return
        if context.get_position(bar.symbol, bar.exchange) is not None:
            return
        if context.orders.has_pending(instrument, Side.BUY):
            return
        _emit_buy(context, bar, self.parameters.quantity)
        self._submitted.add(identity)

    async def on_finish(self, context: BacktestContext) -> None:
        return None


def _emit_buy(context: BacktestContext, bar: Bar, quantity: Decimal) -> None:
    context.emit_signal(
        Signal(
            strategy_id=str(context.strategy_id),
            strategy_version=context.strategy_version,
            symbol=bar.symbol,
            timestamp=bar.timestamp,
            signal_type=SignalType.BUY,
            value=quantity,
            reason="FIXED_QUANTITY_BENCHMARK_ENTRY",
        )
    )
    context.emit_order_intent(
        OrderIntent(
            strategy_id=str(context.strategy_id),
            symbol=bar.symbol,
            side=Side.BUY,
            order_type=OrderType.MARKET,
            intent_type=OrderIntentType.QUANTITY,
            quantity=quantity,
            created_at=bar.timestamp,
        )
    )


def buy_and_hold_factory(parameters: StrategyParameters) -> BacktestStrategy:
    if not isinstance(parameters, BuyAndHoldParameters):
        raise TypeError("Buy-and-hold requires BuyAndHoldParameters")
    return BuyAndHoldBenchmark(parameters)
