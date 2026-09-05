"""Point-in-time history scope, ordering, and lookahead tests."""

from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from quantos.backtest import (
    BacktestClock,
    BacktestContextPhaseError,
    BacktestHistory,
    BacktestHistoryError,
    BacktestLookaheadError,
    BacktestScopeError,
    HistoryBuffer,
    TimestampBatch,
    build_timestamp_batches,
)
from quantos.core.enums import Timeframe
from quantos.core.models import Bar
from quantos.data.snapshot import InstrumentKey
from tests.unit.backtest.helpers import FIRST_BAR_TIME, make_bar

KEY_A = InstrumentKey(symbol="TEST_A", exchange="TESTEX")


def priced_bar(
    timestamp: datetime,
    close: str,
    *,
    symbol: str = "TEST_A",
    timeframe: Timeframe = Timeframe.ONE_DAY,
) -> Bar:
    price = Decimal(close)
    return Bar(
        symbol=symbol,
        exchange="TESTEX",
        timestamp=timestamp,
        open=price,
        high=price + Decimal("1"),
        low=price - Decimal("1"),
        close=price,
        volume=Decimal("100"),
        timeframe=timeframe,
    )


def history_with_three_bars() -> tuple[BacktestHistory, HistoryBuffer, BacktestClock]:
    clock = BacktestClock()
    clock.start()
    clock.advance_to(FIRST_BAR_TIME + timedelta(days=2))
    buffer = HistoryBuffer((KEY_A,), Timeframe.ONE_DAY)
    for offset, close in enumerate(("10", "11", "12")):
        bar = priced_bar(FIRST_BAR_TIME + timedelta(days=offset), close)
        buffer.append_batch(
            TimestampBatch(timestamp=bar.timestamp, bars=(bar,)),
            visible_at=bar.timestamp,
        )
    return BacktestHistory(buffer, clock, lambda: None), buffer, clock


def test_history_returns_bounded_immutable_lookback() -> None:
    history, _, _ = history_with_three_bars()

    result = history.bars(KEY_A, 2)

    assert isinstance(result, tuple)
    assert [bar.close for bar in result] == [Decimal("11"), Decimal("12")]
    with pytest.raises(TypeError):
        result[0] = make_bar()  # type: ignore[index]


def test_history_include_current_false_excludes_current_batch() -> None:
    history, _, _ = history_with_three_bars()

    result = history.bars(KEY_A, 5, include_current=False)

    assert [bar.close for bar in result] == [Decimal("10"), Decimal("11")]


def test_insufficient_history_returns_only_available_subset() -> None:
    history, _, _ = history_with_three_bars()

    assert len(history.bars(KEY_A, 99)) == 3
    assert history.count(KEY_A) == 3
    assert history.count(KEY_A, include_current=False) == 2


@pytest.mark.parametrize("lookback", [0, -1, True])
def test_history_rejects_invalid_lookback(lookback: int) -> None:
    history, _, _ = history_with_three_bars()

    with pytest.raises(BacktestHistoryError, match="positive integer"):
        history.bars(KEY_A, lookback)


@pytest.mark.parametrize(
    "instrument",
    [
        InstrumentKey(symbol="OTHER", exchange="TESTEX"),
        InstrumentKey(symbol="TEST_A", exchange="OTHER"),
    ],
)
def test_history_rejects_instrument_outside_snapshot_scope(
    instrument: InstrumentKey,
) -> None:
    history, _, _ = history_with_three_bars()

    with pytest.raises(BacktestScopeError, match="outside"):
        history.bars(instrument, 1)


def test_history_rejects_wrong_timeframe() -> None:
    history, _, _ = history_with_three_bars()

    with pytest.raises(BacktestScopeError, match="timeframe"):
        history.bars(KEY_A, 1, timeframe=Timeframe.ONE_HOUR)


def test_future_batch_is_rejected_before_mutation() -> None:
    buffer = HistoryBuffer((KEY_A,), Timeframe.ONE_DAY)
    future = priced_bar(FIRST_BAR_TIME + timedelta(days=1), "11")

    with pytest.raises(BacktestLookaheadError, match="future"):
        buffer.append_batch(
            TimestampBatch(timestamp=future.timestamp, bars=(future,)),
            visible_at=FIRST_BAR_TIME,
        )


def test_duplicate_and_backward_batches_fail_closed() -> None:
    buffer = HistoryBuffer((KEY_A,), Timeframe.ONE_DAY)
    first = priced_bar(FIRST_BAR_TIME, "10")
    second = priced_bar(FIRST_BAR_TIME + timedelta(days=1), "11")
    for bar in (first, second):
        buffer.append_batch(
            TimestampBatch(timestamp=bar.timestamp, bars=(bar,)),
            visible_at=bar.timestamp,
        )

    with pytest.raises(BacktestHistoryError, match="strictly increasing"):
        buffer.append_batch(
            TimestampBatch(timestamp=second.timestamp, bars=(second,)),
            visible_at=second.timestamp,
        )
    with pytest.raises(BacktestHistoryError, match="increasing"):
        buffer.append_batch(
            TimestampBatch(timestamp=first.timestamp, bars=(first,)),
            visible_at=second.timestamp,
        )


def test_invalid_mixed_scope_batch_is_atomic() -> None:
    clock = BacktestClock()
    clock.start()
    clock.advance_to(FIRST_BAR_TIME)
    buffer = HistoryBuffer((KEY_A,), Timeframe.ONE_DAY)
    in_scope = priced_bar(FIRST_BAR_TIME, "10")
    out_of_scope = priced_bar(FIRST_BAR_TIME, "20", symbol="TEST_B")

    with pytest.raises(BacktestScopeError, match="outside"):
        buffer.append_batch(
            TimestampBatch(
                timestamp=FIRST_BAR_TIME,
                bars=(in_scope, out_of_scope),
            ),
            visible_at=FIRST_BAR_TIME,
        )

    history = BacktestHistory(buffer, clock, lambda: None)
    assert history.bars(KEY_A, 1) == ()


def test_timestamp_batch_validates_timezone_identity_and_order() -> None:
    first = priced_bar(FIRST_BAR_TIME, "10")
    other = priced_bar(FIRST_BAR_TIME, "20", symbol="TEST_B")

    with pytest.raises(BacktestHistoryError, match="timezone-aware"):
        TimestampBatch(timestamp=FIRST_BAR_TIME.replace(tzinfo=None), bars=(first,))
    with pytest.raises(BacktestHistoryError, match="duplicate"):
        TimestampBatch(timestamp=FIRST_BAR_TIME, bars=(first, first))
    with pytest.raises(BacktestHistoryError, match="deterministic"):
        TimestampBatch(timestamp=FIRST_BAR_TIME, bars=(other, first))
    with pytest.raises(FrozenInstanceError):
        TimestampBatch(
            timestamp=FIRST_BAR_TIME, bars=(first,)
        ).timestamp = first.timestamp  # type: ignore[misc]


def test_batch_builder_groups_and_sorts_without_changing_time_order() -> None:
    later = FIRST_BAR_TIME + timedelta(days=1)
    batches = build_timestamp_batches(
        (
            priced_bar(FIRST_BAR_TIME, "20", symbol="TEST_B"),
            priced_bar(FIRST_BAR_TIME, "10"),
            priced_bar(later, "11"),
        )
    )

    assert len(batches) == 2
    assert [bar.symbol for bar in batches[0].bars] == ["TEST_A", "TEST_B"]
    with pytest.raises(BacktestHistoryError, match="backwards"):
        build_timestamp_batches(
            (priced_bar(later, "11"), priced_bar(FIRST_BAR_TIME, "10"))
        )


def test_history_is_callback_scoped_and_has_no_range_or_provider_api() -> None:
    def guard() -> None:
        raise BacktestContextPhaseError("callback only")

    clock = BacktestClock()
    clock.start()
    clock.advance_to(FIRST_BAR_TIME)
    history = BacktestHistory(
        HistoryBuffer((KEY_A,), Timeframe.ONE_DAY),
        clock,
        guard,
    )

    with pytest.raises(BacktestContextPhaseError):
        history.bars(KEY_A, 1)
    assert not hasattr(history, "provider")
    assert not hasattr(history, "data_provider")
    assert not hasattr(history, "get_range")
    assert not hasattr(history, "start")
    assert not hasattr(history, "end")
    assert not hasattr(history, "_buffer")
