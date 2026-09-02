"""Strict raw Reference normalization tests."""

from datetime import date
from decimal import Decimal

import pytest

from quantos.core.enums import AssetType
from quantos.data.exceptions import DataValidationError
from quantos.data.reference import (
    RawInstrumentRecord,
    RawTradingSessionRecord,
    ReferenceNormalizer,
)


def test_instrument_normalization_strips_and_uses_decimal_without_float() -> None:
    raw = RawInstrumentRecord(
        raw_symbol=" TEST_A ",
        raw_exchange=" testex ",
        raw_name=" Synthetic A ",
        raw_asset_type="stock",
        raw_currency=" cny ",
        raw_lot_size="100",
        raw_tick_size="0.0100",
        raw_listing_date="2026-01-01",
    )

    instrument = ReferenceNormalizer().normalize_instruments((raw,))[0]

    assert instrument.symbol == "TEST_A"
    assert instrument.exchange == "TESTEX"
    assert instrument.asset_type is AssetType.STOCK
    assert instrument.lot_size == Decimal("100")
    assert instrument.tick_size == Decimal("0.0100")
    assert instrument.listing_date == date(2026, 1, 1)


def test_session_normalization_preserves_declared_offset_as_utc_in_domain() -> None:
    raw = RawTradingSessionRecord(
        raw_exchange=" testex ",
        raw_trading_date="2026-01-05",
        raw_open_time="2026-01-05T09:30:00+08:00",
        raw_close_time="2026-01-05T15:00:00+08:00",
    )

    session = ReferenceNormalizer().normalize_sessions((raw,))[0]

    assert session.exchange == "TESTEX"
    assert session.trading_date == date(2026, 1, 5)
    assert session.open_time.isoformat() == "2026-01-05T01:30:00+00:00"


def test_naive_session_datetime_is_rejected_without_guessing_timezone() -> None:
    raw = RawTradingSessionRecord(
        raw_exchange="TESTEX",
        raw_trading_date="2026-01-05",
        raw_open_time="2026-01-05T09:30:00",
        raw_close_time="2026-01-05T15:00:00",
    )

    with pytest.raises(DataValidationError):
        ReferenceNormalizer().normalize_sessions((raw,))


def test_raw_numeric_float_is_rejected_before_normalization() -> None:
    with pytest.raises(ValueError):
        RawInstrumentRecord.model_validate(
            {
                "raw_symbol": "TEST_A",
                "raw_exchange": "TESTEX",
                "raw_name": "Synthetic A",
                "raw_asset_type": "stock",
                "raw_currency": "CNY",
                "raw_lot_size": 100.0,
                "raw_tick_size": "0.01",
            }
        )
