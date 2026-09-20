"""Independent symmetric SMA5 hysteresis research runtime for M1-35."""

from __future__ import annotations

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
BASIS_POINT_DIVISOR = Decimal("10000")
FORMAL_TURNOVER_CONTROL_CANDIDATES = (0, 25, 50)
TurnoverRegime = Literal["ON", "OFF"]


class TurnoverControlParameters(StrategyParameters):
    """Allow one non-negative integer band while freezing SMA5."""

    sma_period: StrictInt
    turnover_hysteresis_band_bps: StrictInt = Field(ge=0)

    @model_validator(mode="after")
    def validate_frozen_parameters(self) -> Self:
        if self.sma_period != 5:
            raise ValueError("Turnover Control SMA period must remain five.")
        return self


class TurnoverControlTrendFilterResearch:
    """Apply a symmetric Decimal band using only previous raw regime state."""

    def __init__(self, parameters: TurnoverControlParameters) -> None:
        self.parameters = parameters
        self._regime_by_instrument: dict[tuple[str, str], TurnoverRegime] = {}

    async def on_start(self, context: BacktestContext) -> None:
        self._regime_by_instrument.clear()

    def thresholds(self, visible_sma5: Decimal) -> tuple[Decimal, Decimal]:
        ratio = (
            Decimal(self.parameters.turnover_hysteresis_band_bps) / BASIS_POINT_DIVISOR
        )
        upper = visible_sma5 * (ONE + ratio)
        lower = visible_sma5 * (ONE - ratio)
        return upper, lower

    def next_regime(
        self,
        *,
        previous_regime: TurnoverRegime,
        close: Decimal,
        visible_sma5: Decimal,
    ) -> TurnoverRegime:
        upper, lower = self.thresholds(visible_sma5)
        if previous_regime == "OFF":
            return "ON" if close > upper else "OFF"
        return "OFF" if close <= lower else "ON"

    def regime_for(self, symbol: str, exchange: str) -> TurnoverRegime:
        return self._regime_by_instrument.get((symbol, exchange), "OFF")

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        instrument = InstrumentKey(symbol=bar.symbol, exchange=bar.exchange)
        sma = context.indicators.sma(instrument, self.parameters.sma_period)
        if not sma.ready:
            return
        assert sma.value is not None
        identity = (bar.symbol, bar.exchange)
        previous = self._regime_by_instrument.get(identity, "OFF")
        current = self.next_regime(
            previous_regime=previous,
            close=bar.close,
            visible_sma5=sma.value,
        )
        self._regime_by_instrument[identity] = current
        if current == previous:
            return
        target = ONE if current == "ON" else ZERO
        _emit_target(
            context,
            bar,
            target_percent=target,
            side=Side.BUY if current == "ON" else Side.SELL,
            reason=(
                "TURNOVER_CONTROL_OFF_TO_ON_ABOVE_UPPER"
                if current == "ON"
                else "TURNOVER_CONTROL_ON_TO_OFF_AT_OR_BELOW_LOWER"
            ),
        )

    async def on_finish(self, context: BacktestContext) -> None:
        return None


def turnover_control_factory(parameters: StrategyParameters) -> BacktestStrategy:
    if not isinstance(parameters, TurnoverControlParameters):
        raise TypeError("Turnover Control requires its governed parameters.")
    return TurnoverControlTrendFilterResearch(parameters)
