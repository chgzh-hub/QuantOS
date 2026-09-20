"""Independent fixed two-state Exposure Control research runtime for M1-31."""

from decimal import Decimal
from typing import Self

from pydantic import Field, StrictInt, model_validator

from quantos.backtest import BacktestContext, BacktestStrategy
from quantos.core.enums import Side
from quantos.core.models import Bar
from quantos.data.snapshot import InstrumentKey
from quantos.strategy.research.target_percent import _emit_target
from quantos.strategy.runtime import StrategyParameters

ZERO = Decimal("0")
ONE = Decimal("1")
FORMAL_EXPOSURE_CONTROL_CANDIDATES = (
    Decimal("0"),
    Decimal("0.25"),
    Decimal("0.50"),
)


class ExposureControlParameters(StrategyParameters):
    """Freeze baseline dimensions while accepting one fixed legal exposure floor."""

    sma_period: StrictInt
    on_state_target_percent: Decimal
    off_state_target_percent: Decimal = Field(ge=ZERO, lt=ONE)

    @model_validator(mode="after")
    def validate_frozen_parameters(self) -> Self:
        if self.sma_period != 5 or self.on_state_target_percent != ONE:
            raise ValueError("Exposure Control baseline parameters changed.")
        return self


class ExposureControlTrendFilterResearch:
    """Map the unchanged raw SMA5 regime to one fixed target per state."""

    def __init__(self, parameters: ExposureControlParameters) -> None:
        self.parameters = parameters
        self._last_emitted_targets: dict[tuple[str, str], Decimal] = {}

    async def on_start(self, context: BacktestContext) -> None:
        self._last_emitted_targets.clear()

    def target_for_regime(self, *, raw_on: bool) -> Decimal:
        """Return the frozen target without consulting any historical state."""
        return (
            self.parameters.on_state_target_percent
            if raw_on
            else self.parameters.off_state_target_percent
        )

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        instrument = InstrumentKey(symbol=bar.symbol, exchange=bar.exchange)
        sma = context.indicators.sma(instrument, self.parameters.sma_period)
        if not sma.ready:
            return
        assert sma.value is not None
        identity = (bar.symbol, bar.exchange)
        target = self.target_for_regime(raw_on=bar.close > sma.value)
        previous = self._last_emitted_targets.get(identity)
        if previous == target:
            return
        side = Side.BUY if previous is None and target > ZERO else Side.SELL
        if previous is not None and target > previous:
            side = Side.BUY
        _emit_target(
            context,
            bar,
            target_percent=target,
            side=side,
            reason=(
                "EXPOSURE_CONTROL_RAW_ON_TARGET"
                if target == self.parameters.on_state_target_percent
                else "EXPOSURE_CONTROL_RAW_OFF_TARGET"
            ),
        )
        self._last_emitted_targets[identity] = target

    async def on_finish(self, context: BacktestContext) -> None:
        return None


def exposure_control_factory(parameters: StrategyParameters) -> BacktestStrategy:
    if not isinstance(parameters, ExposureControlParameters):
        raise TypeError("Exposure Control requires its governed parameters.")
    return ExposureControlTrendFilterResearch(parameters)
