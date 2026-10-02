"""Named deterministic M5-03 failure injection; never active by default."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class PaperVenueFault(StrEnum):
    SESSION_WRITE = "session_write"
    VENUE_ORDER_WRITE = "venue_order_write"
    VENUE_EVENT_WRITE = "venue_event_write"
    VENUE_FILL_WRITE = "venue_fill_write"
    VENUE_ACCEPTED_BEFORE_LOCAL_ACK = "venue_accepted_before_local_ack"
    VENUE_FILL_BEFORE_LOCAL_INGESTION = "venue_fill_before_local_ingestion"
    VENUE_CANCELLED_BEFORE_LOCAL_ACK = "venue_cancelled_before_local_ack"
    RESTART_AFTER_SESSION_OPEN = "restart_after_session_open"
    RESTART_AFTER_ORDER_ACCEPTED = "restart_after_order_accepted"
    RESTART_AFTER_PARTIAL_FILL = "restart_after_partial_fill"
    RESTART_AFTER_FULL_FILL = "restart_after_full_fill"
    RESTART_AFTER_CANCEL = "restart_after_cancel"
    SESSION_AUTHORITY_MISMATCH = "session_authority_mismatch"
    MODEL_SET_MISMATCH = "model_set_mismatch"
    MARKET_AUTHORITY_MISMATCH = "market_authority_mismatch"
    CLIENT_ORDER_ID_CONFLICT = "client_order_id_conflict"
    VENUE_FILL_TAMPER = "venue_fill_tamper"
    EVENT_SEQUENCE_TAMPER = "event_sequence_tamper"
    REPLAY_DIVERGENCE = "replay_divergence"
    LOCAL_VENUE_RECONCILIATION_DIVERGENCE = (
        "local_venue_reconciliation_divergence"
    )


class InjectedPaperVenueFault(RuntimeError):
    def __init__(self, fault: PaperVenueFault) -> None:
        self.fault = fault
        super().__init__(f"synthetic paper venue fault: {fault.value}")


@dataclass(frozen=True, slots=True)
class PaperVenueFailureInjector:
    enabled: frozenset[PaperVenueFault] = frozenset()

    def inject(self, fault: PaperVenueFault) -> None:
        if fault in self.enabled:
            raise InjectedPaperVenueFault(fault)


def required_paper_venue_faults() -> tuple[PaperVenueFault, ...]:
    return tuple(PaperVenueFault)
