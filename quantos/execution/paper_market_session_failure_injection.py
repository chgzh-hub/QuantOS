"""Named deterministic M5-04 failure injection; disabled by default."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class PaperMarketSessionFault(StrEnum):
    MARKET_SESSION_CREATE = "market_session_create"
    SESSION_TRANSITION_EVENT = "session_transition_event"
    OPEN_TRANSITION_ACK_LOSS = "open_transition_ack_loss"
    HALT_TRANSITION_ACK_LOSS = "halt_transition_ack_loss"
    CLOSE_TRANSITION_PARTIAL = "close_transition_partial"
    ORDERBOOK_RECONSTRUCTION = "orderbook_reconstruction"
    PRIORITY_CONFLICT = "priority_conflict"
    DUPLICATE_MARKET_CONTEXT = "duplicate_market_context"
    CONTEXT_PAYLOAD_CONFLICT = "context_payload_conflict"
    MATCHING_EVALUATION = "matching_evaluation"
    VENUE_FILL_LOCAL_INGESTION = "venue_fill_local_ingestion"
    RESTART_PRE_OPEN = "restart_pre_open"
    RESTART_OPEN = "restart_open"
    RESTART_HALTED = "restart_halted"
    RESTART_DURING_CLOSE = "restart_during_close"
    PARTIAL_FILL_RESTART = "partial_fill_restart"
    DAY_EXPIRY_PARTIAL = "day_expiry_partial"
    REPLAY_DIVERGENCE = "replay_divergence"
    EVENT_SEQUENCE_TAMPER = "event_sequence_tamper"
    ORDERBOOK_SNAPSHOT_TAMPER = "orderbook_snapshot_tamper"


class InjectedPaperMarketSessionFault(RuntimeError):
    def __init__(self, fault: PaperMarketSessionFault) -> None:
        self.fault = fault
        super().__init__(f"synthetic paper market-session fault: {fault.value}")


@dataclass(frozen=True, slots=True)
class PaperMarketSessionFailureInjector:
    enabled: frozenset[PaperMarketSessionFault] = frozenset()

    def inject(self, fault: PaperMarketSessionFault) -> None:
        if fault in self.enabled:
            raise InjectedPaperMarketSessionFault(fault)


def required_paper_market_session_faults() -> tuple[PaperMarketSessionFault, ...]:
    return tuple(PaperMarketSessionFault)
