"""ParquetDataProvider capability and M0-11 contract integration tests."""

import asyncio
from datetime import date, timedelta
from pathlib import Path

import pytest

from quantos.core.enums import AdjustmentType, Timeframe
from quantos.data import (
    HistoricalBarsRequest,
    LatestTickRequest,
    TradingCalendarRequest,
    UnsupportedDataCapabilityError,
)
from quantos.data.providers import ParquetDataProvider
from quantos.data.storage import LocalBarStore
from tests.unit.data.bars_provider_contract import assert_bars_provider_contract
from tests.unit.data.factories import BASE_TIME, make_bar


def provider_with_bars(tmp_path: Path) -> ParquetDataProvider:
    store = LocalBarStore(tmp_path)
    asyncio.run(
        store.write_bars(
            (
                make_bar(symbol="BBB", timestamp=BASE_TIME),
                make_bar(symbol="AAA", timestamp=BASE_TIME),
                make_bar(symbol="AAA", timestamp=BASE_TIME + timedelta(days=1)),
                make_bar(symbol="AAA", timestamp=BASE_TIME + timedelta(days=2)),
            ),
            source="synthetic-test-data",
        )
    )
    return ParquetDataProvider(store)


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
    assert capabilities.supports_calendar is False
    assert capabilities.supports_instruments is False


def test_tick_capability_is_explicitly_unsupported(tmp_path: Path) -> None:
    provider = provider_with_bars(tmp_path)
    with pytest.raises(UnsupportedDataCapabilityError):
        asyncio.run(provider.get_latest_ticks(LatestTickRequest(symbols=("AAA",))))


def test_calendar_capability_is_explicitly_unsupported(tmp_path: Path) -> None:
    provider = provider_with_bars(tmp_path)
    request = TradingCalendarRequest(
        exchange="XTEST", start=date(2026, 1, 1), end=date(2026, 1, 2)
    )
    with pytest.raises(UnsupportedDataCapabilityError):
        asyncio.run(provider.get_trading_calendar(request))


def test_instrument_capability_is_explicitly_unsupported(tmp_path: Path) -> None:
    with pytest.raises(UnsupportedDataCapabilityError):
        asyncio.run(provider_with_bars(tmp_path).get_instrument("AAA", "XTEST"))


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
