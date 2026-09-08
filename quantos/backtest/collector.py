"""In-memory backtest strategy outputs, risk decisions, and bounded trace."""

from datetime import datetime

from quantos.backtest.models import BacktestTraceEntry
from quantos.backtest.performance_models import (
    CorporateActionAppliedEvent,
    EquityPoint,
    RealizedPnLEvent,
)
from quantos.core.models import Bar, OrderIntent, RiskDecision, Signal
from quantos.data.calendar import TradingSession


class BacktestOutputCollector:
    """Preserve deterministic emission/decision order with no persistence access."""

    def __init__(
        self,
        *,
        trading_sessions: tuple[TradingSession, ...] = (),
        exchanges: tuple[str, ...] = (),
    ) -> None:
        self._signals: list[Signal] = []
        self._order_intents: list[OrderIntent] = []
        self._risk_decisions: list[RiskDecision] = []
        self._trace: list[BacktestTraceEntry] = []
        self._equity_points: list[EquityPoint] = []
        self._realized_pnl_events: list[RealizedPnLEvent] = []
        self._corporate_action_events: list[CorporateActionAppliedEvent] = []
        self._trading_sessions = trading_sessions
        self._exchanges = exchanges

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

    @property
    def equity_points(self) -> tuple[EquityPoint, ...]:
        return tuple(self._equity_points)

    @property
    def realized_pnl_events(self) -> tuple[RealizedPnLEvent, ...]:
        return tuple(self._realized_pnl_events)

    @property
    def corporate_action_events(self) -> tuple[CorporateActionAppliedEvent, ...]:
        return tuple(self._corporate_action_events)

    @property
    def trading_sessions(self) -> tuple[TradingSession, ...]:
        return self._trading_sessions

    @property
    def exchanges(self) -> tuple[str, ...]:
        return self._exchanges

    def checkpoint(self) -> tuple[int, int, int, int, int, int]:
        return (
            len(self._signals),
            len(self._order_intents),
            len(self._risk_decisions),
            len(self._trace),
            len(self._equity_points),
            len(self._realized_pnl_events),
        )

    def rollback(self, checkpoint: tuple[int, int, int, int, int, int]) -> None:
        signals, intents, decisions, trace, equity_points, realized_events = checkpoint
        del self._signals[signals:]
        del self._order_intents[intents:]
        del self._risk_decisions[decisions:]
        del self._trace[trace:]
        del self._equity_points[equity_points:]
        del self._realized_pnl_events[realized_events:]

    def record_bar(self, bar: Bar) -> None:
        self.record_event("bar", bar.symbol, bar.timestamp)

    def add_signal(self, signal: Signal) -> None:
        self._signals.append(signal)
        self.record_event("signal", signal.symbol, signal.timestamp)

    def add_order_intent(self, intent: OrderIntent) -> None:
        self._order_intents.append(intent)
        self.record_event("order_intent", intent.symbol, intent.created_at)

    def add_risk_decision(self, decision: RiskDecision, *, symbol: str) -> None:
        self._risk_decisions.append(decision)
        event_type = "risk_pass" if decision.decision.value == "pass" else "risk_reject"
        self.record_event(event_type, symbol, decision.timestamp)

    def add_equity_point(self, point: EquityPoint) -> None:
        if self._equity_points and point.timestamp <= self._equity_points[-1].timestamp:
            raise ValueError("EquityPoint timestamps must be strictly increasing.")
        self._equity_points.append(point)

    def add_realized_pnl_event(self, event: RealizedPnLEvent) -> None:
        if event.sequence != len(self._realized_pnl_events) + 1:
            raise ValueError("RealizedPnLEvent sequence must be contiguous.")
        self._realized_pnl_events.append(event)

    def add_corporate_action_event(self, event: CorporateActionAppliedEvent) -> None:
        if event.sequence != len(self._corporate_action_events) + 1:
            raise ValueError("CorporateActionAppliedEvent sequence must be contiguous.")
        self._corporate_action_events.append(event)
        self.record_event(
            "corporate_action_applied", event.symbol, event.effective_timestamp
        )

    def record_event(self, event_type: str, symbol: str, timestamp: datetime) -> None:
        self._trace.append(
            BacktestTraceEntry(
                sequence=len(self._trace) + 1,
                timestamp=timestamp,
                event_type=event_type,
                symbol=symbol,
            )
        )
