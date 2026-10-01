"""Named deterministic M4-06 failure injection; never active by default."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ExecutionRecoveryFault(StrEnum):
    AUTHORIZATION_CONSUMED_BEFORE_ATTEMPT_WRITE = (
        "authorization_consumed_before_attempt_write"
    )
    ATTEMPT_WRITE_BEFORE_AUDIT = "attempt_write_before_audit"
    ORDER_WRITE = "order_write"
    ORDER_LINK_WRITE = "order_link_write"
    INITIAL_LIFECYCLE_EVENT = "initial_lifecycle_event"
    SUBMISSION_PRE_SEND_COMMIT = "submission_pre_send_commit"
    ADAPTER_CALL_BEFORE_ACCEPTANCE = "adapter_call_before_acceptance"
    BROKER_ACCEPTED_BEFORE_LOCAL_ACK = "broker_accepted_before_local_ack"
    SUBMISSION_LOCAL_RESULT_WRITE = "submission_local_result_write"
    FILL_WRITE = "fill_write"
    TRADE_WRITE = "trade_write"
    TRADE_LINK_WRITE = "trade_link_write"
    ORDER_FILL_TRANSITION = "order_fill_transition"
    PORTFOLIO_ACCOUNTING_TRANSITION = "portfolio_accounting_transition"
    CANCEL_PENDING_WRITE = "cancel_pending_write"
    BROKER_CANCEL_ACCEPTANCE = "broker_cancel_acceptance"
    CANCEL_RESULT_PERSISTENCE = "cancel_result_persistence"
    LIFECYCLE_CANCEL_TRANSITION = "lifecycle_cancel_transition"
    DATABASE_UNAVAILABLE = "database_unavailable"
    REDIS_UNAVAILABLE = "redis_unavailable"
    RESTART_MAJOR_STAGE = "restart_major_stage"


class InjectedExecutionRecoveryFault(RuntimeError):
    def __init__(self, fault: ExecutionRecoveryFault) -> None:
        self.fault = fault
        super().__init__(f"synthetic execution recovery fault: {fault.value}")


@dataclass(frozen=True, slots=True)
class ExecutionRecoveryFailureInjector:
    enabled: frozenset[ExecutionRecoveryFault] = frozenset()

    def inject(self, fault: ExecutionRecoveryFault) -> None:
        if fault in self.enabled:
            raise InjectedExecutionRecoveryFault(fault)


def required_execution_recovery_faults() -> tuple[ExecutionRecoveryFault, ...]:
    return tuple(ExecutionRecoveryFault)
