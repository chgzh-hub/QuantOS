"""Tests for timezone helpers."""

from datetime import datetime, timezone

from quantos.core.time import is_timezone_aware, utc_now


def test_utc_now_is_timezone_aware_utc() -> None:
    value = utc_now()

    assert is_timezone_aware(value)
    assert value.utcoffset() == timezone.utc.utcoffset(value)


def test_naive_datetime_is_not_timezone_aware() -> None:
    assert not is_timezone_aware(datetime(2026, 1, 1))
