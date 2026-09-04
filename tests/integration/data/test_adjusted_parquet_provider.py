"""Real Provider integration tests for explicit cumulative Bar adjustment."""

import asyncio
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, localcontext
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from quantos.core.enums import AdjustmentType, Timeframe
from quantos.core.models import AdjustmentFactor, Bar, Instrument
from quantos.data import HistoricalBarsRequest
from quantos.data.adjustment import BarAdjustmentService, resolve_bar_trading_date
from quantos.data.exceptions import DataNotAvailableError, DataValidationError
from quantos.data.providers import ParquetDataProvider
from quantos.data.reference import (
    InstrumentReferenceService,
    LocalAdjustmentFactorStore,
    LocalTradingCalendarStore,
)
from quantos.data.storage import LocalBarStore
from tests.unit.data.reference_helpers import (
    MemoryInstrumentRepository,
    make_reference_instrument,
    make_reference_session,
)

BAR_TIME = datetime(2026, 1, 5, 2, tzinfo=timezone.utc)
SOURCE = "synthetic-adjustment-factors"


def make_raw_bar() -> Bar:
    return Bar(
        symbol="TEST_A",
        exchange="TESTEX",
        timestamp=BAR_TIME,
        open=Decimal("123.456789012345678"),
        high=Decimal("124.456789012345678"),
        low=Decimal("122.456789012345678"),
        close=Decimal("123.956789012345678"),
        volume=Decimal("1000.5"),
        timeframe=Timeframe.ONE_DAY,
    )


def make_factor(
    instrument_id: UUID,
    adjustment_type: AdjustmentType,
    value: str,
    *,
    effective_date: date = date(2026, 1, 1),
) -> AdjustmentFactor:
    return AdjustmentFactor(
        factor_id=uuid4(),
        instrument_id=instrument_id,
        symbol="TEST_A",
        exchange="TESTEX",
        effective_date=effective_date,
        adjustment_type=adjustment_type,
        factor=Decimal(value),
        source=SOURCE,
    )


def request(adjustment: AdjustmentType) -> HistoricalBarsRequest:
    return HistoricalBarsRequest(
        symbols=("TEST_A",),
        exchange="TESTEX",
        start=BAR_TIME - timedelta(hours=1),
        end=BAR_TIME + timedelta(hours=1),
        timeframe=Timeframe.ONE_DAY,
        adjustment=adjustment,
    )


def build_provider(
    tmp_path: Path,
    *,
    instrument: Instrument,
    factors: tuple[AdjustmentFactor, ...],
    with_calendar: bool = True,
    raw_bar: Bar | None = None,
) -> tuple[ParquetDataProvider, LocalBarStore, Bar]:
    repository = MemoryInstrumentRepository((instrument,))
    bars = LocalBarStore(tmp_path)
    calendar = LocalTradingCalendarStore(tmp_path)
    factor_store = LocalAdjustmentFactorStore(tmp_path)
    raw = raw_bar or make_raw_bar()
    asyncio.run(bars.write_bars((raw,), source="synthetic-raw-bars"))
    if with_calendar:
        asyncio.run(
            calendar.write_sessions(
                (make_reference_session(),), source="synthetic-calendar"
            )
        )
    if factors:
        asyncio.run(factor_store.write_adjustment_factors(factors, source=SOURCE))
    provider = ParquetDataProvider(
        bars,
        calendar,
        InstrumentReferenceService(repository),
        factor_store,
    )
    return provider, bars, raw


def test_provider_forward_and_backward_use_independent_stored_factors(
    tmp_path: Path,
) -> None:
    instrument = make_reference_instrument()
    factors = (
        make_factor(instrument.instrument_id, AdjustmentType.FORWARD, "0.5"),
        make_factor(instrument.instrument_id, AdjustmentType.BACKWARD, "1.25"),
    )
    repository = MemoryInstrumentRepository((instrument,))
    bars = LocalBarStore(tmp_path)
    calendar = LocalTradingCalendarStore(tmp_path)
    factor_store = LocalAdjustmentFactorStore(tmp_path)
    raw = make_raw_bar()
    asyncio.run(bars.write_bars((raw,), source="synthetic-raw-bars"))
    asyncio.run(
        calendar.write_sessions(
            (make_reference_session(),), source="synthetic-calendar"
        )
    )
    asyncio.run(factor_store.write_adjustment_factors(factors, source=SOURCE))
    provider = ParquetDataProvider(
        bars,
        calendar,
        InstrumentReferenceService(repository),
        factor_store,
    )

    forward = asyncio.run(provider.get_bars(request(AdjustmentType.FORWARD)))
    backward = asyncio.run(provider.get_bars(request(AdjustmentType.BACKWARD)))

    assert forward.bars[0].open == raw.open * Decimal("0.5")
    assert backward.bars[0].open == raw.open * Decimal("1.25")
    assert forward.bars[0].volume == raw.volume == backward.bars[0].volume
    assert forward.adjustment is AdjustmentType.FORWARD
    assert backward.adjustment is AdjustmentType.BACKWARD
    assert forward.adjustment_source == SOURCE
    assert provider.capabilities.supported_adjustments == (
        AdjustmentType.NONE,
        AdjustmentType.FORWARD,
        AdjustmentType.BACKWARD,
    )


def test_high_precision_math_is_exact_without_tick_rounding(tmp_path: Path) -> None:
    instrument = make_reference_instrument()
    factor_value = Decimal("0.123456789012345678")
    provider, _, raw = build_provider(
        tmp_path,
        instrument=instrument,
        factors=(
            make_factor(
                instrument.instrument_id,
                AdjustmentType.FORWARD,
                str(factor_value),
            ),
        ),
    )
    with localcontext() as context:
        context.prec = 40
        expected = raw.open * factor_value

    result = asyncio.run(provider.get_bars(request(AdjustmentType.FORWARD)))

    assert result.bars[0].open == expected
    exponent = result.bars[0].open.as_tuple().exponent
    assert isinstance(exponent, int) and exponent < -2


def test_explicit_half_factor_adjusts_ohlc_only(tmp_path: Path) -> None:
    instrument = make_reference_instrument()
    raw = Bar(
        symbol="TEST_A",
        exchange="TESTEX",
        timestamp=BAR_TIME,
        open=Decimal("100"),
        high=Decimal("110"),
        low=Decimal("90"),
        close=Decimal("105"),
        volume=Decimal("1234"),
        timeframe=Timeframe.ONE_DAY,
    )
    provider, _, _ = build_provider(
        tmp_path,
        instrument=instrument,
        factors=(
            make_factor(
                instrument.instrument_id,
                AdjustmentType.FORWARD,
                "0.5",
            ),
        ),
        raw_bar=raw,
    )

    adjusted = asyncio.run(provider.get_bars(request(AdjustmentType.FORWARD))).bars[0]

    assert (
        adjusted.open,
        adjusted.high,
        adjusted.low,
        adjusted.close,
    ) == (Decimal("50"), Decimal("55"), Decimal("45"), Decimal("52.5"))
    assert adjusted.volume == raw.volume


def test_adjusted_query_is_deterministic_and_never_overwrites_raw_store(
    tmp_path: Path,
) -> None:
    instrument = make_reference_instrument()
    provider, bar_store, raw = build_provider(
        tmp_path,
        instrument=instrument,
        factors=(
            make_factor(instrument.instrument_id, AdjustmentType.FORWARD, "0.75"),
        ),
    )

    first = asyncio.run(provider.get_bars(request(AdjustmentType.FORWARD)))
    second = asyncio.run(provider.get_bars(request(AdjustmentType.FORWARD)))
    stored = asyncio.run(bar_store.read_bars(request(AdjustmentType.NONE)))

    assert first.bars == second.bars
    assert first.bars[0] is not raw
    assert stored == (raw,)
    assert first.bars[0] != raw


def test_missing_or_future_factor_fails_instead_of_returning_raw(
    tmp_path: Path,
) -> None:
    instrument = make_reference_instrument()
    provider, _, _ = build_provider(
        tmp_path,
        instrument=instrument,
        factors=(
            make_factor(
                instrument.instrument_id,
                AdjustmentType.FORWARD,
                "0.9",
                effective_date=date(2026, 1, 6),
            ),
        ),
    )

    with pytest.raises(DataNotAvailableError):
        asyncio.run(provider.get_bars(request(AdjustmentType.FORWARD)))


def test_missing_calendar_fails_without_timestamp_date_guess(tmp_path: Path) -> None:
    instrument = make_reference_instrument()
    provider, _, _ = build_provider(
        tmp_path,
        instrument=instrument,
        factors=(make_factor(instrument.instrument_id, AdjustmentType.FORWARD, "0.9"),),
        with_calendar=False,
    )

    with pytest.raises(DataNotAvailableError):
        asyncio.run(provider.get_bars(request(AdjustmentType.FORWARD)))


def test_session_interval_is_open_inclusive_and_close_exclusive(
    tmp_path: Path,
) -> None:
    calendar = LocalTradingCalendarStore(tmp_path)
    session = make_reference_session()
    asyncio.run(calendar.write_sessions((session,), source="synthetic-calendar"))
    at_open = make_raw_bar().model_copy(update={"timestamp": session.open_time})
    at_close = make_raw_bar().model_copy(update={"timestamp": session.close_time})

    assert (
        asyncio.run(resolve_bar_trading_date(at_open, calendar)) == session.trading_date
    )
    with pytest.raises(DataNotAvailableError):
        asyncio.run(resolve_bar_trading_date(at_close, calendar))


def test_trading_date_can_differ_from_bar_utc_date(tmp_path: Path) -> None:
    calendar = LocalTradingCalendarStore(tmp_path)
    session = make_reference_session(
        date(2026, 1, 5),
        open_hour=0,
        open_minute=30,
        close_hour=2,
    )
    asyncio.run(calendar.write_sessions((session,), source="synthetic-calendar"))
    bar = make_raw_bar().model_copy(
        update={"timestamp": datetime(2026, 1, 4, 17, tzinfo=timezone.utc)}
    )

    assert bar.timestamp.date() == date(2026, 1, 4)
    assert asyncio.run(resolve_bar_trading_date(bar, calendar)) == date(2026, 1, 5)


def test_multiple_non_overlapping_sessions_on_one_day_resolve_correctly(
    tmp_path: Path,
) -> None:
    calendar = LocalTradingCalendarStore(tmp_path)
    morning = make_reference_session(session_name="morning", open_hour=9, close_hour=12)
    afternoon = make_reference_session(
        session_name="afternoon", open_hour=13, close_hour=15
    )
    asyncio.run(
        calendar.write_sessions((afternoon, morning), source="synthetic-calendar")
    )
    bar = make_raw_bar().model_copy(
        update={"timestamp": afternoon.open_time + timedelta(minutes=30)}
    )

    assert asyncio.run(resolve_bar_trading_date(bar, calendar)) == date(2026, 1, 5)


def test_multiple_matching_sessions_fail_as_reference_corruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calendar = LocalTradingCalendarStore(tmp_path)
    session = make_reference_session()
    monkeypatch.setattr(
        calendar,
        "_find_sessions_containing",
        lambda exchange, timestamp: (session, session),
    )

    with pytest.raises(DataValidationError):
        asyncio.run(resolve_bar_trading_date(make_raw_bar(), calendar))


def test_adjustment_service_rejects_none_semantics(tmp_path: Path) -> None:
    instrument = make_reference_instrument()
    service = BarAdjustmentService(
        calendar_store=LocalTradingCalendarStore(tmp_path),
        factor_store=LocalAdjustmentFactorStore(tmp_path),
        instrument_reference=InstrumentReferenceService(
            MemoryInstrumentRepository((instrument,))
        ),
    )

    with pytest.raises(DataValidationError):
        asyncio.run(service.adjust_bars((make_raw_bar(),), AdjustmentType.NONE))
