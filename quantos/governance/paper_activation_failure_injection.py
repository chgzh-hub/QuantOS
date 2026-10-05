"""Deterministic engineering-only fault injection for M6 governance tests."""

from __future__ import annotations

from quantos.governance.paper_activation_artifacts import M6FailureInjection


class InjectedPaperActivationFault(RuntimeError):
    """Safe synthetic fault raised only at an explicitly armed test seam."""

    def __init__(self, fault: M6FailureInjection) -> None:
        self.fault = fault
        super().__init__(f"injected M6 Paper activation fault: {fault.value}")


class PaperActivationFailureInjector:
    """Immutable set of armed fault seams; production default is empty."""

    def __init__(self, *faults: M6FailureInjection) -> None:
        self._faults = frozenset(faults)

    @property
    def armed_faults(self) -> frozenset[M6FailureInjection]:
        return self._faults

    def hit(self, fault: M6FailureInjection) -> None:
        if fault in self._faults:
            raise InjectedPaperActivationFault(fault)


def required_paper_activation_faults() -> tuple[M6FailureInjection, ...]:
    """Return the complete frozen M6-01 fault registry."""

    return tuple(M6FailureInjection)
