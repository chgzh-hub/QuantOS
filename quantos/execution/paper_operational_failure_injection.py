"""Named M5-06 operational failure injection; disabled by default."""

from dataclasses import dataclass
from enum import StrEnum


class PaperOperationalFault(StrEnum):
    DATABASE_UNAVAILABLE = "database_unavailable"
    MIGRATION_MISMATCH = "migration_mismatch"
    RISK_LEDGER_UNAVAILABLE = "risk_ledger_unavailable"
    VENUE_RECOVERY_REQUIRED = "venue_recovery_required"
    RUNTIME_RECOVERY_REQUIRED = "runtime_recovery_required"
    RECONCILIATION_BLOCKER = "reconciliation_blocker"
    MARKET_AUTHORITY_MISMATCH = "market_authority_mismatch"
    MODEL_SET_MISMATCH = "model_set_mismatch"
    GOVERNANCE_ABSENT = "governance_absent"
    GOVERNANCE_HASH_MISMATCH = "governance_hash_mismatch"
    UNKNOWN_KILL_SWITCH = "unknown_kill_switch"
    ADAPTER_UNAVAILABLE = "adapter_unavailable"
    PENDING_RUNTIME_EVENT = "pending_runtime_event"
    PROCESSING_RUNTIME_EVENT = "processing_runtime_event"
    OPEN_ORDER = "open_order"
    AMBIGUOUS_SUBMISSION = "ambiguous_submission"
    MISSING_LOCAL_FILL = "missing_local_fill"
    CANCEL_AMBIGUITY = "cancel_ambiguity"
    RECOVERY_BLOCKER = "recovery_blocker"
    FINAL_INTEGRITY_FAILURE = "final_integrity_failure"


class InjectedPaperOperationalFault(RuntimeError):
    def __init__(self, fault: PaperOperationalFault) -> None:
        self.fault = fault
        super().__init__(f"synthetic paper operational fault: {fault.value}")


@dataclass(frozen=True, slots=True)
class PaperOperationalFailureInjector:
    enabled: frozenset[PaperOperationalFault] = frozenset()

    def inject(self, fault: PaperOperationalFault) -> None:
        if fault in self.enabled:
            raise InjectedPaperOperationalFault(fault)


def required_paper_operational_faults() -> tuple[PaperOperationalFault, ...]:
    return tuple(PaperOperationalFault)
