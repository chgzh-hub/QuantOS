"""Deterministic in-memory broker used only by M4 synthetic tests."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from quantos.core.enums import Side
from quantos.execution.broker_fill import BrokerFillEvent
from quantos.execution.broker_submission import (
    BrokerAdapterCallError,
    BrokerAdapterIdentity,
    BrokerLookupStatus,
    BrokerStatusLookup,
    BrokerSubmissionError,
    BrokerSubmissionErrorCode,
    BrokerSubmissionRequest,
    BrokerSubmissionResult,
    BrokerSubmissionStatus,
)
from quantos.portfolio.models import portfolio_semantic_hash


class FakeBrokerMode(StrEnum):
    ACCEPT = "accept"
    REJECT = "reject"
    FAIL_BEFORE_SEND = "fail_before_send"
    ACCEPT_THEN_ACK_LOSS = "accept_then_ack_loss"
    UNKNOWN_AFTER_SEND = "unknown_after_send"


class FakeBrokerAdapter:
    """No-network adapter with deterministic submit and lookup outcomes."""

    def __init__(self, *, mode: FakeBrokerMode, clock: datetime) -> None:
        self._mode = mode
        self._clock = clock
        self._identity = BrokerAdapterIdentity.create_fake(
            adapter_id="quantos.fake-broker", version="1.0.0"
        )
        self._requests: dict[str, str] = {}
        self._lookups: dict[str, BrokerStatusLookup] = {}
        self.submit_calls = 0
        self.lookup_calls = 0
        self.cancel_calls = 0

    @property
    def identity(self) -> BrokerAdapterIdentity:
        return self._identity

    async def submit_order(
        self, request: BrokerSubmissionRequest
    ) -> BrokerSubmissionResult:
        self.submit_calls += 1
        existing = self._requests.get(request.client_order_id)
        if existing is not None and existing != request.request_hash:
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.CLIENT_ORDER_ID_CONFLICT
            )
        self._requests[request.client_order_id] = request.request_hash
        if self._mode is FakeBrokerMode.FAIL_BEFORE_SEND:
            raise BrokerAdapterCallError(
                BrokerSubmissionErrorCode.BROKER_SUBMISSION_FAILED_BEFORE_SEND,
                sent=False,
            )
        broker_hash = portfolio_semantic_hash(
            {"client_order_id": request.client_order_id}
        )
        broker_id = f"fake-{broker_hash[:24]}"
        if self._mode is FakeBrokerMode.REJECT:
            self._lookups[request.client_order_id] = self._lookup(
                request.client_order_id,
                BrokerLookupStatus.FOUND_REJECTED,
                None,
                "FAKE_BROKER_EXPLICIT_REJECT",
            )
            return BrokerSubmissionResult.create(
                request=request,
                status=BrokerSubmissionStatus.REJECTED,
                broker_order_id=None,
                accepted_at=None,
                reason_code="FAKE_BROKER_EXPLICIT_REJECT",
                adapter_identity_hash=self.identity.identity_hash,
            )
        if self._mode is FakeBrokerMode.UNKNOWN_AFTER_SEND:
            self._lookups[request.client_order_id] = self._lookup(
                request.client_order_id,
                BrokerLookupStatus.UNKNOWN,
                None,
                "FAKE_BROKER_STATUS_UNKNOWN",
            )
            raise BrokerAdapterCallError(
                BrokerSubmissionErrorCode.BROKER_SUBMISSION_AMBIGUOUS, sent=True
            )
        self._lookups[request.client_order_id] = self._lookup(
            request.client_order_id,
            BrokerLookupStatus.FOUND_ACCEPTED,
            broker_id,
            "FAKE_BROKER_FOUND_ACCEPTED",
        )
        if self._mode is FakeBrokerMode.ACCEPT_THEN_ACK_LOSS:
            raise BrokerAdapterCallError(
                BrokerSubmissionErrorCode.BROKER_ACK_LOST, sent=True
            )
        return BrokerSubmissionResult.create(
            request=request,
            status=BrokerSubmissionStatus.SUBMITTED,
            broker_order_id=broker_id,
            accepted_at=self._clock,
            reason_code="FAKE_BROKER_ACCEPTED",
            adapter_identity_hash=self.identity.identity_hash,
        )

    async def get_order_status(self, client_order_id: str) -> BrokerStatusLookup:
        self.lookup_calls += 1
        return self._lookups.get(
            client_order_id,
            self._lookup(
                client_order_id,
                BrokerLookupStatus.NOT_FOUND,
                None,
                "FAKE_BROKER_STRONG_NOT_FOUND",
            ),
        )

    async def cancel_order(self, client_order_id: str) -> None:
        self.cancel_calls += 1
        raise BrokerSubmissionError(
            BrokerSubmissionErrorCode.BROKER_ADAPTER_NOT_ENABLED
        )

    def create_fill(
        self,
        *,
        client_order_id: str,
        broker_order_id: str,
        broker_fill_id: str,
        order_id: UUID,
        symbol: str,
        side: Side,
        quantity: Decimal,
        price: Decimal,
        commission: Decimal,
        fill_timestamp: datetime,
        received_at: datetime,
        sequence: int | None = None,
    ) -> BrokerFillEvent:
        """Emit a deterministic synthetic fill without network access."""
        return BrokerFillEvent.create(
            adapter=self.identity,
            client_order_id=client_order_id,
            broker_order_id=broker_order_id,
            broker_fill_id=broker_fill_id,
            order_id=order_id,
            symbol=symbol,
            side=side,
            fill_quantity=quantity,
            fill_price=price,
            commission=commission,
            fill_timestamp=fill_timestamp,
            received_at=received_at,
            broker_sequence=sequence,
        )

    def set_lookup_outcome(self, lookup: BrokerStatusLookup) -> None:
        self._lookups[lookup.client_order_id] = lookup

    def _lookup(
        self,
        client_order_id: str,
        status: BrokerLookupStatus,
        broker_order_id: str | None,
        reason_code: str,
    ) -> BrokerStatusLookup:
        return BrokerStatusLookup.create(
            client_order_id=client_order_id,
            status=status,
            broker_order_id=broker_order_id,
            strong_not_found=status is BrokerLookupStatus.NOT_FOUND,
            reason_code=reason_code,
            observed_at=self._clock,
            adapter_identity_hash=self.identity.identity_hash,
        )
