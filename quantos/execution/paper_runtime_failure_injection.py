"""Named deterministic M5-05 failure injection; disabled by default."""

from dataclasses import dataclass
from enum import StrEnum


class PaperRuntimeFault(StrEnum):
    RUNTIME_SESSION_CREATE = "runtime_session_create"
    RUNTIME_EVENT_PERSIST = "runtime_event_persist"
    EVENT_PROCESSING_CRASH = "event_processing_crash"
    SESSION_OPEN_CRASH = "session_open_crash"
    CONTEXT_INGESTION_CRASH = "context_ingestion_crash"
    MATCHING_EVALUATION_CRASH = "matching_evaluation_crash"
    VENUE_ACCEPT_LOCAL_CRASH = "venue_accept_local_crash"
    VENUE_FILL_LOCAL_CRASH = "venue_fill_local_crash"
    ACCOUNTING_RUNTIME_ACK_LOSS = "accounting_runtime_ack_loss"
    CANCEL_EVENT_CRASH = "cancel_event_crash"
    RECONCILIATION_CRASH = "reconciliation_crash"
    RECOVERY_CRASH = "recovery_crash"
    PAUSE_ACK_LOSS = "pause_ack_loss"
    STOP_ACK_LOSS = "stop_ack_loss"
    RESTART_PENDING_EVENTS = "restart_pending_events"
    RESTART_PROCESSING_EVENTS = "restart_processing_events"
    DUPLICATE_RUNTIME_EVENT = "duplicate_runtime_event"
    RUNTIME_EVENT_IDENTITY_CONFLICT = "runtime_event_identity_conflict"
    REPLAY_DIVERGENCE = "replay_divergence"
    RUNTIME_AUTHORITY_TAMPER = "runtime_authority_tamper"


class InjectedPaperRuntimeFault(RuntimeError):
    def __init__(self, fault: PaperRuntimeFault) -> None:
        self.fault = fault
        super().__init__(f"synthetic paper runtime fault: {fault.value}")


@dataclass(frozen=True, slots=True)
class PaperRuntimeFailureInjector:
    enabled: frozenset[PaperRuntimeFault] = frozenset()

    def inject(self, fault: PaperRuntimeFault) -> None:
        if fault in self.enabled:
            raise InjectedPaperRuntimeFault(fault)


def required_paper_runtime_faults() -> tuple[PaperRuntimeFault, ...]:
    return tuple(PaperRuntimeFault)
