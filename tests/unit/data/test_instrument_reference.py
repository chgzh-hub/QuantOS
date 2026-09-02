"""Authoritative Instrument Reference service and lifecycle tests."""

import asyncio
from datetime import date

from quantos.core.enums import AssetType
from quantos.data.reference import (
    InstrumentReferenceService,
    is_instrument_active_on,
)
from tests.unit.data.reference_helpers import (
    MemoryInstrumentRepository,
    make_reference_instrument,
)


def test_lifecycle_boundaries_are_inclusive_and_missing_start_is_unbounded() -> None:
    bounded = make_reference_instrument(
        listing_date=date(2026, 1, 5), delisting_date=date(2026, 1, 9)
    )
    unknown_start = make_reference_instrument(
        symbol="TEST_B", listing_date=None, delisting_date=date(2026, 1, 9)
    )

    assert not is_instrument_active_on(bounded, date(2026, 1, 4))
    assert is_instrument_active_on(bounded, date(2026, 1, 5))
    assert is_instrument_active_on(bounded, date(2026, 1, 9))
    assert not is_instrument_active_on(bounded, date(2026, 1, 10))
    assert is_instrument_active_on(unknown_start, date(1900, 1, 1))


def test_service_normalizes_explicit_exchange_but_never_guesses_it() -> None:
    instrument = make_reference_instrument()
    service = InstrumentReferenceService(MemoryInstrumentRepository((instrument,)))

    found = asyncio.run(service.get_instrument(" TEST_A ", " testex "))
    missing = asyncio.run(service.get_instrument("TEST_A", "OTHER"))

    assert found == instrument
    assert missing is None


def test_list_filters_are_deterministic_and_support_active_on() -> None:
    inactive = make_reference_instrument(
        symbol="TEST_B", delisting_date=date(2026, 1, 3)
    )
    active = make_reference_instrument(symbol="TEST_A")
    other = make_reference_instrument(
        symbol="TEST_C", exchange="OTHER", listing_date=None
    )
    service = InstrumentReferenceService(
        MemoryInstrumentRepository((other, inactive, active))
    )

    selected = asyncio.run(
        service.list_instruments(
            exchange="testex",
            asset_type=AssetType.STOCK,
            active_on=date(2026, 1, 5),
        )
    )

    assert selected == (active,)
