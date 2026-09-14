"""Independent minimum-holding research runtime for M1-24."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Self

from pydantic import StrictInt, model_validator

from quantos.backtest import BacktestContext, BacktestStrategy
from quantos.core.enums import Side
from quantos.core.models import Bar
from quantos.data.snapshot import InstrumentKey
from quantos.strategy.research.target_percent import _emit_target
from quantos.strategy.runtime import StrategyParameters

ZERO = Decimal("0")
ONE = Decimal("1")
HOLDING_CANDIDATES = frozenset({0, 2, 3})


class HoldingConstraintParameters(StrategyParameters):
    """Freeze every dimension except the bounded minimum holding count."""

    sma_period: StrictInt
    target_percent: Decimal
    minimum_holding_bars: StrictInt

    @model_validator(mode="after")
    def validate_frozen_parameters(self) -> Self:
        if self.sma_period != 5 or self.target_percent != ONE:
            raise ValueError("Holding Constraint baseline parameters changed.")
        if self.minimum_holding_bars not in HOLDING_CANDIDATES:
            raise ValueError("minimum_holding_bars must be exactly one of {0,2,3}.")
        return self


@dataclass(slots=True)
class _InstrumentHoldingState:
    filled_position_observed: bool = False
    formal_post_entry_bars: int = 0
    suppressed_exit_count: int = 0


class HoldingConstraintTrendFilterResearch:
    """Gate baseline exits until the filled position has matured."""

    def __init__(self, parameters: HoldingConstraintParameters) -> None:
        self.parameters = parameters
        self._states: dict[tuple[str, str], _InstrumentHoldingState] = {}

    async def on_start(self, context: BacktestContext) -> None:
        self._states.clear()

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        instrument = InstrumentKey(symbol=bar.symbol, exchange=bar.exchange)
        sma = context.indicators.sma(instrument, self.parameters.sma_period)
        if not sma.ready:
            return
        assert sma.value is not None
        identity = (bar.symbol, bar.exchange)
        state = self._states.setdefault(identity, _InstrumentHoldingState())
        position = context.get_position(bar.symbol, bar.exchange)
        raw_on = bar.close > sma.value

        if position is None:
            if state.filled_position_observed:
                state.filled_position_observed = False
                state.formal_post_entry_bars = 0
            if raw_on:
                _emit_target(
                    context,
                    bar,
                    target_percent=self.parameters.target_percent,
                    side=Side.BUY,
                    reason="HOLDING_CONSTRAINT_BASELINE_ENTRY",
                )
            return

        if state.filled_position_observed:
            state.formal_post_entry_bars += 1
        else:
            state.filled_position_observed = True
            state.formal_post_entry_bars = 0

        if raw_on:
            return
        if state.formal_post_entry_bars < self.parameters.minimum_holding_bars:
            state.suppressed_exit_count += 1
            return
        _emit_target(
            context,
            bar,
            target_percent=ZERO,
            side=Side.SELL,
            reason="HOLDING_CONSTRAINT_ELIGIBLE_BASELINE_EXIT",
        )

    def formal_post_entry_bars(self, symbol: str, exchange: str) -> int:
        state = self._states.get((symbol, exchange))
        return 0 if state is None else state.formal_post_entry_bars

    def suppressed_exit_count(self, symbol: str, exchange: str) -> int:
        state = self._states.get((symbol, exchange))
        return 0 if state is None else state.suppressed_exit_count

    async def on_finish(self, context: BacktestContext) -> None:
        return None


def holding_constraint_factory(
    parameters: StrategyParameters,
) -> BacktestStrategy:
    if not isinstance(parameters, HoldingConstraintParameters):
        raise TypeError("Holding Constraint requires its governed parameters.")
    return HoldingConstraintTrendFilterResearch(parameters)
