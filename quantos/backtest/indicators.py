"""Dependency-free Decimal indicators over visible BacktestHistory only."""

from decimal import Decimal, localcontext
from typing import Literal, Self

from pydantic import Field, model_validator

from quantos.backtest.exceptions import IndicatorError, InvalidIndicatorPeriodError
from quantos.backtest.history import BacktestHistory
from quantos.core.models.base import DomainModel
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.data.snapshot import InstrumentKey

INDICATOR_VERSION: Literal[1] = 1
_PRECISION = 50


class IndicatorResult(DomainModel):
    """Immutable readiness-aware value at one simulated market timestamp."""

    name: NonEmptyStr
    value: Decimal | None
    ready: bool
    required_periods: int = Field(ge=1)
    available_periods: int = Field(ge=0)
    timestamp: UtcDateTime
    version: Literal[1] = INDICATOR_VERSION

    @model_validator(mode="after")
    def validate_readiness(self) -> Self:
        if self.ready != (self.value is not None):
            raise ValueError("Indicator readiness and value must agree.")
        if self.ready != (self.available_periods >= self.required_periods):
            raise ValueError("Indicator readiness must match available periods.")
        return self


def simple_returns(prices: tuple[Decimal, ...]) -> tuple[Decimal, ...]:
    """Calculate exact adjacent simple returns without binary floating point."""
    if any(price <= 0 for price in prices):
        raise IndicatorError("Return prices must be positive Decimals.")
    with localcontext() as context:
        context.prec = _PRECISION
        return tuple(
            prices[index] / prices[index - 1] - Decimal(1)
            for index in range(1, len(prices))
        )


class IndicatorService:
    """Compute a small deterministic indicator set from visible adjusted Bars."""

    def __init__(self, history: BacktestHistory) -> None:
        self._history = history

    def sma(self, instrument: InstrumentKey, period: int) -> IndicatorResult:
        period = self._period(period)
        available = self._history.count(instrument)
        bars = self._history.bars(instrument, period)
        if available < period:
            return self._not_ready("sma", period, available)
        with localcontext() as context:
            context.prec = _PRECISION
            value = sum((bar.close for bar in bars), Decimal(0)) / Decimal(period)
        return self._ready("sma", value, period, available)

    def ema(self, instrument: InstrumentKey, period: int) -> IndicatorResult:
        period = self._period(period)
        available = self._history.count(instrument)
        bars = self._history.bars(instrument, max(available, 1))
        if available < period:
            return self._not_ready("ema", period, available)
        with localcontext() as context:
            context.prec = _PRECISION
            value = sum((bar.close for bar in bars[:period]), Decimal(0)) / Decimal(
                period
            )
            alpha = Decimal(2) / Decimal(period + 1)
            for bar in bars[period:]:
                value = alpha * bar.close + (Decimal(1) - alpha) * value
        return self._ready("ema", value, period, available)

    def rolling_std(self, instrument: InstrumentKey, period: int) -> IndicatorResult:
        period = self._period(period)
        available = self._history.count(instrument)
        bars = self._history.bars(instrument, period)
        if available < period:
            return self._not_ready("rolling_std", period, available)
        with localcontext() as context:
            context.prec = _PRECISION
            mean = sum((bar.close for bar in bars), Decimal(0)) / Decimal(period)
            variance = sum(
                ((bar.close - mean) ** 2 for bar in bars), Decimal(0)
            ) / Decimal(period)
            value = context.sqrt(variance)
        return self._ready("rolling_std", value, period, available)

    def rolling_high(self, instrument: InstrumentKey, period: int) -> IndicatorResult:
        period = self._period(period)
        available = self._history.count(instrument)
        bars = self._history.bars(instrument, period)
        if available < period:
            return self._not_ready("rolling_high", period, available)
        return self._ready(
            "rolling_high", max(bar.high for bar in bars), period, available
        )

    def rolling_low(self, instrument: InstrumentKey, period: int) -> IndicatorResult:
        period = self._period(period)
        available = self._history.count(instrument)
        bars = self._history.bars(instrument, period)
        if available < period:
            return self._not_ready("rolling_low", period, available)
        return self._ready(
            "rolling_low", min(bar.low for bar in bars), period, available
        )

    def period_return(self, instrument: InstrumentKey, period: int) -> IndicatorResult:
        period = self._period(period)
        required = period + 1
        available = self._history.count(instrument)
        bars = self._history.bars(instrument, required)
        if available < required:
            return self._not_ready("period_return", required, available)
        value = simple_returns((bars[0].close, bars[-1].close))[0]
        return self._ready("period_return", value, required, available)

    @staticmethod
    def _period(period: int) -> int:
        if isinstance(period, bool) or not isinstance(period, int) or period <= 0:
            raise InvalidIndicatorPeriodError(
                "Indicator period must be a positive integer."
            )
        return period

    def _not_ready(self, name: str, required: int, available: int) -> IndicatorResult:
        return IndicatorResult(
            name=name,
            value=None,
            ready=False,
            required_periods=required,
            available_periods=available,
            timestamp=self._history.current_time,
        )

    def _ready(
        self, name: str, value: Decimal, required: int, available: int
    ) -> IndicatorResult:
        return IndicatorResult(
            name=name,
            value=value,
            ready=True,
            required_periods=required,
            available_periods=available,
            timestamp=self._history.current_time,
        )
