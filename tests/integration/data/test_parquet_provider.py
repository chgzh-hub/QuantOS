"""ParquetDataProvider capability and M0-11 contract integration tests."""

import asyncio
from datetime import date, timedelta
from pathlib import Path

import pytest

from quantos.core.enums import AdjustmentType, Timeframe
from quantos.data import (
    HistoricalBarsRequest,
    LatestTickRequest,
    UnsupportedDataCapabilityError,
)
from quantos.data.providers import ParquetDataProvider
from quantos.data.reference import (
    InstrumentReferenceService,
    LocalTradingCalendarStore,
)
from quantos.data.storage import LocalBarStore
from tests.unit.data.bars_provider_contract import assert_bars_provider_contract
from tests.unit.data.calendar_provider_contract import (
    assert_calendar_provider_contract,
)
from tests.unit.data.factories import BASE_TIME, make_bar, make_instrument, make_session
from tests.unit.data.instrument_provider_contract import (
    assert_instrument_provider_contract,
)
from tests.unit.data.reference_helpers import MemoryInstrumentRepository


def provider_with_bars(tmp_path: Path) -> ParquetDataProvider:
    bar_store = LocalBarStore(tmp_path)
    calendar_store = LocalTradingCalendarStore(tmp_path)
    asyncio.run(
        bar_store.write_bars(
            (
                make_bar(symbol="BBB", timestamp=BASE_TIME),
                make_bar(symbol="AAA", timestamp=BASE_TIME),
                make_bar(symbol="AAA", timestamp=BASE_TIME + timedelta(days=1)),
                make_bar(symbol="AAA", timestamp=BASE_TIME + timedelta(days=2)),
            ),
            source="synthetic-test-data",
        )
    )
    asyncio.run(
        calendar_store.write_sessions(
            (
                make_session(date(2026, 1, 7)),
                make_session(date(2026, 1, 5)),
                make_session(date(2026, 1, 9)),
            ),
            source="synthetic-test-calendar",
        )
    )
    repository = MemoryInstrumentRepository((make_instrument(), make_instrument("BBB")))
    return ParquetDataProvider(
        bar_store, calendar_store, InstrumentReferenceService(repository)
    )


def bars_request(
    adjustment: AdjustmentType = AdjustmentType.NONE,
) -> HistoricalBarsRequest:
    return HistoricalBarsRequest(
        symbols=("BBB", "AAA"),
        exchange="XTEST",
        start=BASE_TIME,
        end=BASE_TIME + timedelta(days=2),
        timeframe=Timeframe.ONE_DAY,
        limit=2,
        adjustment=adjustment,
    )


def test_get_bars_obeys_applicable_provider_contract(tmp_path: Path) -> None:
    provider = provider_with_bars(tmp_path)
    assert_bars_provider_contract(provider, base_time=BASE_TIME)


def test_provider_capabilities_are_truthful(tmp_path: Path) -> None:
    capabilities = provider_with_bars(tmp_path).capabilities
    assert capabilities.supports_bars is True
    assert capabilities.supports_ticks is False
    assert capabilities.supports_calendar is True
    assert capabilities.supports_instruments is True
    assert capabilities.supported_adjustments == (AdjustmentType.NONE,)


def test_tick_capability_is_explicitly_unsupported(tmp_path: Path) -> None:
    provider = provider_with_bars(tmp_path)
    with pytest.raises(UnsupportedDataCapabilityError):
        asyncio.run(provider.get_latest_ticks(LatestTickRequest(symbols=("AAA",))))


def test_calendar_obeys_reusable_provider_contract(tmp_path: Path) -> None:
    assert_calendar_provider_contract(provider_with_bars(tmp_path))


def test_instrument_obeys_reusable_provider_contract(tmp_path: Path) -> None:
    assert_instrument_provider_contract(provider_with_bars(tmp_path))


@pytest.mark.parametrize(
    "adjustment", (AdjustmentType.FORWARD, AdjustmentType.BACKWARD)
)
def test_adjusted_data_is_not_fabricated(
    tmp_path: Path, adjustment: AdjustmentType
) -> None:
    with pytest.raises(UnsupportedDataCapabilityError):
        asyncio.run(provider_with_bars(tmp_path).get_bars(bars_request(adjustment)))


def test_none_adjustment_is_supported(tmp_path: Path) -> None:
    result = asyncio.run(provider_with_bars(tmp_path).get_bars(bars_request()))
    assert len(result.bars) == 2
