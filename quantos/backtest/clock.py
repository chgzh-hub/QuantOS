"""Deterministic market clock advanced only by frozen market data."""

from datetime import datetime, timezone

from quantos.backtest.exceptions import BacktestTimeError
from quantos.core.time import is_timezone_aware


class BacktestClock:
    """Track simulated market time independently from run wall-clock timestamps."""

    def __init__(self) -> None:
        self._started = False
        self._current_time: datetime | None = None

    @property
    def started(self) -> bool:
        return self._started

    @property
    def current_time(self) -> datetime | None:
        return self._current_time

    def start(self) -> None:
        if self._started:
            raise BacktestTimeError("BacktestClock has already started.")
        self._started = True

    def advance_to(self, timestamp: datetime) -> datetime:
        if not self._started:
            raise BacktestTimeError("BacktestClock must be started before advancing.")
        if not is_timezone_aware(timestamp):
            raise BacktestTimeError("Backtest market time must be timezone-aware.")
        normalized = timestamp.astimezone(timezone.utc)
        if self._current_time is not None and normalized < self._current_time:
            raise BacktestTimeError("Backtest market time cannot move backwards.")
        self._current_time = normalized
        return normalized
