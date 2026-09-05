"""Point-in-time Bar history with strict scope and visibility boundaries."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime

from quantos.backtest.clock import BacktestClock
from quantos.backtest.exceptions import (
    BacktestHistoryError,
    BacktestLookaheadError,
    BacktestScopeError,
)
from quantos.core.enums import Timeframe
from quantos.core.models import Bar
from quantos.core.time import is_timezone_aware
from quantos.data.snapshot import InstrumentKey

_Identity = tuple[str, str, Timeframe]


def _identity(instrument: InstrumentKey, timeframe: Timeframe) -> _Identity:
    return (instrument.symbol, instrument.exchange, timeframe)


@dataclass(frozen=True, slots=True)
class TimestampBatch:
    """All scoped Bars visible at one timestamp in deterministic key order."""

    timestamp: datetime
    bars: tuple[Bar, ...]

    def __post_init__(self) -> None:
        if not is_timezone_aware(self.timestamp):
            raise BacktestHistoryError("TimestampBatch time must be timezone-aware.")
        if not self.bars:
            raise BacktestHistoryError("TimestampBatch must contain at least one Bar.")
        if any(bar.timestamp != self.timestamp for bar in self.bars):
            raise BacktestHistoryError("Every Bar must match its TimestampBatch time.")
        keys = [(bar.exchange, bar.symbol) for bar in self.bars]
        if keys != sorted(keys):
            raise BacktestHistoryError(
                "TimestampBatch Bars must use deterministic exchange/symbol order."
            )
        identities = {
            (bar.symbol, bar.exchange, bar.timeframe, bar.timestamp)
            for bar in self.bars
        }
        if len(identities) != len(self.bars):
            raise BacktestHistoryError("TimestampBatch contains duplicate Bars.")


def build_timestamp_batches(bars: Iterable[Bar]) -> tuple[TimestampBatch, ...]:
    """Group an already time-ordered stream into deterministic timestamp batches."""
    batches: list[TimestampBatch] = []
    current_time: datetime | None = None
    current: list[Bar] = []
    for bar in bars:
        if current_time is not None and bar.timestamp < current_time:
            raise BacktestHistoryError("Bar sequence moved backwards in time.")
        if current_time is None or bar.timestamp == current_time:
            current_time = bar.timestamp
            current.append(bar)
            continue
        batches.append(
            TimestampBatch(
                timestamp=current_time,
                bars=tuple(
                    sorted(current, key=lambda item: (item.exchange, item.symbol))
                ),
            )
        )
        current_time = bar.timestamp
        current = [bar]
    if current_time is not None:
        batches.append(
            TimestampBatch(
                timestamp=current_time,
                bars=tuple(
                    sorted(current, key=lambda item: (item.exchange, item.symbol))
                ),
            )
        )
    return tuple(batches)


class HistoryBuffer:
    """Engine-owned append-only history; never passed to strategy code."""

    def __init__(
        self,
        instruments: tuple[InstrumentKey, ...],
        timeframe: Timeframe,
    ) -> None:
        if not instruments:
            raise BacktestHistoryError("History scope must contain an Instrument.")
        self._timeframe = timeframe
        self._allowed = {_identity(instrument, timeframe) for instrument in instruments}
        if len(self._allowed) != len(instruments):
            raise BacktestHistoryError("History scope contains duplicate Instruments.")
        self._bars: dict[_Identity, list[Bar]] = {key: [] for key in self._allowed}
        self._seen: set[tuple[str, str, Timeframe, datetime]] = set()
        self._last_batch_time: datetime | None = None

    @property
    def timeframe(self) -> Timeframe:
        return self._timeframe

    def append_batch(self, batch: TimestampBatch, *, visible_at: datetime) -> None:
        """Atomically append one complete visible batch after validating every Bar."""
        if not is_timezone_aware(visible_at):
            raise BacktestHistoryError(
                "History visibility time must be timezone-aware."
            )
        if batch.timestamp > visible_at:
            raise BacktestLookaheadError("A future Bar cannot enter visible history.")
        if (
            self._last_batch_time is not None
            and batch.timestamp <= self._last_batch_time
        ):
            raise BacktestHistoryError(
                "History batches must have strictly increasing timestamps."
            )
        pending: list[tuple[_Identity, tuple[str, str, Timeframe, datetime], Bar]] = []
        for bar in batch.bars:
            key = (bar.symbol, bar.exchange, bar.timeframe)
            if key not in self._allowed:
                if (bar.symbol, bar.exchange, self._timeframe) in self._allowed:
                    raise BacktestScopeError(
                        "Bar timeframe differs from history scope."
                    )
                raise BacktestScopeError("Bar Instrument is outside history scope.")
            bar_identity = (*key, bar.timestamp)
            if bar_identity in self._seen:
                raise BacktestHistoryError("Duplicate Bar identity entered history.")
            existing = self._bars[key]
            if existing and bar.timestamp <= existing[-1].timestamp:
                raise BacktestHistoryError(
                    "Per-Instrument history must be strictly increasing."
                )
            pending.append((key, bar_identity, bar))
        for key, bar_identity, bar in pending:
            self._bars[key].append(bar)
            self._seen.add(bar_identity)
        self._last_batch_time = batch.timestamp

    def read(
        self,
        instrument: InstrumentKey,
        lookback: int,
        *,
        cutoff: datetime,
        include_current: bool,
        timeframe: Timeframe,
    ) -> tuple[Bar, ...]:
        if isinstance(lookback, bool) or not isinstance(lookback, int) or lookback <= 0:
            raise BacktestHistoryError("History lookback must be a positive integer.")
        key = self._require_key(instrument, timeframe)
        visible = [
            bar
            for bar in self._bars[key]
            if (bar.timestamp <= cutoff if include_current else bar.timestamp < cutoff)
        ]
        return tuple(visible[-lookback:])

    def count(
        self,
        instrument: InstrumentKey,
        *,
        cutoff: datetime,
        include_current: bool,
        timeframe: Timeframe,
    ) -> int:
        key = self._require_key(instrument, timeframe)
        return sum(
            (bar.timestamp <= cutoff if include_current else bar.timestamp < cutoff)
            for bar in self._bars[key]
        )

    def _require_key(
        self, instrument: InstrumentKey, timeframe: Timeframe
    ) -> _Identity:
        if timeframe is not self._timeframe:
            raise BacktestScopeError("Requested timeframe differs from history scope.")
        key = _identity(instrument, timeframe)
        if key not in self._allowed:
            raise BacktestScopeError("Requested Instrument is outside history scope.")
        return key


class BacktestHistory:
    """Read-only callback-scoped facade over engine-owned point-in-time history."""

    def __init__(
        self,
        buffer: HistoryBuffer,
        clock: BacktestClock,
        phase_guard: Callable[[], None],
    ) -> None:
        self.__buffer = buffer
        self.__clock = clock
        self.__phase_guard = phase_guard

    @property
    def current_time(self) -> datetime:
        self.__phase_guard()
        current = self.__clock.current_time
        if current is None:
            raise BacktestHistoryError("No market time is visible to history.")
        return current

    def bars(
        self,
        instrument: InstrumentKey,
        lookback: int,
        *,
        include_current: bool = True,
        timeframe: Timeframe | None = None,
    ) -> tuple[Bar, ...]:
        cutoff = self.current_time
        return self.__buffer.read(
            instrument,
            lookback,
            cutoff=cutoff,
            include_current=include_current,
            timeframe=timeframe or self.__buffer.timeframe,
        )

    def count(
        self,
        instrument: InstrumentKey,
        *,
        include_current: bool = True,
        timeframe: Timeframe | None = None,
    ) -> int:
        cutoff = self.current_time
        return self.__buffer.count(
            instrument,
            cutoff=cutoff,
            include_current=include_current,
            timeframe=timeframe or self.__buffer.timeframe,
        )
