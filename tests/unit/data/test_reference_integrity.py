"""Optional Bar-to-Instrument validation without trading-date inference."""

import asyncio
from datetime import date

from quantos.data.reference import (
    InstrumentReferenceService,
    validate_bars_against_reference,
)
from tests.unit.data.factories import make_bar
from tests.unit.data.reference_helpers import (
    MemoryInstrumentRepository,
    make_reference_instrument,
)


def test_integrity_checks_identity_without_forcing_bar_store_dependency() -> None:
    service = InstrumentReferenceService(
        MemoryInstrumentRepository((make_reference_instrument(),))
    )
    known = make_bar(symbol="TEST_A", exchange="TESTEX")
    unknown = make_bar(symbol="MISSING", exchange="TESTEX")

    report = asyncio.run(validate_bars_against_reference((known, unknown), service))

    assert not report.is_valid
    assert report.valid_records == 1


def test_lifecycle_check_requires_explicit_trading_date_mapping() -> None:
    instrument = make_reference_instrument(listing_date=date(2026, 2, 1))
    service = InstrumentReferenceService(MemoryInstrumentRepository((instrument,)))
    bar = make_bar(symbol="TEST_A", exchange="TESTEX")

    identity_only = asyncio.run(validate_bars_against_reference((bar,), service))
    lifecycle = asyncio.run(
        validate_bars_against_reference(
            (bar,), service, trading_dates={0: date(2026, 1, 5)}
        )
    )

    assert identity_only.is_valid
    assert not lifecycle.is_valid
