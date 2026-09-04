"""In-memory backtest outputs that never write business tables."""

from datetime import datetime

from quantos.backtest.models import BacktestTraceEntry
from quantos.core.models import Bar, OrderIntent, Signal


class BacktestOutputCollector:
    """Preserve strategy emission order while hiding mutable buffers."""

    def __init__(self) -> None:
        self._signals: list[Signal] = []
        self._order_intents: list[OrderIntent] = []
        self._trace: list[BacktestTraceEntry] = []

    @property
    def signals(self) -> tuple[Signal, ...]:
        return tuple(self._signals)

    @property
    def order_intents(self) -> tuple[OrderIntent, ...]:
        return tuple(self._order_intents)

    @property
    def trace(self) -> tuple[BacktestTraceEntry, ...]:
        return tuple(self._trace)

    def checkpoint(self) -> tuple[int, int, int]:
        return len(self._signals), len(self._order_intents), len(self._trace)

    def rollback(self, checkpoint: tuple[int, int, int]) -> None:
        signals, intents, trace = checkpoint
        del self._signals[signals:]
        del self._order_intents[intents:]
        del self._trace[trace:]

    def record_bar(self, bar: Bar) -> None:
        self._append_trace("bar", bar.symbol, bar.timestamp)

    def add_signal(self, signal: Signal) -> None:
        self._signals.append(signal)
        self._append_trace("signal", signal.symbol, signal.timestamp)

    def add_order_intent(self, intent: OrderIntent) -> None:
        self._order_intents.append(intent)
        self._append_trace("order_intent", intent.symbol, intent.created_at)

    def _append_trace(self, event_type: str, symbol: str, timestamp: datetime) -> None:
        self._trace.append(
            BacktestTraceEntry(
                sequence=len(self._trace) + 1,
                timestamp=timestamp,
                event_type=event_type,
                symbol=symbol,
            )
        )
