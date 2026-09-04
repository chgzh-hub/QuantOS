"""In-memory backtest strategy outputs, risk decisions, and bounded trace."""

from datetime import datetime

from quantos.backtest.models import BacktestTraceEntry
from quantos.core.models import Bar, OrderIntent, RiskDecision, Signal


class BacktestOutputCollector:
    """Preserve deterministic emission/decision order with no persistence access."""

    def __init__(self) -> None:
        self._signals: list[Signal] = []
        self._order_intents: list[OrderIntent] = []
        self._risk_decisions: list[RiskDecision] = []
        self._trace: list[BacktestTraceEntry] = []

    @property
    def signals(self) -> tuple[Signal, ...]:
        return tuple(self._signals)

    @property
    def order_intents(self) -> tuple[OrderIntent, ...]:
        return tuple(self._order_intents)

    @property
    def risk_decisions(self) -> tuple[RiskDecision, ...]:
        return tuple(self._risk_decisions)

    @property
    def trace(self) -> tuple[BacktestTraceEntry, ...]:
        return tuple(self._trace)

    def checkpoint(self) -> tuple[int, int, int, int]:
        return (
            len(self._signals),
            len(self._order_intents),
            len(self._risk_decisions),
            len(self._trace),
        )

    def rollback(self, checkpoint: tuple[int, int, int, int]) -> None:
        signals, intents, decisions, trace = checkpoint
        del self._signals[signals:]
        del self._order_intents[intents:]
        del self._risk_decisions[decisions:]
        del self._trace[trace:]

    def record_bar(self, bar: Bar) -> None:
        self.record_event("bar", bar.symbol, bar.timestamp)

    def add_signal(self, signal: Signal) -> None:
        self._signals.append(signal)
        self.record_event("signal", signal.symbol, signal.timestamp)

    def add_order_intent(self, intent: OrderIntent) -> None:
        self._order_intents.append(intent)
        self.record_event("order_intent", intent.symbol, intent.created_at)

    def add_risk_decision(
        self, decision: RiskDecision, *, symbol: str
    ) -> None:
        self._risk_decisions.append(decision)
        event_type = "risk_pass" if decision.decision.value == "pass" else "risk_reject"
        self.record_event(event_type, symbol, decision.timestamp)

    def record_event(self, event_type: str, symbol: str, timestamp: datetime) -> None:
        self._trace.append(
            BacktestTraceEntry(
                sequence=len(self._trace) + 1,
                timestamp=timestamp,
                event_type=event_type,
                symbol=symbol,
            )
        )
