"""Broker-neutral cancellation, race, and reconciliation contracts."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Literal, Protocol, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.enums import OrderStatus
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import SemanticVersion, Sha256Hex
from quantos.core.types import NonEmptyStr, NonNegativeDecimal, UtcDateTime
from quantos.execution.broker_submission import (
    BrokerAdapterIdentity,
    OrderSubmissionBundle,
    SubmissionIntegrityChecker,
)

if TYPE_CHECKING:
    from quantos.execution.broker_fill import FillProcessingResult
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.execution_handoff import ExecutionEnvironment

POLICY_NS = UUID("71e1902f-e62e-5e12-9729-0ca1d8a06537")
REQUEST_NS = UUID("90787039-e961-5a13-a8e8-8a4780be835c")
RESULT_NS = UUID("c9f701b7-1331-5964-b500-e64482ef73b1")
RECORD_NS = UUID("ff6f753f-0314-54d6-89ad-77ab83db82bf")
EVENT_NS = UUID("46ae404d-e4e4-5cbf-b4c3-8dc4631bb434")
STATUS_NS = UUID("7f42cc89-a384-5181-900a-b74773a20d7d")
RECON_NS = UUID("3fe1bad6-4434-56ff-98e7-d05a0ab74b1b")
AUDIT_NS = UUID("03881a22-a71c-5236-bef5-eb0789ac242f")
_H = TypeVar("_H", bound=DomainModel)


class CancelState(StrEnum):
    PENDING = "pending"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    AMBIGUOUS = "ambiguous"
    FAILED_BEFORE_SEND = "failed_before_send"
    NOT_NEEDED = "not_needed"


class CancelResultStatus(StrEnum):
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class CancelEventType(StrEnum):
    PENDING = "pending"
    SEND_STARTED = "send_started"
    ACK_CANCELLED = "ack_cancelled"
    ACK_REJECTED = "ack_rejected"
    AMBIGUOUS = "ambiguous"
    RECONCILED = "reconciled"
    FAILED_BEFORE_SEND = "failed_before_send"
    SAFE_RETRY = "safe_retry"
    LOCAL_CANCELLED = "local_cancelled"


class BrokerOrderState(StrEnum):
    CANCELLED = "cancelled"
    FILLED = "filled"
    PARTIALLY_FILLED = "partially_filled"
    OPEN = "open"
    REJECTED = "rejected"
    NOT_FOUND = "not_found"
    UNKNOWN = "unknown"


class ReconciliationOutcome(StrEnum):
    CONSISTENT = "consistent"
    LOCAL_BEHIND_BROKER = "local_behind_broker"
    BROKER_BEHIND_LOCAL = "broker_behind_local"
    FILL_RECONCILIATION_REQUIRED = "fill_reconciliation_required"
    CANCEL_RECONCILIATION_REQUIRED = "cancel_reconciliation_required"
    ORDER_STATE_DIVERGENCE = "order_state_divergence"
    UNKNOWN = "unknown"


class ReconciliationAction(StrEnum):
    NO_ACTION = "no_action"
    APPLY_CANCEL_TRANSITION = "apply_cancel_transition"
    FETCH_MISSING_FILLS = "fetch_missing_fills"
    RECONCILE_SUBMISSION = "reconcile_submission"
    RECONCILE_CANCEL = "reconcile_cancel"
    MANUAL_REVIEW_REQUIRED = "manual_review_required"
    BLOCK_ORDER_ACTIONS = "block_order_actions"


class CancelErrorCode(StrEnum):
    CANCEL_NOT_ALLOWED = "CANCEL_NOT_ALLOWED"
    CANCEL_ALREADY_FINAL = "CANCEL_ALREADY_FINAL"
    CANCEL_FAILED_BEFORE_SEND = "CANCEL_FAILED_BEFORE_SEND"
    CANCEL_REJECTED = "CANCEL_REJECTED"
    CANCEL_AMBIGUOUS = "CANCEL_AMBIGUOUS"
    CANCEL_RECONCILIATION_REQUIRED = "CANCEL_RECONCILIATION_REQUIRED"
    CANCEL_IDENTITY_CONFLICT = "CANCEL_IDENTITY_CONFLICT"
    CANCEL_STATE_DIVERGENCE = "CANCEL_STATE_DIVERGENCE"
    BROKER_LOCAL_ORDER_DIVERGENCE = "BROKER_LOCAL_ORDER_DIVERGENCE"
    MISSING_BROKER_FILL_FACTS = "MISSING_BROKER_FILL_FACTS"
    POST_CANCEL_FILL_RECONCILIATION_REQUIRED = (
        "POST_CANCEL_FILL_RECONCILIATION_REQUIRED"
    )
    CANCEL_EFFECTIVE_BOUNDARY_UNKNOWN = "CANCEL_EFFECTIVE_BOUNDARY_UNKNOWN"
    ORDER_RECONCILIATION_BLOCKED = "ORDER_RECONCILIATION_BLOCKED"
    ADAPTER_AUTHORITY_MISMATCH = "ADAPTER_AUTHORITY_MISMATCH"


class CancelProcessingError(RuntimeError):
    def __init__(self, code: CancelErrorCode) -> None:
        self.code = code
        super().__init__(code.value)


class CancelAdapterCallError(CancelProcessingError):
    def __init__(self, code: CancelErrorCode, *, sent: bool) -> None:
        self.sent = sent
        super().__init__(code)


class BrokerCancelPolicy(DomainModel):
    cancel_policy_id: UUID
    version: SemanticVersion
    environment: Literal[ExecutionEnvironment.SIMULATION]
    adapter_identity_hash: Sha256Hex
    max_direct_cancel_attempts: Literal[1]
    ambiguity_behavior: Literal["BLOCK_AND_RECONCILE"]
    reconciliation_requirement: Literal["BROKER_ORDER_STATUS_LOOKUP_REQUIRED"]
    cancel_fill_race_behavior: Literal[
        "EFFECTIVE_BOUNDARY_REQUIRED_POST_BOUNDARY_BLOCK"
    ]
    authority: Literal[
        "TESTING_FAKE_BROKER_ONLY",
        "PAPER_BROKER_ENGINEERING_SIMULATION_ONLY",
    ]
    created_at: UtcDateTime
    cancel_policy_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls, *, version: str, adapter: BrokerAdapterIdentity, created_at: datetime
    ) -> BrokerCancelPolicy:
        return _finalize(
            cls,
            {
                "version": version,
                "environment": ExecutionEnvironment.SIMULATION,
                "adapter_identity_hash": adapter.identity_hash,
                "max_direct_cancel_attempts": 1,
                "ambiguity_behavior": "BLOCK_AND_RECONCILE",
                "reconciliation_requirement": "BROKER_ORDER_STATUS_LOOKUP_REQUIRED",
                "cancel_fill_race_behavior": (
                    "EFFECTIVE_BOUNDARY_REQUIRED_POST_BOUNDARY_BLOCK"
                ),
                "authority": (
                    "TESTING_FAKE_BROKER_ONLY"
                    if adapter.authority == "DETERMINISTIC_FAKE_BROKER_ONLY"
                    else "PAPER_BROKER_ENGINEERING_SIMULATION_ONLY"
                ),
                "created_at": created_at,
            },
            "cancel_policy",
            POLICY_NS,
        )

    @model_validator(mode="after")
    def check(self) -> Self:
        _validate(self, "cancel_policy", POLICY_NS)
        return self


class BrokerCancelRequest(DomainModel):
    cancel_request_id: UUID
    order_id: UUID
    client_order_id: NonEmptyStr | None
    broker_order_id: NonEmptyStr | None
    submission_record_id: UUID | None
    execution_attempt_id: UUID
    execution_request_id: UUID
    authorization_id: UUID
    adapter_id: NonEmptyStr
    adapter_version: SemanticVersion
    adapter_identity_hash: Sha256Hex
    cancel_policy_hash: Sha256Hex
    local_only: bool
    created_at: UtcDateTime
    request_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        order_id: UUID,
        execution_attempt_id: UUID,
        execution_request_id: UUID,
        authorization_id: UUID,
        adapter: BrokerAdapterIdentity,
        policy: BrokerCancelPolicy,
        created_at: datetime,
        submission: OrderSubmissionBundle | None,
    ) -> BrokerCancelRequest:
        local = submission is None
        client_order_id: str | None = None
        broker_order_id: str | None = None
        submission_record_id: UUID | None = None
        if submission is not None:
            if (
                submission.broker_link is None
                or submission.record.broker_order_id is None
            ):
                raise CancelProcessingError(CancelErrorCode.CANCEL_NOT_ALLOWED)
            client_order_id = submission.record.client_order_id
            broker_order_id = submission.record.broker_order_id
            submission_record_id = submission.record.submission_record_id
        return _finalize(
            cls,
            {
                "order_id": order_id,
                "client_order_id": client_order_id,
                "broker_order_id": broker_order_id,
                "submission_record_id": submission_record_id,
                "execution_attempt_id": execution_attempt_id,
                "execution_request_id": execution_request_id,
                "authorization_id": authorization_id,
                "adapter_id": adapter.adapter_id,
                "adapter_version": adapter.version,
                "adapter_identity_hash": adapter.identity_hash,
                "cancel_policy_hash": policy.cancel_policy_hash,
                "local_only": local,
                "created_at": created_at,
            },
            "cancel_request",
            REQUEST_NS,
            id_field="cancel_request_id",
            hash_field="request_hash",
        )

    @model_validator(mode="after")
    def check(self) -> Self:
        if self.local_only != (
            self.client_order_id is None
            and self.broker_order_id is None
            and self.submission_record_id is None
        ):
            raise ValueError("local cancel identity differs")
        _validate(
            self,
            "cancel_request",
            REQUEST_NS,
            id_field="cancel_request_id",
            hash_field="request_hash",
        )
        return self


class BrokerCancelResult(DomainModel):
    cancel_result_id: UUID
    cancel_request_id: UUID
    request_hash: Sha256Hex
    broker_order_id: NonEmptyStr
    status: CancelResultStatus
    reason_code: NonEmptyStr
    acknowledged_at: UtcDateTime | None
    cancel_effective_at: UtcDateTime | None
    retriable: Literal[False]
    ambiguity: Literal[False]
    result_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        request: BrokerCancelRequest,
        status: CancelResultStatus,
        reason_code: str,
        acknowledged_at: datetime,
        cancel_effective_at: datetime | None,
    ) -> BrokerCancelResult:
        if request.broker_order_id is None:
            raise CancelProcessingError(CancelErrorCode.CANCEL_NOT_ALLOWED)
        if (status is CancelResultStatus.CANCELLED) != (
            cancel_effective_at is not None
        ):
            raise ValueError("cancel effective boundary differs")
        return _finalize(
            cls,
            {
                "cancel_request_id": request.cancel_request_id,
                "request_hash": request.request_hash,
                "broker_order_id": request.broker_order_id,
                "status": status,
                "reason_code": reason_code,
                "acknowledged_at": acknowledged_at,
                "cancel_effective_at": cancel_effective_at,
                "retriable": False,
                "ambiguity": False,
            },
            "cancel_result",
            RESULT_NS,
            hash_field="result_hash",
        )

    @model_validator(mode="after")
    def check(self) -> Self:
        _validate(self, "cancel_result", RESULT_NS, hash_field="result_hash")
        return self


class BrokerOrderStatusReport(DomainModel):
    status_report_id: UUID
    client_order_id: NonEmptyStr
    broker_order_id: NonEmptyStr
    state: BrokerOrderState
    cumulative_filled_quantity: NonNegativeDecimal | None
    cancel_effective_at: UtcDateTime | None
    observed_at: UtcDateTime
    adapter_identity_hash: Sha256Hex
    report_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        client_order_id: str,
        broker_order_id: str,
        state: BrokerOrderState,
        cumulative_filled_quantity: Decimal | None,
        cancel_effective_at: datetime | None,
        observed_at: datetime,
        adapter_identity_hash: str,
    ) -> BrokerOrderStatusReport:
        if state is BrokerOrderState.CANCELLED and cancel_effective_at is None:
            raise ValueError("cancelled broker status requires effective boundary")
        if (
            state in {BrokerOrderState.FILLED, BrokerOrderState.PARTIALLY_FILLED}
            and cumulative_filled_quantity is None
        ):
            raise ValueError("filled status requires quantity")
        return _finalize(
            cls,
            {
                "client_order_id": client_order_id,
                "broker_order_id": broker_order_id,
                "state": state,
                "cumulative_filled_quantity": cumulative_filled_quantity,
                "cancel_effective_at": cancel_effective_at,
                "observed_at": observed_at,
                "adapter_identity_hash": adapter_identity_hash,
            },
            "status_report",
            STATUS_NS,
            hash_field="report_hash",
        )

    @model_validator(mode="after")
    def check(self) -> Self:
        _validate(self, "status_report", STATUS_NS, hash_field="report_hash")
        return self


class OrderCancelRecord(DomainModel):
    cancel_record_id: UUID
    order_id: UUID
    request_hash: Sha256Hex
    client_order_id: NonEmptyStr | None
    broker_order_id: NonEmptyStr | None
    adapter_identity_hash: Sha256Hex
    state: CancelState
    sequence: int
    send_attempts: int
    latest_result_hash: Sha256Hex | None
    cancel_effective_at: UtcDateTime | None
    created_at: UtcDateTime
    updated_at: UtcDateTime
    record_hash: Sha256Hex

    @model_validator(mode="after")
    def check(self) -> Self:
        if self.sequence <= 0:
            raise ValueError("cancel sequence differs")
        if self.send_attempts not in {0, 1}:
            raise ValueError("cancel send attempts differ")
        if (self.state is CancelState.CANCELLED) != (
            self.cancel_effective_at is not None
        ):
            raise ValueError("cancel boundary state differs")
        expected = portfolio_semantic_hash(
            self.model_dump(mode="json", exclude={"record_hash"})
        )
        if self.record_hash != expected or self.cancel_record_id != uuid5(
            RECORD_NS, self.request_hash
        ):
            raise ValueError("cancel record identity differs")
        return self


class OrderCancelEvent(DomainModel):
    cancel_event_id: UUID
    cancel_record_id: UUID
    sequence: int
    event_type: CancelEventType
    state_before: CancelState | None
    state_after: CancelState
    request_hash: Sha256Hex
    result_or_report_hash: Sha256Hex | None
    effective_at: UtcDateTime
    reason_code: NonEmptyStr
    record_after: OrderCancelRecord
    event_hash: Sha256Hex

    @model_validator(mode="after")
    def check(self) -> Self:
        if self.sequence <= 0 or self.record_after.state is not self.state_after:
            _bad("cancel event differs")
        _validate(
            self,
            "cancel_event",
            EVENT_NS,
            id_field="cancel_event_id",
            hash_field="event_hash",
        )
        return self


class BrokerOrderReconciliationRecord(DomainModel):
    reconciliation_record_id: UUID
    order_id: UUID
    cancel_record_id: UUID
    sequence: int
    local_status: OrderStatus
    local_filled_quantity: NonNegativeDecimal
    broker_state: BrokerOrderState
    broker_filled_quantity: NonNegativeDecimal | None
    client_order_id: NonEmptyStr
    broker_order_id: NonEmptyStr
    outcome: ReconciliationOutcome
    required_action: ReconciliationAction
    cancel_effective_at: UtcDateTime | None
    observed_at: UtcDateTime
    status_report_hash: Sha256Hex
    record_hash: Sha256Hex

    @model_validator(mode="after")
    def check(self) -> Self:
        if self.sequence <= 0:
            _bad("reconciliation sequence differs")
        _validate(
            self,
            "reconciliation_record",
            RECON_NS,
            id_field="reconciliation_record_id",
            hash_field="record_hash",
        )
        return self


class OrderCancelAuditRecord(DomainModel):
    audit_id: UUID
    order_id: UUID
    submission_record_id: UUID | None
    cancel_record_id: UUID
    adapter_identity_hash: Sha256Hex
    reconciliation_record_id: UUID | None
    lifecycle_event_identity: NonEmptyStr | None
    cancel_effective_at: UtcDateTime | None
    result_hash: Sha256Hex | None
    state: CancelState
    sequence: int
    race_fact_hash: Sha256Hex | None
    reason_code: NonEmptyStr
    audit_hash: Sha256Hex

    @model_validator(mode="after")
    def check(self) -> Self:
        _validate(self, "audit", AUDIT_NS)
        return self


class OrderCancelBundle(DomainModel):
    request: BrokerCancelRequest
    record: OrderCancelRecord
    events: tuple[OrderCancelEvent, ...]
    reconciliations: tuple[BrokerOrderReconciliationRecord, ...]
    audits: tuple[OrderCancelAuditRecord, ...]


class BrokerCancellationAdapter(Protocol):
    @property
    def identity(self) -> BrokerAdapterIdentity: ...
    async def cancel_order(
        self, request: BrokerCancelRequest
    ) -> BrokerCancelResult: ...
    async def get_broker_order_status(
        self, request: BrokerCancelRequest
    ) -> BrokerOrderStatusReport: ...


def create_cancel_record(
    request: BrokerCancelRequest, *, local_only: bool
) -> OrderCancelRecord:
    state = CancelState.NOT_NEEDED if local_only else CancelState.PENDING
    return _record(
        {
            "order_id": request.order_id,
            "request_hash": request.request_hash,
            "client_order_id": request.client_order_id,
            "broker_order_id": request.broker_order_id,
            "adapter_identity_hash": request.adapter_identity_hash,
            "state": state,
            "sequence": 1,
            "send_attempts": 0,
            "latest_result_hash": None,
            "cancel_effective_at": None,
            "created_at": request.created_at,
            "updated_at": request.created_at,
        }
    )


def evolve_cancel_record(
    record: OrderCancelRecord,
    *,
    state: CancelState,
    at: datetime,
    send_attempts: int | None = None,
    result_hash: str | None = None,
    cancel_effective_at: datetime | None = None,
) -> OrderCancelRecord:
    return _record(
        {
            **record.model_dump(exclude={"record_hash"}),
            "state": state,
            "sequence": record.sequence + 1,
            "send_attempts": record.send_attempts
            if send_attempts is None
            else send_attempts,
            "latest_result_hash": result_hash,
            "cancel_effective_at": cancel_effective_at,
            "updated_at": at,
        }
    )


def create_cancel_event(
    *,
    request: BrokerCancelRequest,
    before: OrderCancelRecord | None,
    after: OrderCancelRecord,
    sequence: int,
    event_type: CancelEventType,
    at: datetime,
    reason_code: str,
    result_hash: str | None = None,
) -> OrderCancelEvent:
    return _finalize(
        OrderCancelEvent,
        {
            "cancel_record_id": after.cancel_record_id,
            "sequence": sequence,
            "event_type": event_type,
            "state_before": None if before is None else before.state,
            "state_after": after.state,
            "request_hash": request.request_hash,
            "result_or_report_hash": result_hash,
            "effective_at": at,
            "reason_code": reason_code,
            "record_after": after,
        },
        "cancel_event",
        EVENT_NS,
        id_field="cancel_event_id",
        hash_field="event_hash",
    )


def create_audit(
    *,
    request: BrokerCancelRequest,
    record: OrderCancelRecord,
    reason: str,
    result_hash: str | None = None,
    reconciliation_id: UUID | None = None,
    lifecycle_identity: str | None = None,
    race_fact_hash: str | None = None,
) -> OrderCancelAuditRecord:
    return _finalize(
        OrderCancelAuditRecord,
        {
            "order_id": request.order_id,
            "submission_record_id": request.submission_record_id,
            "cancel_record_id": record.cancel_record_id,
            "adapter_identity_hash": request.adapter_identity_hash,
            "reconciliation_record_id": reconciliation_id,
            "lifecycle_event_identity": lifecycle_identity,
            "cancel_effective_at": record.cancel_effective_at,
            "result_hash": result_hash,
            "state": record.state,
            "sequence": record.sequence,
            "race_fact_hash": race_fact_hash,
            "reason_code": reason,
        },
        "audit",
        AUDIT_NS,
    )


def reconcile_facts(
    *,
    request: BrokerCancelRequest,
    record: OrderCancelRecord,
    local_status: OrderStatus,
    local_filled: Decimal,
    report: BrokerOrderStatusReport,
    sequence: int,
) -> BrokerOrderReconciliationRecord:
    if report.state is BrokerOrderState.CANCELLED:
        if local_status is OrderStatus.CANCELLED:
            outcome, action = (
                ReconciliationOutcome.CONSISTENT,
                ReconciliationAction.NO_ACTION,
            )
        else:
            outcome, action = (
                ReconciliationOutcome.LOCAL_BEHIND_BROKER,
                ReconciliationAction.APPLY_CANCEL_TRANSITION,
            )
    elif report.state in {BrokerOrderState.FILLED, BrokerOrderState.PARTIALLY_FILLED}:
        expected_local = (
            OrderStatus.FILLED
            if report.state is BrokerOrderState.FILLED
            else OrderStatus.PARTIALLY_FILLED
        )
        if (
            local_status is expected_local
            and report.cumulative_filled_quantity == local_filled
        ):
            outcome, action = (
                ReconciliationOutcome.CONSISTENT,
                ReconciliationAction.NO_ACTION,
            )
        else:
            outcome, action = (
                ReconciliationOutcome.FILL_RECONCILIATION_REQUIRED,
                ReconciliationAction.FETCH_MISSING_FILLS,
            )
    elif report.state is BrokerOrderState.OPEN:
        if local_status is OrderStatus.CANCELLED:
            outcome, action = (
                ReconciliationOutcome.BROKER_BEHIND_LOCAL,
                ReconciliationAction.MANUAL_REVIEW_REQUIRED,
            )
        else:
            outcome, action = (
                ReconciliationOutcome.CANCEL_RECONCILIATION_REQUIRED,
                ReconciliationAction.RECONCILE_CANCEL,
            )
    elif report.state in {BrokerOrderState.NOT_FOUND, BrokerOrderState.UNKNOWN}:
        outcome, action = (
            ReconciliationOutcome.UNKNOWN,
            ReconciliationAction.BLOCK_ORDER_ACTIONS,
        )
    else:
        outcome, action = (
            ReconciliationOutcome.ORDER_STATE_DIVERGENCE,
            ReconciliationAction.MANUAL_REVIEW_REQUIRED,
        )
    return _finalize(
        BrokerOrderReconciliationRecord,
        {
            "order_id": request.order_id,
            "cancel_record_id": record.cancel_record_id,
            "sequence": sequence,
            "local_status": local_status,
            "local_filled_quantity": local_filled,
            "broker_state": report.state,
            "broker_filled_quantity": report.cumulative_filled_quantity,
            "client_order_id": cast(str, request.client_order_id),
            "broker_order_id": cast(str, request.broker_order_id),
            "outcome": outcome,
            "required_action": action,
            "cancel_effective_at": report.cancel_effective_at,
            "observed_at": report.observed_at,
            "status_report_hash": report.report_hash,
        },
        "reconciliation_record",
        RECON_NS,
        id_field="reconciliation_record_id",
        hash_field="record_hash",
    )


def validate_fill_cancel_boundary(
    *, cancel: OrderCancelRecord, fill_timestamp: datetime
) -> Literal["BEFORE_OR_AT_EFFECTIVE_BOUNDARY"]:
    if cancel.state is CancelState.AMBIGUOUS:
        raise CancelProcessingError(CancelErrorCode.CANCEL_EFFECTIVE_BOUNDARY_UNKNOWN)
    if cancel.cancel_effective_at is None:
        raise CancelProcessingError(CancelErrorCode.CANCEL_EFFECTIVE_BOUNDARY_UNKNOWN)
    if fill_timestamp > cancel.cancel_effective_at:
        raise CancelProcessingError(
            CancelErrorCode.POST_CANCEL_FILL_RECONCILIATION_REQUIRED
        )
    return "BEFORE_OR_AT_EFFECTIVE_BOUNDARY"


class ExecutionReconciliationIntegrityChecker:
    def validate(self, bundle: OrderCancelBundle) -> OrderCancelRecord:
        if not bundle.events:
            _bad_error(CancelErrorCode.CANCEL_STATE_DIVERGENCE)
        previous: OrderCancelRecord | None = None
        for sequence, event in enumerate(bundle.events, 1):
            if event.sequence != sequence or event.state_before != (
                None if previous is None else previous.state
            ):
                _bad_error(CancelErrorCode.CANCEL_STATE_DIVERGENCE)
            previous = event.record_after
        if previous != bundle.record:
            _bad_error(CancelErrorCode.CANCEL_STATE_DIVERGENCE)
        if bundle.reconciliations and tuple(
            x.sequence for x in bundle.reconciliations
        ) != tuple(range(1, len(bundle.reconciliations) + 1)):
            _bad_error(CancelErrorCode.BROKER_LOCAL_ORDER_DIVERGENCE)
        return bundle.record

    def validate_cross_layer(
        self,
        bundle: OrderCancelBundle,
        *,
        submission: OrderSubmissionBundle | None,
        local_status: OrderStatus,
        local_filled_quantity: Decimal,
        fills: tuple[FillProcessingResult, ...] = (),
    ) -> OrderCancelRecord:
        record = self.validate(bundle)
        if bundle.request.local_only:
            if submission is not None or record.state is not CancelState.NOT_NEEDED:
                _bad_error(CancelErrorCode.CANCEL_STATE_DIVERGENCE)
        else:
            broker_submission = submission
            if broker_submission is None or broker_submission.broker_link is None:
                _bad_error(CancelErrorCode.BROKER_LOCAL_ORDER_DIVERGENCE)
            assert broker_submission is not None
            assert broker_submission.broker_link is not None
            SubmissionIntegrityChecker().validate(broker_submission)
            if (
                broker_submission.record.submission_record_id
                != bundle.request.submission_record_id
                or broker_submission.record.client_order_id
                != bundle.request.client_order_id
                or broker_submission.broker_link.broker_order_id
                != bundle.request.broker_order_id
            ):
                _bad_error(CancelErrorCode.BROKER_LOCAL_ORDER_DIVERGENCE)
        total = sum((value.fill.fill_quantity for value in fills), Decimal("0"))
        if fills and total != local_filled_quantity:
            _bad_error(CancelErrorCode.MISSING_BROKER_FILL_FACTS)
        for value in fills:
            if (
                value.fill.order_id != bundle.request.order_id
                or value.trade.order_id != bundle.request.order_id
                or value.link.broker_order_id != bundle.request.broker_order_id
            ):
                _bad_error(CancelErrorCode.BROKER_LOCAL_ORDER_DIVERGENCE)
        if record.state in {CancelState.CANCELLED, CancelState.NOT_NEEDED}:
            if local_status is not OrderStatus.CANCELLED:
                _bad_error(CancelErrorCode.CANCEL_STATE_DIVERGENCE)
        elif local_status is OrderStatus.CANCELLED:
            _bad_error(CancelErrorCode.CANCEL_STATE_DIVERGENCE)
        return record


def _record(values: dict[str, object]) -> OrderCancelRecord:
    request_hash = cast(str, values["request_hash"])
    identity = cast(
        UUID, values.get("cancel_record_id", uuid5(RECORD_NS, request_hash))
    )
    data: dict[str, Any] = {
        **values,
        "cancel_record_id": identity,
        "record_hash": "0" * 64,
    }
    provisional = OrderCancelRecord.model_construct(**data)
    digest = portfolio_semantic_hash(
        provisional.model_dump(mode="json", exclude={"record_hash"})
    )
    return OrderCancelRecord.model_validate(
        {**values, "cancel_record_id": identity, "record_hash": digest}
    )


def _finalize(
    model: type[_H],
    values: dict[str, object],
    prefix: str,
    ns: UUID,
    *,
    id_field: str | None = None,
    hash_field: str | None = None,
) -> _H:
    ident = id_field or f"{prefix}_id"
    digest = hash_field or f"{prefix}_hash"
    data: dict[str, Any] = {**values, ident: UUID(int=0), digest: "0" * 64}
    provisional = model.model_construct(**data)
    value_hash = portfolio_semantic_hash(
        cast(DomainModel, provisional).model_dump(mode="json", exclude={ident, digest})
    )
    return model.model_validate(
        {**values, ident: uuid5(ns, value_hash), digest: value_hash}
    )


def _validate(
    value: DomainModel,
    prefix: str,
    ns: UUID,
    *,
    id_field: str | None = None,
    hash_field: str | None = None,
) -> None:
    ident = id_field or f"{prefix}_id"
    digest = hash_field or f"{prefix}_hash"
    value_hash = portfolio_semantic_hash(
        value.model_dump(mode="json", exclude={ident, digest})
    )
    if getattr(value, digest) != value_hash or getattr(value, ident) != uuid5(
        ns, value_hash
    ):
        _bad(f"{prefix} identity differs")


def _bad(message: str) -> None:
    raise ValueError(message)


def _bad_error(code: CancelErrorCode) -> None:
    raise CancelProcessingError(code)
