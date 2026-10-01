"""Deterministic, network-free cancellation adapter for M4 tests."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from quantos.execution.broker_cancellation import (
    BrokerCancellationAdapter,
    BrokerCancelRequest,
    BrokerCancelResult,
    BrokerOrderState,
    BrokerOrderStatusReport,
    CancelAdapterCallError,
    CancelErrorCode,
    CancelResultStatus,
)
from quantos.execution.broker_submission import BrokerAdapterIdentity


class FakeCancelMode(StrEnum):
    CANCEL_ACCEPT = "cancel_accept"
    CANCEL_REJECT = "cancel_reject"
    CANCEL_FAIL_BEFORE_SEND = "cancel_fail_before_send"
    CANCEL_ACCEPT_THEN_ACK_LOSS = "cancel_accept_then_ack_loss"
    CANCEL_UNKNOWN = "cancel_unknown"


class FakeBrokerCancellationAdapter(BrokerCancellationAdapter):
    """In-memory adapter with explicit deterministic failure seams."""

    def __init__(self, *, mode: FakeCancelMode, clock: datetime) -> None:
        self._mode = mode
        self._clock = clock
        self._identity = BrokerAdapterIdentity.create_fake(
            adapter_id="quantos.fake-broker", version="1.0.0"
        )
        self._statuses: dict[str, BrokerOrderStatusReport] = {}
        self.cancel_calls = 0
        self.status_lookup_calls = 0

    @property
    def identity(self) -> BrokerAdapterIdentity:
        return self._identity

    async def cancel_order(self, request: BrokerCancelRequest) -> BrokerCancelResult:
        self.cancel_calls += 1
        self._validate(request)
        if self._mode is FakeCancelMode.CANCEL_FAIL_BEFORE_SEND:
            raise CancelAdapterCallError(
                CancelErrorCode.CANCEL_FAILED_BEFORE_SEND, sent=False
            )
        if self._mode is FakeCancelMode.CANCEL_REJECT:
            self._statuses[request.client_order_id or ""] = self._report(
                request, BrokerOrderState.OPEN
            )
            return BrokerCancelResult.create(
                request=request,
                status=CancelResultStatus.REJECTED,
                reason_code="FAKE_BROKER_CANCEL_REJECTED",
                acknowledged_at=self._clock,
                cancel_effective_at=None,
            )
        if self._mode is FakeCancelMode.CANCEL_UNKNOWN:
            self._statuses[request.client_order_id or ""] = self._report(
                request, BrokerOrderState.UNKNOWN
            )
            raise CancelAdapterCallError(CancelErrorCode.CANCEL_AMBIGUOUS, sent=True)
        self._statuses[request.client_order_id or ""] = self._report(
            request, BrokerOrderState.CANCELLED
        )
        if self._mode is FakeCancelMode.CANCEL_ACCEPT_THEN_ACK_LOSS:
            raise CancelAdapterCallError(CancelErrorCode.CANCEL_AMBIGUOUS, sent=True)
        return BrokerCancelResult.create(
            request=request,
            status=CancelResultStatus.CANCELLED,
            reason_code="FAKE_BROKER_CANCELLED",
            acknowledged_at=self._clock,
            cancel_effective_at=self._clock,
        )

    async def get_broker_order_status(
        self, request: BrokerCancelRequest
    ) -> BrokerOrderStatusReport:
        self.status_lookup_calls += 1
        self._validate(request)
        return self._statuses.get(
            request.client_order_id or "",
            self._report(request, BrokerOrderState.NOT_FOUND),
        )

    def set_order_status(self, report: BrokerOrderStatusReport) -> None:
        self._statuses[report.client_order_id] = report

    def create_status(
        self,
        request: BrokerCancelRequest,
        state: BrokerOrderState,
        *,
        cumulative_filled_quantity: str | None = None,
    ) -> BrokerOrderStatusReport:
        from decimal import Decimal

        return self._report(
            request,
            state,
            cumulative=None
            if cumulative_filled_quantity is None
            else Decimal(cumulative_filled_quantity),
        )

    def _report(
        self,
        request: BrokerCancelRequest,
        state: BrokerOrderState,
        *,
        cumulative: object = None,
    ) -> BrokerOrderStatusReport:
        from decimal import Decimal

        quantity = cumulative if isinstance(cumulative, Decimal) else None
        return BrokerOrderStatusReport.create(
            client_order_id=request.client_order_id or "missing-client-order-id",
            broker_order_id=request.broker_order_id or "missing-broker-order-id",
            state=state,
            cumulative_filled_quantity=quantity,
            cancel_effective_at=self._clock
            if state is BrokerOrderState.CANCELLED
            else None,
            observed_at=self._clock,
            adapter_identity_hash=self.identity.identity_hash,
        )

    def _validate(self, request: BrokerCancelRequest) -> None:
        if request.local_only:
            raise CancelAdapterCallError(CancelErrorCode.CANCEL_NOT_ALLOWED, sent=False)
        if request.adapter_identity_hash != self.identity.identity_hash:
            raise CancelAdapterCallError(
                CancelErrorCode.ADAPTER_AUTHORITY_MISMATCH, sent=False
            )
