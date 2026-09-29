"""Deterministic engineering-only M3-07 failure injection."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from quantos.recovery.models import RecoveryFault


class InjectedRecoveryFault(RuntimeError):
    """A named, sanitized, deterministic synthetic failure."""

    def __init__(self, fault: RecoveryFault) -> None:
        self.fault = fault
        super().__init__(f"synthetic recovery fault: {fault.value}")


@dataclass(frozen=True, slots=True)
class FailureInjector:
    """Enable exactly named faults; disabled instances have no effect."""

    enabled: frozenset[RecoveryFault] = frozenset()

    def inject(self, fault: RecoveryFault) -> None:
        if fault in self.enabled:
            raise InjectedRecoveryFault(fault)

    def run(self, fault: RecoveryFault, operation: Callable[[], object]) -> object:
        self.inject(fault)
        return operation()


def required_fault_registry() -> tuple[RecoveryFault, ...]:
    """Return the frozen complete required registry in enum order."""
    return tuple(RecoveryFault)
