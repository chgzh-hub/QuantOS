"""Broker-neutral, SIMULATION-only submission domain contracts."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal, Protocol, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.enums import OrderStatus, OrderType, Side
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import SemanticVersion, Sha256Hex
from quantos.core.types import NonEmptyStr, PositiveDecimal, UtcDateTime
from quantos.execution.order_lifecycle import OrderLifecycleBundle, order_semantic_hash
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.execution_handoff import ExecutionEnvironment

ADAPTER_NAMESPACE = UUID("0ddb7ac4-aa2a-5909-8e25-871655ae178f")
POLICY_NAMESPACE = UUID("a38f1016-8ba8-5383-bf1b-35912d3db942")
REQUEST_NAMESPACE = UUID("5d93b78b-bb61-5eaa-bceb-d9b21ecce190")
RESULT_NAMESPACE = UUID("a85b1bf0-2362-59dc-a067-ee919a494bc6")
RECORD_NAMESPACE = UUID("a5d77c92-8542-5f5a-bf3a-2e10980f750b")
EVENT_NAMESPACE = UUID("77cb834e-1a65-5463-85da-3c1333fcb0c8")
LINK_NAMESPACE = UUID("3f5ac26c-0df3-5488-8e1f-ac217dc9fc85")
AUDIT_NAMESPACE = UUID("dc145bac-8dbb-5320-9274-763535f1d132")
LOOKUP_NAMESPACE = UUID("8b72a2d0-39a8-52d4-9d8f-260b0301714b")

_Hashed = TypeVar("_Hashed", bound=DomainModel)


class SubmissionState(StrEnum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    REJECTED = "rejected"
    AMBIGUOUS = "ambiguous"
    FAILED_BEFORE_SEND = "failed_before_send"


class SubmissionEventType(StrEnum):
    INTENT_PERSISTED = "intent_persisted"
    SEND_STARTED = "send_started"
    SEND_ACCEPTED = "send_accepted"
    SEND_REJECTED = "send_rejected"
    SEND_FAILED_BEFORE_SEND = "send_failed_before_send"
    SEND_AMBIGUOUS = "send_ambiguous"
    SAFE_RETRY_PREPARED = "safe_retry_prepared"
    RECONCILIATION_ACCEPTED = "reconciliation_accepted"
    RECONCILIATION_REJECTED = "reconciliation_rejected"
    RECONCILIATION_STRONG_NOT_FOUND = "reconciliation_strong_not_found"
    RECONCILIATION_UNRESOLVED = "reconciliation_unresolved"


class BrokerSubmissionStatus(StrEnum):
    SUBMITTED = "submitted"
    REJECTED = "rejected"


class BrokerLookupStatus(StrEnum):
    FOUND_ACCEPTED = "found_accepted"
    FOUND_REJECTED = "found_rejected"
    NOT_FOUND = "not_found"
    UNKNOWN = "unknown"


class BrokerSubmissionErrorCode(StrEnum):
    BROKER_ADAPTER_NOT_ENABLED = "BROKER_ADAPTER_NOT_ENABLED"
    BROKER_SUBMISSION_REJECTED = "BROKER_SUBMISSION_REJECTED"
    BROKER_SUBMISSION_FAILED_BEFORE_SEND = "BROKER_SUBMISSION_FAILED_BEFORE_SEND"
    BROKER_SUBMISSION_AMBIGUOUS = "BROKER_SUBMISSION_AMBIGUOUS"
    BROKER_ACK_LOST = "BROKER_ACK_LOST"
    CLIENT_ORDER_ID_CONFLICT = "CLIENT_ORDER_ID_CONFLICT"
    SUBMISSION_ALREADY_CONFIRMED = "SUBMISSION_ALREADY_CONFIRMED"
    SUBMISSION_RECONCILIATION_REQUIRED = "SUBMISSION_RECONCILIATION_REQUIRED"
    SUBMISSION_STATE_DIVERGENCE = "SUBMISSION_STATE_DIVERGENCE"
    BROKER_ORDER_LINK_CONFLICT = "BROKER_ORDER_LINK_CONFLICT"
    SUBMISSION_POLICY_MISMATCH = "SUBMISSION_POLICY_MISMATCH"
    ADAPTER_AUTHORITY_MISMATCH = "ADAPTER_AUTHORITY_MISMATCH"


class BrokerSubmissionError(RuntimeError):
    def __init__(self, code: BrokerSubmissionErrorCode) -> None:
        self.code = code
        super().__init__(code.value)


class BrokerAdapterCallError(BrokerSubmissionError):
    def __init__(self, code: BrokerSubmissionErrorCode, *, sent: bool) -> None:
        self.sent = sent
        super().__init__(code)


class BrokerAdapterIdentity(DomainModel):
    identity_id: UUID
    adapter_id: NonEmptyStr
    version: SemanticVersion
    environment: Literal[ExecutionEnvironment.SIMULATION]
    authority: Literal[
        "DETERMINISTIC_FAKE_BROKER_ONLY",
        "DETERMINISTIC_PAPER_BROKER_ENGINEERING_ONLY",
    ]
    identity_hash: Sha256Hex

    @classmethod
    def create_fake(cls, *, adapter_id: str, version: str) -> BrokerAdapterIdentity:
        return cls._create(
            adapter_id=adapter_id,
            version=version,
            authority="DETERMINISTIC_FAKE_BROKER_ONLY",
        )

    @classmethod
    def create_paper(cls, *, adapter_id: str, version: str) -> BrokerAdapterIdentity:
        return cls._create(
            adapter_id=adapter_id,
            version=version,
            authority="DETERMINISTIC_PAPER_BROKER_ENGINEERING_ONLY",
        )

    @classmethod
    def _create(
        cls,
        *,
        adapter_id: str,
        version: str,
        authority: Literal[
            "DETERMINISTIC_FAKE_BROKER_ONLY",
            "DETERMINISTIC_PAPER_BROKER_ENGINEERING_ONLY",
        ],
    ) -> BrokerAdapterIdentity:
        return _finalize(
            cls,
            {
                "adapter_id": adapter_id,
                "version": version,
                "environment": ExecutionEnvironment.SIMULATION,
                "authority": authority,
            },
            "identity",
            ADAPTER_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        _validate(self, "identity", ADAPTER_NAMESPACE)
        return self


class BrokerSubmissionPolicy(DomainModel):
    policy_id: UUID
    version: SemanticVersion
    environment: Literal[ExecutionEnvironment.SIMULATION]
    max_direct_send_attempts: Literal[1]
    ambiguity_behavior: Literal["BLOCK_AND_RECONCILE"]
    strong_not_found_retry_behavior: Literal["ALLOW_EXPLICIT_SAFE_RETRY"]
    reconciliation_requirement: Literal["CLIENT_ORDER_ID_LOOKUP_REQUIRED"]
    authority: Literal["SYNTHETIC_TEST_ONLY"]
    created_at: UtcDateTime
    policy_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls, *, version: str, created_at: datetime
    ) -> BrokerSubmissionPolicy:
        return _finalize(
            cls,
            {
                "version": version,
                "environment": ExecutionEnvironment.SIMULATION,
                "max_direct_send_attempts": 1,
                "ambiguity_behavior": "BLOCK_AND_RECONCILE",
                "strong_not_found_retry_behavior": "ALLOW_EXPLICIT_SAFE_RETRY",
                "reconciliation_requirement": "CLIENT_ORDER_ID_LOOKUP_REQUIRED",
                "authority": "SYNTHETIC_TEST_ONLY",
                "created_at": created_at,
            },
            "policy",
            POLICY_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        _validate(self, "policy", POLICY_NAMESPACE)
        return self


class BrokerSubmissionRequest(DomainModel):
    submission_request_id: UUID
    order_id: UUID
    execution_attempt_id: UUID
    execution_request_id: UUID
    authorization_id: UUID
    client_order_id: NonEmptyStr
    symbol: NonEmptyStr
    side: Side
    order_type: OrderType
    quantity: PositiveDecimal
    limit_price: PositiveDecimal | None
    environment: Literal[ExecutionEnvironment.SIMULATION]
    adapter_identity_hash: Sha256Hex
    submission_policy_hash: Sha256Hex
    order_hash: Sha256Hex
    created_at: UtcDateTime
    request_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        order: OrderLifecycleBundle,
        adapter: BrokerAdapterIdentity,
        policy: BrokerSubmissionPolicy,
        created_at: datetime,
    ) -> BrokerSubmissionRequest:
        current = order.current_order
        if current.status is not OrderStatus.CREATED:
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.SUBMISSION_ALREADY_CONFIRMED
            )
        if (
            adapter.environment is not ExecutionEnvironment.SIMULATION
            or policy.environment is not ExecutionEnvironment.SIMULATION
        ):
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.ADAPTER_AUTHORITY_MISMATCH
            )
        material = portfolio_semantic_hash(
            {
                "order_id": str(current.order_id),
                "execution_attempt_id": str(order.link.execution_attempt_id),
                "execution_request_id": str(order.link.execution_request_id),
                "order_hash": order_semantic_hash(current),
            }
        )
        return _finalize(
            cls,
            {
                "order_id": current.order_id,
                "execution_attempt_id": order.link.execution_attempt_id,
                "execution_request_id": order.link.execution_request_id,
                "authorization_id": order.link.authorization_id,
                "client_order_id": f"qos-{material[:32]}",
                "symbol": current.symbol,
                "side": current.side,
                "order_type": current.order_type,
                "quantity": current.quantity,
                "limit_price": current.limit_price,
                "environment": ExecutionEnvironment.SIMULATION,
                "adapter_identity_hash": adapter.identity_hash,
                "submission_policy_hash": policy.policy_hash,
                "order_hash": order_semantic_hash(current),
                "created_at": created_at,
            },
            "submission_request",
            REQUEST_NAMESPACE,
            id_field="submission_request_id",
            hash_field="request_hash",
        )

    @model_validator(mode="after")
    def validate_request(self) -> Self:
        if (self.order_type is OrderType.LIMIT) != (self.limit_price is not None):
            raise ValueError("submission limit-price semantics differ")
        _validate(
            self,
            "submission_request",
            REQUEST_NAMESPACE,
            id_field="submission_request_id",
            hash_field="request_hash",
        )
        return self


class BrokerSubmissionResult(DomainModel):
    result_id: UUID
    submission_request_id: UUID
    request_hash: Sha256Hex
    client_order_id: NonEmptyStr
    status: BrokerSubmissionStatus
    broker_order_id: NonEmptyStr | None
    accepted_at: UtcDateTime | None
    reason_code: NonEmptyStr
    retriable: bool
    ambiguity: Literal[False]
    adapter_identity_hash: Sha256Hex
    response_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        request: BrokerSubmissionRequest,
        status: BrokerSubmissionStatus,
        broker_order_id: str | None,
        accepted_at: datetime | None,
        reason_code: str,
        adapter_identity_hash: str,
    ) -> BrokerSubmissionResult:
        if status is BrokerSubmissionStatus.SUBMITTED and (
            broker_order_id is None or accepted_at is None
        ):
            raise ValueError("submitted result requires broker identity and timestamp")
        if status is BrokerSubmissionStatus.REJECTED and (
            broker_order_id is not None or accepted_at is not None
        ):
            raise ValueError("rejected result cannot claim broker acceptance")
        return _finalize(
            cls,
            {
                "submission_request_id": request.submission_request_id,
                "request_hash": request.request_hash,
                "client_order_id": request.client_order_id,
                "status": status,
                "broker_order_id": broker_order_id,
                "accepted_at": accepted_at,
                "reason_code": reason_code,
                "retriable": False,
                "ambiguity": False,
                "adapter_identity_hash": adapter_identity_hash,
            },
            "result",
            RESULT_NAMESPACE,
            id_field="result_id",
            hash_field="response_hash",
        )

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        _validate(
            self,
            "result",
            RESULT_NAMESPACE,
            id_field="result_id",
            hash_field="response_hash",
        )
        return self


class BrokerStatusLookup(DomainModel):
    lookup_id: UUID
    client_order_id: NonEmptyStr
    status: BrokerLookupStatus
    broker_order_id: NonEmptyStr | None
    strong_not_found: bool
    reason_code: NonEmptyStr
    observed_at: UtcDateTime
    adapter_identity_hash: Sha256Hex
    lookup_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        client_order_id: str,
        status: BrokerLookupStatus,
        broker_order_id: str | None,
        strong_not_found: bool,
        reason_code: str,
        observed_at: datetime,
        adapter_identity_hash: str,
    ) -> BrokerStatusLookup:
        if (status is BrokerLookupStatus.FOUND_ACCEPTED) != (
            broker_order_id is not None
        ):
            raise ValueError("lookup broker identity semantics differ")
        if strong_not_found != (status is BrokerLookupStatus.NOT_FOUND):
            raise ValueError("strong-not-found semantics differ")
        return _finalize(
            cls,
            {
                "client_order_id": client_order_id,
                "status": status,
                "broker_order_id": broker_order_id,
                "strong_not_found": strong_not_found,
                "reason_code": reason_code,
                "observed_at": observed_at,
                "adapter_identity_hash": adapter_identity_hash,
            },
            "lookup",
            LOOKUP_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_lookup(self) -> Self:
        _validate(self, "lookup", LOOKUP_NAMESPACE)
        return self


class OrderSubmissionRecord(DomainModel):
    submission_record_id: UUID
    order_id: UUID
    client_order_id: NonEmptyStr
    request_hash: Sha256Hex
    adapter_identity_hash: Sha256Hex
    submission_policy_hash: Sha256Hex
    state: SubmissionState
    broker_order_id: NonEmptyStr | None
    send_attempts: int
    latest_result_hash: Sha256Hex | None
    created_at: UtcDateTime
    updated_at: UtcDateTime
    record_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_record(self) -> Self:
        if self.send_attempts not in {0, 1}:
            raise ValueError("direct send attempts exceed policy")
        if (self.state is SubmissionState.SUBMITTED) != (
            self.broker_order_id is not None
        ):
            raise ValueError("submission broker identity differs")
        value_hash = portfolio_semantic_hash(
            self.model_dump(mode="json", exclude={"record_hash"})
        )
        stable_id = uuid5(RECORD_NAMESPACE, self.request_hash)
        if self.record_hash != value_hash or self.submission_record_id != stable_id:
            raise ValueError("submission record identity differs")
        return self


class BrokerOrderLink(DomainModel):
    link_id: UUID
    order_id: UUID
    client_order_id: NonEmptyStr
    broker_adapter_id: NonEmptyStr
    broker_order_id: NonEmptyStr
    submission_record_id: UUID
    link_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_link(self) -> Self:
        _validate(self, "link", LINK_NAMESPACE)
        return self


class BrokerSubmissionAuditRecord(DomainModel):
    audit_id: UUID
    order_id: UUID
    execution_attempt_id: UUID
    execution_request_id: UUID
    authorization_id: UUID
    client_order_id: NonEmptyStr
    adapter_identity_hash: Sha256Hex
    request_hash: Sha256Hex
    result_or_lookup_hash: Sha256Hex | None
    lifecycle_event_identity: NonEmptyStr | None
    state: SubmissionState
    reason_code: NonEmptyStr
    audit_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_audit(self) -> Self:
        _validate(self, "audit", AUDIT_NAMESPACE)
        return self


class OrderSubmissionEvent(DomainModel):
    event_id: UUID
    submission_record_id: UUID
    sequence: int
    event_type: SubmissionEventType
    state_before: SubmissionState | None
    state_after: SubmissionState
    request_hash: Sha256Hex
    result_or_lookup_hash: Sha256Hex | None
    effective_at: UtcDateTime
    reason_code: NonEmptyStr
    audit: BrokerSubmissionAuditRecord
    record_after: OrderSubmissionRecord
    event_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_event(self) -> Self:
        if (
            self.sequence <= 0
            or self.audit.state is not self.state_after
            or self.record_after.state is not self.state_after
            or self.record_after.submission_record_id != self.submission_record_id
        ):
            raise ValueError("submission event sequence/audit differs")
        _validate(self, "event", EVENT_NAMESPACE)
        return self


class OrderSubmissionBundle(DomainModel):
    request: BrokerSubmissionRequest
    record: OrderSubmissionRecord
    events: tuple[OrderSubmissionEvent, ...]
    broker_link: BrokerOrderLink | None


class BrokerAdapter(Protocol):
    @property
    def identity(self) -> BrokerAdapterIdentity: ...

    async def submit_order(
        self, request: BrokerSubmissionRequest
    ) -> BrokerSubmissionResult: ...

    async def get_order_status(self, client_order_id: str) -> BrokerStatusLookup: ...

    async def cancel_order(self, client_order_id: str) -> None: ...


def create_submission_record(
    request: BrokerSubmissionRequest,
) -> OrderSubmissionRecord:
    return _record(
        {
            "order_id": request.order_id,
            "client_order_id": request.client_order_id,
            "request_hash": request.request_hash,
            "adapter_identity_hash": request.adapter_identity_hash,
            "submission_policy_hash": request.submission_policy_hash,
            "state": SubmissionState.PENDING,
            "broker_order_id": None,
            "send_attempts": 0,
            "latest_result_hash": None,
            "created_at": request.created_at,
            "updated_at": request.created_at,
        },
    )


def evolve_submission_record(
    record: OrderSubmissionRecord,
    *,
    state: SubmissionState,
    effective_at: datetime,
    send_attempts: int | None = None,
    broker_order_id: str | None = None,
    latest_result_hash: str | None = None,
) -> OrderSubmissionRecord:
    return _record(
        {
            **record.model_dump(exclude={"record_hash"}),
            "state": state,
            "send_attempts": record.send_attempts
            if send_attempts is None
            else send_attempts,
            "broker_order_id": broker_order_id,
            "latest_result_hash": latest_result_hash,
            "updated_at": effective_at,
        },
    )


def create_submission_event(
    *,
    request: BrokerSubmissionRequest,
    before: OrderSubmissionRecord | None,
    after: OrderSubmissionRecord,
    sequence: int,
    event_type: SubmissionEventType,
    effective_at: datetime,
    reason_code: str,
    result_or_lookup_hash: str | None = None,
    lifecycle_event_identity: str | None = None,
) -> OrderSubmissionEvent:
    """Create an immutable event carrying the replayable record snapshot."""
    audit = _finalize(
        BrokerSubmissionAuditRecord,
        {
            "order_id": request.order_id,
            "execution_attempt_id": request.execution_attempt_id,
            "execution_request_id": request.execution_request_id,
            "authorization_id": request.authorization_id,
            "client_order_id": request.client_order_id,
            "adapter_identity_hash": request.adapter_identity_hash,
            "request_hash": request.request_hash,
            "result_or_lookup_hash": result_or_lookup_hash,
            "lifecycle_event_identity": lifecycle_event_identity,
            "state": after.state,
            "reason_code": reason_code,
        },
        "audit",
        AUDIT_NAMESPACE,
    )
    return _finalize(
        OrderSubmissionEvent,
        {
            "submission_record_id": after.submission_record_id,
            "sequence": sequence,
            "event_type": event_type,
            "state_before": None if before is None else before.state,
            "state_after": after.state,
            "request_hash": request.request_hash,
            "result_or_lookup_hash": result_or_lookup_hash,
            "effective_at": effective_at,
            "reason_code": reason_code,
            "audit": audit,
            "record_after": after,
        },
        "event",
        EVENT_NAMESPACE,
    )


class SubmissionIntegrityChecker:
    """Replay append-only local events; never replays broker side effects."""

    def validate(self, bundle: OrderSubmissionBundle) -> OrderSubmissionRecord:
        if (
            not bundle.events
            or bundle.events[0].event_type is not SubmissionEventType.INTENT_PERSISTED
        ):
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.SUBMISSION_STATE_DIVERGENCE
            )
        previous: OrderSubmissionRecord | None = None
        for expected, event in enumerate(bundle.events, start=1):
            if (
                event.sequence != expected
                or event.request_hash != bundle.request.request_hash
                or event.state_before != (None if previous is None else previous.state)
                or event.record_after.request_hash != bundle.request.request_hash
            ):
                raise BrokerSubmissionError(
                    BrokerSubmissionErrorCode.SUBMISSION_STATE_DIVERGENCE
                )
            previous = event.record_after
        if previous != bundle.record:
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.SUBMISSION_STATE_DIVERGENCE
            )
        if (bundle.broker_link is None) != (
            bundle.record.state is not SubmissionState.SUBMITTED
        ):
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.BROKER_ORDER_LINK_CONFLICT
            )
        if bundle.broker_link is not None and (
            bundle.broker_link.order_id != bundle.record.order_id
            or bundle.broker_link.client_order_id != bundle.record.client_order_id
            or bundle.broker_link.broker_order_id != bundle.record.broker_order_id
        ):
            raise BrokerSubmissionError(
                BrokerSubmissionErrorCode.BROKER_ORDER_LINK_CONFLICT
            )
        return bundle.record


def create_broker_order_link(
    *,
    record: OrderSubmissionRecord,
    adapter: BrokerAdapterIdentity,
) -> BrokerOrderLink:
    if record.state is not SubmissionState.SUBMITTED or record.broker_order_id is None:
        raise ValueError("broker link requires confirmed submission")
    return _finalize(
        BrokerOrderLink,
        {
            "order_id": record.order_id,
            "client_order_id": record.client_order_id,
            "broker_adapter_id": adapter.adapter_id,
            "broker_order_id": record.broker_order_id,
            "submission_record_id": record.submission_record_id,
        },
        "link",
        LINK_NAMESPACE,
    )


def submission_semantic_hash(value: DomainModel) -> str:
    return portfolio_semantic_hash(value.model_dump(mode="json"))


def _record(values: dict[str, object]) -> OrderSubmissionRecord:
    request_hash = cast(str, values["request_hash"])
    identity = cast(
        UUID,
        values.get("submission_record_id", uuid5(RECORD_NAMESPACE, request_hash)),
    )
    provisional_values: dict[str, Any] = {
        **values,
        "submission_record_id": identity,
        "record_hash": "0" * 64,
    }
    provisional = OrderSubmissionRecord.model_construct(**provisional_values)
    value_hash = portfolio_semantic_hash(
        provisional.model_dump(mode="json", exclude={"record_hash"})
    )
    return OrderSubmissionRecord.model_validate(
        {**values, "submission_record_id": identity, "record_hash": value_hash}
    )


def _finalize(
    model: type[_Hashed],
    values: dict[str, object],
    prefix: str,
    namespace: UUID,
    *,
    id_field: str | None = None,
    hash_field: str | None = None,
) -> _Hashed:
    identity = id_field or f"{prefix}_id"
    digest = hash_field or f"{prefix}_hash"
    provisional_values: dict[str, Any] = {
        **values,
        identity: UUID(int=0),
        digest: "0" * 64,
    }
    provisional = model.model_construct(**provisional_values)
    value_hash = portfolio_semantic_hash(
        cast(DomainModel, provisional).model_dump(
            mode="json", exclude={identity, digest}
        )
    )
    return model.model_validate(
        {**values, identity: uuid5(namespace, value_hash), digest: value_hash}
    )


def _validate(
    value: DomainModel,
    prefix: str,
    namespace: UUID,
    *,
    id_field: str | None = None,
    hash_field: str | None = None,
) -> None:
    identity = id_field or f"{prefix}_id"
    digest = hash_field or f"{prefix}_hash"
    value_hash = portfolio_semantic_hash(
        value.model_dump(mode="json", exclude={identity, digest})
    )
    if getattr(value, digest) != value_hash or getattr(value, identity) != uuid5(
        namespace, value_hash
    ):
        raise ValueError(f"{prefix} identity differs")
