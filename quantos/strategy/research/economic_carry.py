"""Corporate-action-blind exit-continuity research runtime for M1-42."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Self

from pydantic import Field, StrictInt, model_validator

from quantos.backtest import BacktestContext, BacktestStrategy
from quantos.core.enums import Side
from quantos.core.models import Bar
from quantos.data.snapshot import InstrumentKey
from quantos.strategy.research.target_percent import _emit_target
from quantos.strategy.runtime import StrategyParameters

ZERO = Decimal("0")
ONE = Decimal("1")
FORMAL_ECONOMIC_CARRY_CANDIDATES = (0, 1, 2)
EconomicCarryState = Literal["ON", "OFF"]


class EconomicCarryParameters(StrategyParameters):
    """Allow one non-negative exit grace while freezing visible SMA5."""

    sma_period: StrictInt
    exit_continuity_grace_bars: StrictInt = Field(ge=0)

    @model_validator(mode="after")
    def validate_frozen_parameters(self) -> Self:
        if self.sma_period != 5:
            raise ValueError("Economic Carry SMA period must remain five.")
        return self


@dataclass(slots=True)
class _InstrumentExitContinuityState:
    strategy_state: EconomicCarryState = "OFF"
    consecutive_raw_off_count: int = 0
    exit_deferral_count: int = 0
    deferred_exit_bar_count: int = 0


class EconomicCarryTrendFilterResearch:
    """Delay only an existing ON state's exit using visible prices and SMA5."""

    def __init__(self, parameters: EconomicCarryParameters) -> None:
        self.parameters = parameters
        self._states: dict[tuple[str, str], _InstrumentExitContinuityState] = {}

    async def on_start(self, context: BacktestContext) -> None:
        self._states.clear()

    def state_for(self, symbol: str, exchange: str) -> EconomicCarryState:
        return self._state(symbol, exchange).strategy_state

    def consecutive_raw_off_count(self, symbol: str, exchange: str) -> int:
        return self._state(symbol, exchange).consecutive_raw_off_count

    def exit_deferral_count(self, symbol: str, exchange: str) -> int:
        return self._state(symbol, exchange).exit_deferral_count

    def deferred_exit_bar_count(self, symbol: str, exchange: str) -> int:
        return self._state(symbol, exchange).deferred_exit_bar_count

    def next_state(
        self,
        *,
        state: EconomicCarryState,
        consecutive_raw_off_count: int,
        raw_on: bool,
    ) -> tuple[EconomicCarryState, int, bool]:
        """Return next state, next counter, and whether one exit was deferred."""
        if state == "OFF":
            return ("ON", 0, False) if raw_on else ("OFF", 0, False)
        if raw_on:
            return "ON", 0, False
        next_count = consecutive_raw_off_count + 1
        if next_count > self.parameters.exit_continuity_grace_bars:
            return "OFF", 0, False
        return "ON", next_count, True

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        instrument = InstrumentKey(symbol=bar.symbol, exchange=bar.exchange)
        sma = context.indicators.sma(instrument, self.parameters.sma_period)
        if not sma.ready:
            return
        assert sma.value is not None
        identity = (bar.symbol, bar.exchange)
        state = self._states.setdefault(identity, _InstrumentExitContinuityState())
        previous = state.strategy_state
        previous_count = state.consecutive_raw_off_count
        current, next_count, deferred = self.next_state(
            state=previous,
            consecutive_raw_off_count=previous_count,
            raw_on=bar.close > sma.value,
        )
        state.strategy_state = current
        state.consecutive_raw_off_count = next_count
        if deferred:
            state.deferred_exit_bar_count += 1
            if previous_count == 0:
                state.exit_deferral_count += 1
        if current == previous:
            return
        _emit_target(
            context,
            bar,
            target_percent=ONE if current == "ON" else ZERO,
            side=Side.BUY if current == "ON" else Side.SELL,
            reason=(
                "ECONOMIC_CARRY_IMMEDIATE_BASELINE_ENTRY"
                if current == "ON"
                else "ECONOMIC_CARRY_EXIT_AFTER_GRACE_EXCEEDED"
            ),
        )

    def _state(self, symbol: str, exchange: str) -> _InstrumentExitContinuityState:
        return self._states.get((symbol, exchange), _InstrumentExitContinuityState())

    async def on_finish(self, context: BacktestContext) -> None:
        return None


def economic_carry_factory(parameters: StrategyParameters) -> BacktestStrategy:
    if not isinstance(parameters, EconomicCarryParameters):
        raise TypeError("Economic Carry requires its governed parameters.")
    return EconomicCarryTrendFilterResearch(parameters)
