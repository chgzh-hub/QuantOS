"""Typed dispatcher boundary from Paper runtime events to existing M4/M5 services."""

from __future__ import annotations

from typing import Protocol

from quantos.execution.paper_runtime import (
    PaperRuntimeCrashDisposition,
    PaperRuntimeDispatcher,
    PaperRuntimeEvent,
    PaperRuntimeEventRecord,
    PaperRuntimeEventResult,
    PaperRuntimeEventType,
)


class ExistingPaperExecutionServices(Protocol):
    """Adapters must delegate to formal services, never duplicate their logic."""

    async def transition_market_session(
        self, event: PaperRuntimeEvent
    ) -> PaperRuntimeEventResult: ...

    async def record_market_context(
        self, event: PaperRuntimeEvent
    ) -> PaperRuntimeEventResult: ...

    async def submit_authorized_execution(
        self, event: PaperRuntimeEvent
    ) -> PaperRuntimeEventResult: ...

    async def evaluate_matching(
        self, event: PaperRuntimeEvent
    ) -> PaperRuntimeEventResult: ...

    async def ingest_venue_fill(
        self, event: PaperRuntimeEvent
    ) -> PaperRuntimeEventResult: ...

    async def cancel_order(
        self, event: PaperRuntimeEvent
    ) -> PaperRuntimeEventResult: ...

    async def reconcile(self, event: PaperRuntimeEvent) -> PaperRuntimeEventResult: ...

    async def recover(self, event: PaperRuntimeEvent) -> PaperRuntimeEventResult: ...

    async def inspect_processing_event(
        self, event: PaperRuntimeEvent, record: PaperRuntimeEventRecord
    ) -> PaperRuntimeCrashDisposition: ...

    async def summarize(
        self,
    ) -> tuple[
        tuple[str, ...], tuple[str, ...], tuple[str, ...], str, dict[str, str], str
    ]: ...


class PaperRuntimeServiceDispatcher(PaperRuntimeDispatcher):
    """Routes only; economic authority remains in existing formal services."""

    def __init__(self, services: ExistingPaperExecutionServices) -> None:
        self._services = services

    async def process(self, event: PaperRuntimeEvent) -> PaperRuntimeEventResult:
        routes = {
            PaperRuntimeEventType.MARKET_SESSION_TRANSITION: (
                self._services.transition_market_session
            ),
            PaperRuntimeEventType.MARKET_CONTEXT_RECEIVED: (
                self._services.record_market_context
            ),
            PaperRuntimeEventType.ORDER_AVAILABLE_FOR_SUBMISSION: (
                self._services.submit_authorized_execution
            ),
            PaperRuntimeEventType.MATCHING_EVALUATION_REQUESTED: (
                self._services.evaluate_matching
            ),
            PaperRuntimeEventType.VENUE_FILL_AVAILABLE: (
                self._services.ingest_venue_fill
            ),
            PaperRuntimeEventType.CANCEL_REQUESTED: self._services.cancel_order,
            PaperRuntimeEventType.RECONCILIATION_REQUESTED: (self._services.reconcile),
            PaperRuntimeEventType.RECOVERY_REQUESTED: self._services.recover,
        }
        handler = routes.get(event.event_type)
        if handler is None:
            return PaperRuntimeEventResult.create(outcome="NO_SERVICE_ACTION_REQUIRED")
        return await handler(event)

    async def inspect_processing_event(
        self, event: PaperRuntimeEvent, record: PaperRuntimeEventRecord
    ) -> PaperRuntimeCrashDisposition:
        return await self._services.inspect_processing_event(event, record)

    async def summarize(
        self,
    ) -> tuple[
        tuple[str, ...], tuple[str, ...], tuple[str, ...], str, dict[str, str], str
    ]:
        return await self._services.summarize()


class PaperRuntimeRecoveryCoordinator:
    """Combines M4/M5 inspection outcomes into one runtime-level disposition."""

    @staticmethod
    def combine(
        *,
        execution_safe: bool,
        venue_safe: bool,
        reconciliation_required: bool,
        manual_review_required: bool,
    ) -> PaperRuntimeCrashDisposition:
        if reconciliation_required or manual_review_required:
            return PaperRuntimeCrashDisposition.RECONCILIATION_REQUIRED
        if execution_safe and venue_safe:
            return PaperRuntimeCrashDisposition.SAFE_RETRY
        return PaperRuntimeCrashDisposition.COMPLETED
