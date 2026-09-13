"""Pre-registered signal-persistence runtime for synthetic contract tests."""

from dataclasses import dataclass
from decimal import Decimal

from pydantic import Field, StrictInt

from quantos.backtest import BacktestContext, BacktestStrategy
from quantos.core.enums import Side
from quantos.core.models import Bar
from quantos.data.snapshot import InstrumentKey
from quantos.strategy.research.target_percent import _emit_target
from quantos.strategy.runtime import StrategyParameters

ZERO = Decimal("0")
ONE = Decimal("1")


class PersistentTrendFilterParameters(StrategyParameters):
    """The sole variable is confirmation_bars; the other fields are frozen."""

    sma_period: StrictInt = Field(gt=1)
    target_percent: Decimal = Field(ge=ZERO, le=ONE)
    confirmation_bars: StrictInt = Field(ge=1, le=3)


@dataclass(slots=True)
class _InstrumentPersistenceState:
    confirmed_on: bool = False
    pending_on: bool | None = None
    consecutive: int = 0


class PersistentTrendFilterResearch:
    """Confirm a changed raw SMA regime on N consecutive evaluation callbacks."""

    def __init__(self, parameters: PersistentTrendFilterParameters) -> None:
        self.parameters = parameters
        self._states: dict[tuple[str, str], _InstrumentPersistenceState] = {}

    async def on_start(self, context: BacktestContext) -> None:
        self._states.clear()

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        instrument = InstrumentKey(symbol=bar.symbol, exchange=bar.exchange)
        sma = context.indicators.sma(instrument, self.parameters.sma_period)
        if not sma.ready:
            return
        assert sma.value is not None
        state = self._states.setdefault(
            (bar.symbol, bar.exchange), _InstrumentPersistenceState()
        )
        raw_on = bar.close > sma.value
        if raw_on == state.confirmed_on:
            state.pending_on = None
            state.consecutive = 0
            return
        if state.pending_on == raw_on:
            state.consecutive += 1
        else:
            state.pending_on = raw_on
            state.consecutive = 1
        if state.consecutive < self.parameters.confirmation_bars:
            return
        state.confirmed_on = raw_on
        state.pending_on = None
        state.consecutive = 0
        if raw_on:
            _emit_target(
                context,
                bar,
                target_percent=self.parameters.target_percent,
                side=Side.BUY,
                reason="PERSISTENT_CLOSE_ABOVE_VISIBLE_SMA_TARGET_PERCENT",
            )
        else:
            _emit_target(
                context,
                bar,
                target_percent=ZERO,
                side=Side.SELL,
                reason="PERSISTENT_CLOSE_AT_OR_BELOW_VISIBLE_SMA_TARGET_FLAT",
            )

    async def on_finish(self, context: BacktestContext) -> None:
        return None


def persistent_trend_filter_factory(
    parameters: StrategyParameters,
) -> BacktestStrategy:
    if not isinstance(parameters, PersistentTrendFilterParameters):
        raise TypeError("Persistent trend filter requires its governed parameters")
    return PersistentTrendFilterResearch(parameters)
