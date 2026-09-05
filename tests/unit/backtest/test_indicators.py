"""Decimal indicator readiness, formula, and precision tests."""

from datetime import timedelta
from decimal import Decimal, getcontext, localcontext

import pytest
from pydantic import ValidationError

from quantos.backtest import (
    INDICATOR_VERSION,
    BacktestClock,
    BacktestHistory,
    HistoryBuffer,
    IndicatorError,
    IndicatorResult,
    IndicatorService,
    InvalidIndicatorPeriodError,
    TimestampBatch,
    simple_returns,
)
from quantos.core.enums import Timeframe
from quantos.data.snapshot import InstrumentKey
from tests.unit.backtest.helpers import FIRST_BAR_TIME
from tests.unit.backtest.test_history import priced_bar

KEY = InstrumentKey(symbol="TEST_A", exchange="TESTEX")


def indicator_service(prices: tuple[str, ...]) -> IndicatorService:
    clock = BacktestClock()
    clock.start()
    buffer = HistoryBuffer((KEY,), Timeframe.ONE_DAY)
    for offset, price in enumerate(prices):
        bar = priced_bar(FIRST_BAR_TIME + timedelta(days=offset), price)
        buffer.append_batch(
            TimestampBatch(timestamp=bar.timestamp, bars=(bar,)),
            visible_at=bar.timestamp,
        )
    clock.advance_to(FIRST_BAR_TIME + timedelta(days=len(prices) - 1))
    return IndicatorService(BacktestHistory(buffer, clock, lambda: None))


def test_indicator_result_is_frozen_versioned_and_timezone_aware() -> None:
    result = indicator_service(("10",)).sma(KEY, 1)

    assert result.version == INDICATOR_VERSION == 1
    assert result.timestamp.tzinfo is not None
    with pytest.raises(ValidationError):
        result.value = Decimal("9")
    with pytest.raises(ValidationError):
        IndicatorResult(
            name="bad",
            value=Decimal("1"),
            ready=False,
            required_periods=1,
            available_periods=1,
            timestamp=FIRST_BAR_TIME,
        )


def test_sma_uses_last_n_closes_and_reports_all_available_periods() -> None:
    result = indicator_service(("10", "11", "12", "13", "14")).sma(KEY, 3)

    assert result.ready is True
    assert result.value == Decimal("13")
    assert result.required_periods == 3
    assert result.available_periods == 5


def test_ema_uses_sma_seed_then_all_visible_history() -> None:
    result = indicator_service(("10", "11", "12", "13", "14")).ema(KEY, 3)

    assert result.ready is True
    assert result.value == Decimal("13")
    assert result.available_periods == 5


def test_rolling_std_is_population_ddof_zero_with_decimal_sqrt() -> None:
    result = indicator_service(("10", "11", "12", "13", "14")).rolling_std(
        KEY, 3
    )
    with localcontext() as context:
        context.prec = 50
        expected = context.sqrt(Decimal(2) / Decimal(3))

    assert result.value == expected


def test_rolling_high_and_low_use_bar_high_and_low_not_close() -> None:
    service = indicator_service(("10", "11", "12", "13", "14"))

    assert service.rolling_high(KEY, 3).value == Decimal("15")
    assert service.rolling_low(KEY, 3).value == Decimal("11")


def test_period_return_requires_n_plus_one_bars() -> None:
    result = indicator_service(("10", "11", "12", "13", "14")).period_return(
        KEY, 2
    )

    assert result.ready is True
    assert result.required_periods == 3
    assert result.available_periods == 5
    with localcontext() as context:
        context.prec = 50
        expected = Decimal("14") / Decimal("12") - Decimal(1)
    assert result.value == expected


@pytest.mark.parametrize(
    "method_name",
    ["sma", "ema", "rolling_std", "rolling_high", "rolling_low"],
)
def test_indicator_is_not_ready_without_full_window(method_name: str) -> None:
    service = indicator_service(("10", "11"))
    method = getattr(service, method_name)

    result = method(KEY, 3)

    assert result.ready is False
    assert result.value is None
    assert result.required_periods == 3
    assert result.available_periods == 2


def test_period_return_is_not_ready_until_n_plus_one_bars() -> None:
    result = indicator_service(("10", "11")).period_return(KEY, 2)

    assert result.ready is False
    assert result.value is None
    assert result.required_periods == 3
    assert result.available_periods == 2


@pytest.mark.parametrize("period", [0, -1, True])
def test_all_indicators_reject_invalid_period(period: int) -> None:
    service = indicator_service(("10",))

    with pytest.raises(InvalidIndicatorPeriodError, match="positive integer"):
        service.sma(KEY, period)


def test_simple_returns_are_decimal_exact_and_do_not_change_global_context() -> None:
    precision = getcontext().prec

    result = simple_returns((Decimal("10"), Decimal("12"), Decimal("9")))

    assert result == (Decimal("0.2"), Decimal("-0.25"))
    assert all(isinstance(value, Decimal) for value in result)
    assert getcontext().prec == precision
    assert simple_returns((Decimal("10"),)) == ()


def test_simple_returns_reject_non_positive_denominators() -> None:
    with pytest.raises(IndicatorError, match="positive"):
        simple_returns((Decimal("0"), Decimal("1")))
