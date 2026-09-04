"""Fail-closed cumulative price adjustment using explicit Reference facts."""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal, InvalidOperation, localcontext

from quantos.core.enums import AdjustmentType
from quantos.core.models import Bar
from quantos.data.exceptions import (
    AdjustmentPrecisionError,
    DataNotAvailableError,
    DataValidationError,
)
from quantos.data.quality import BarQualityValidator
from quantos.data.reference.action_store import LocalAdjustmentFactorStore
from quantos.data.reference.instruments import InstrumentReferenceService
from quantos.data.reference.store import LocalTradingCalendarStore


async def resolve_bar_trading_date(
    bar: Bar, calendar_store: LocalTradingCalendarStore
) -> date:
    """Resolve an explicit left-closed/right-open session; never guess a date."""
    sessions = await calendar_store.find_sessions_containing(
        bar.exchange, bar.timestamp
    )
    if not sessions:
        raise DataNotAvailableError(
            "No explicit Trading Session contains the Bar timestamp."
        )
    if len(sessions) != 1:
        raise DataValidationError(
            "Multiple Trading Sessions contain the Bar timestamp."
        )
    return sessions[0].trading_date


class BarAdjustmentService:
    """Create adjusted Bars from raw Bars and stored cumulative factors."""

    def __init__(
        self,
        *,
        calendar_store: LocalTradingCalendarStore,
        factor_store: LocalAdjustmentFactorStore,
        instrument_reference: InstrumentReferenceService,
    ) -> None:
        self._calendar_store = calendar_store
        self._factor_store = factor_store
        self._instrument_reference = instrument_reference
        self._quality = BarQualityValidator()

    async def adjust_bars(
        self,
        bars: Sequence[Bar],
        adjustment_type: AdjustmentType,
    ) -> tuple[tuple[Bar, ...], str]:
        if adjustment_type is AdjustmentType.NONE:
            raise DataValidationError(
                "BarAdjustmentService requires FORWARD or BACKWARD semantics."
            )
        adjusted: list[Bar] = []
        sources: set[str] = set()
        for bar in bars:
            instrument = await self._instrument_reference.get_instrument(
                bar.symbol, bar.exchange
            )
            if instrument is None:
                raise DataNotAvailableError(
                    "Bar instrument is absent from the authoritative registry."
                )
            trading_date = await resolve_bar_trading_date(bar, self._calendar_store)
            factor = await self._factor_store.get_factor_for_date(
                instrument.instrument_id,
                trading_date,
                adjustment_type,
            )
            if factor is None:
                raise DataNotAvailableError(
                    "No cumulative Adjustment Factor is effective for the trading date."
                )
            if (
                factor.instrument_id != instrument.instrument_id
                or factor.symbol != instrument.symbol
                or factor.exchange != instrument.exchange
                or factor.adjustment_type is not adjustment_type
                or factor.effective_date > trading_date
            ):
                raise DataValidationError(
                    "Adjustment Factor identity or effective date is inconsistent."
                )
            adjusted.append(self._adjust_bar(bar, factor.factor))
            sources.add(factor.source)
        result = tuple(adjusted)
        report = self._quality.validate_bars(result)
        if not report.is_valid:
            raise DataValidationError("Adjusted Bars failed the strict quality gate.")
        return result, ",".join(sorted(sources)) or "reference:adjustment_factors"

    @classmethod
    def _adjust_bar(cls, bar: Bar, factor: Decimal) -> Bar:
        return Bar(
            symbol=bar.symbol,
            exchange=bar.exchange,
            timestamp=bar.timestamp,
            open=cls._multiply_exact(bar.open, factor),
            high=cls._multiply_exact(bar.high, factor),
            low=cls._multiply_exact(bar.low, factor),
            close=cls._multiply_exact(bar.close, factor),
            volume=bar.volume,
            timeframe=bar.timeframe,
        )

    @staticmethod
    def _multiply_exact(value: Decimal, factor: Decimal) -> Decimal:
        if not value.is_finite() or not factor.is_finite() or factor <= 0:
            raise AdjustmentPrecisionError(
                "Adjustment inputs must be finite positive Decimals."
            )
        precision = len(value.as_tuple().digits) + len(factor.as_tuple().digits)
        try:
            with localcontext() as context:
                context.prec = max(precision, 1)
                result = value * factor
        except (InvalidOperation, ValueError) as error:
            raise AdjustmentPrecisionError(
                "Adjustment multiplication could not preserve Decimal precision."
            ) from error
        if not result.is_finite() or result <= 0:
            raise AdjustmentPrecisionError(
                "Adjustment multiplication produced an invalid price."
            )
        return result
