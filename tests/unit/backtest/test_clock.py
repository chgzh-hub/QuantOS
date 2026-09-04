"""BacktestClock timezone and monotonicity tests."""

from datetime import datetime, timedelta, timezone

import pytest

from quantos.backtest import BacktestClock, BacktestTimeError


def test_clock_initial_state_and_first_advance() -> None:
    clock = BacktestClock()
    timestamp = datetime(2026, 1, 5, tzinfo=timezone.utc)

    assert not clock.started
    assert clock.current_time is None
    clock.start()
    assert clock.advance_to(timestamp) == timestamp


def test_clock_requires_start_and_timezone() -> None:
    clock = BacktestClock()
    with pytest.raises(BacktestTimeError, match="started"):
        clock.advance_to(datetime(2026, 1, 5, tzinfo=timezone.utc))
    clock.start()
    with pytest.raises(BacktestTimeError, match="timezone-aware"):
        clock.advance_to(datetime(2026, 1, 5))


def test_clock_allows_equal_and_future_but_rejects_backward() -> None:
    clock = BacktestClock()
    first = datetime(2026, 1, 5, tzinfo=timezone.utc)
    clock.start()
    clock.advance_to(first)

    assert clock.advance_to(first) == first
    assert clock.advance_to(first + timedelta(seconds=1)) > first
    with pytest.raises(BacktestTimeError, match="backwards"):
        clock.advance_to(first)


def test_clock_normalizes_to_utc_and_cannot_restart() -> None:
    clock = BacktestClock()
    clock.start()
    local = datetime(2026, 1, 5, 8, tzinfo=timezone(timedelta(hours=8)))

    assert clock.advance_to(local) == datetime(2026, 1, 5, tzinfo=timezone.utc)
    with pytest.raises(BacktestTimeError, match="already"):
        clock.start()
