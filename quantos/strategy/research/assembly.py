"""Governed M2 assembly runtime using the frozen H4 → H1 → H2 state machine."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal, Self

from pydantic import model_validator

from quantos.backtest import BacktestContext, BacktestStrategy
from quantos.core.enums import Side
from quantos.core.models import Bar
from quantos.data.snapshot import InstrumentKey
from quantos.strategy.assembly_semantics import (
    AssemblyFeatureFlags,
    AssemblyState,
    evaluate_visible_bar,
)
from quantos.strategy.research.target_percent import _emit_target
from quantos.strategy.runtime import StrategyParameters

ASSEMBLY_RUNTIME_CODE = "simple_trend_filter_assembled_target_percent"
ASSEMBLY_RUNTIME_VERSION = "1.0.0"
AssemblyConfigurationCode = Literal["C0", "C1", "C2", "C3", "C4"]

_CONFIGURATION_FLAGS: dict[AssemblyConfigurationCode, AssemblyFeatureFlags] = {
    "C0": AssemblyFeatureFlags(False, False, False),
    "C1": AssemblyFeatureFlags(False, False, True),
    "C2": AssemblyFeatureFlags(True, False, True),
    "C3": AssemblyFeatureFlags(False, True, True),
    "C4": AssemblyFeatureFlags(True, True, True),
}


class StrategyAssemblyParameters(StrategyParameters):
    """Expose only the frozen SMA and one C0–C4 configuration identity."""

    sma_period: Literal[5] = 5
    configuration_code: AssemblyConfigurationCode

    @model_validator(mode="after")
    def validate_configuration(self) -> Self:
        if self.configuration_code not in _CONFIGURATION_FLAGS:
            raise ValueError("Only frozen C0-C4 configurations are allowed.")
        return self


def configuration_flags(code: AssemblyConfigurationCode) -> AssemblyFeatureFlags:
    """Return immutable feature flags without exposing mechanism parameters."""

    return _CONFIGURATION_FLAGS[code]


class StrategyAssemblyTrendFilterResearch:
    """Emit target changes from the frozen assembly state and no other input."""

    def __init__(self, parameters: StrategyAssemblyParameters) -> None:
        self.parameters = parameters
        self._state_by_instrument: dict[tuple[str, str], AssemblyState] = {}
        self._target_by_instrument: dict[tuple[str, str], Decimal] = {}

    async def on_start(self, context: BacktestContext) -> None:
        self._state_by_instrument.clear()
        self._target_by_instrument.clear()

    def state_for(self, symbol: str, exchange: str) -> AssemblyState:
        return self._state_by_instrument.get((symbol, exchange), AssemblyState())

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        instrument = InstrumentKey(symbol=bar.symbol, exchange=bar.exchange)
        sma = context.indicators.sma(instrument, self.parameters.sma_period)
        if not sma.ready:
            return
        assert sma.value is not None
        identity = (bar.symbol, bar.exchange)
        step = evaluate_visible_bar(
            self._state_by_instrument.get(identity, AssemblyState()),
            close=bar.close,
            visible_sma5=sma.value,
            flags=configuration_flags(self.parameters.configuration_code),
        )
        self._state_by_instrument[identity] = step.state
        if step.target_percent is None:
            return
        previous_target = self._target_by_instrument.get(identity, Decimal("0"))
        self._target_by_instrument[identity] = step.target_percent
        if step.target_percent == previous_target:
            return
        _emit_target(
            context,
            bar,
            target_percent=step.target_percent,
            side=Side.BUY if step.target_percent > previous_target else Side.SELL,
            reason=(f"ASSEMBLY_{self.parameters.configuration_code}_{step.transition}"),
        )

    async def on_finish(self, context: BacktestContext) -> None:
        return None


def strategy_assembly_factory(parameters: StrategyParameters) -> BacktestStrategy:
    if not isinstance(parameters, StrategyAssemblyParameters):
        raise TypeError("Strategy Assembly requires its governed parameters.")
    return StrategyAssemblyTrendFilterResearch(parameters)
