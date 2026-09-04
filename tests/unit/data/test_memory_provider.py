"""MemoryDataProvider implementation of the reusable provider contract."""

import asyncio
from datetime import date, timedelta

import pytest

from quantos.core.enums import AdjustmentType, DataSourceType, Timeframe
from quantos.data import (
    HistoricalBarsRequest,
    LatestTickRequest,
    UnsupportedDataCapabilityError,
)
from quantos.data.providers import MemoryDataProvider
from tests.unit.data.calendar_provider_contract import (
    assert_calendar_provider_contract,
)
from tests.unit.data.factories import (
    BASE_TIME,
    make_bar,
    make_instrument,
    make_session,
    make_tick,
)
from tests.unit.data.instrument_provider_contract import (
    assert_instrument_provider_contract,
)
from tests.unit.data.provider_contract import (
    FUTURE_TIME,
    DataProviderContractTests,
)


class TestMemoryDataProviderContract(DataProviderContractTests):
    def create_provider(self) -> MemoryDataProvider:
        return MemoryDataProvider(
            instruments=(make_instrument(), make_instrument("BBB")),
            bars=(
                make_bar(symbol="BBB", timestamp=BASE_TIME),
                make_bar(symbol="AAA", timestamp=BASE_TIME + timedelta(days=1)),
                make_bar(symbol="AAA", timestamp=BASE_TIME),
                make_bar(symbol="AAA", timestamp=BASE_TIME + timedelta(days=2)),
                make_bar(
                    symbol="AAA",
                    timestamp=BASE_TIME,
                    timeframe=Timeframe.ONE_HOUR,
                ),
                make_bar(symbol="OTHER", timestamp=BASE_TIME),
                make_bar(symbol="AAA", exchange="OTHER", timestamp=BASE_TIME),
            ),
            ticks=(
                make_tick(symbol="AAA", timestamp=BASE_TIME),
                make_tick(symbol="AAA", timestamp=BASE_TIME + timedelta(minutes=2)),
                make_tick(symbol="AAA", timestamp=FUTURE_TIME),
                make_tick(symbol="BBB", timestamp=BASE_TIME + timedelta(minutes=1)),
            ),
            trading_sessions=(
                make_session(date(2026, 1, 7)),
                make_session(date(2026, 1, 5)),
                make_session(date(2026, 1, 9)),
                make_session(date(2026, 1, 6), exchange="OTHER"),
            ),
        )


def test_memory_calendar_obeys_split_reusable_contract() -> None:
    assert_calendar_provider_contract(
        TestMemoryDataProviderContract().create_provider()
    )


def test_memory_instrument_obeys_split_reusable_contract() -> None:
    assert_instrument_provider_contract(
        TestMemoryDataProviderContract().create_provider()
    )


def test_memory_provider_capabilities_and_source_are_explicit() -> None:
    provider = MemoryDataProvider()

    assert provider.provider_name == "memory"
    assert provider.capabilities.supports_bars is True
    assert provider.capabilities.supports_ticks is True
    assert provider.capabilities.supports_calendar is True
    assert provider.capabilities.supports_instruments is True
    assert provider.capabilities.supported_adjustments == (AdjustmentType.NONE,)
    assert provider._SOURCE.source_type is DataSourceType.MEMORY


def test_memory_provider_does_not_modify_inputs() -> None:
    instrument = make_instrument()
    bar = make_bar()
    tick = make_tick()
    instruments = (instrument,)
    bars = (bar,)
    ticks = (tick,)
    provider = MemoryDataProvider(
        instruments=instruments,
        bars=bars,
        ticks=ticks,
    )

    asyncio.run(
        provider.get_bars(
            HistoricalBarsRequest(
                symbols=("AAA",),
                start=BASE_TIME - timedelta(days=1),
                end=BASE_TIME + timedelta(days=1),
                timeframe=Timeframe.ONE_DAY,
            )
        )
    )
    asyncio.run(provider.get_latest_ticks(LatestTickRequest(symbols=("AAA",))))

    assert instruments == (instrument,)
    assert bars == (bar,)
    assert ticks == (tick,)


def test_memory_provider_rejects_unimplemented_adjustment() -> None:
    provider = MemoryDataProvider(bars=(make_bar(),))
    request = HistoricalBarsRequest(
        symbols=("AAA",),
        start=BASE_TIME - timedelta(days=1),
        end=BASE_TIME + timedelta(days=1),
        timeframe=Timeframe.ONE_DAY,
        adjustment=AdjustmentType.FORWARD,
    )

    with pytest.raises(UnsupportedDataCapabilityError):
        asyncio.run(provider.get_bars(request))
