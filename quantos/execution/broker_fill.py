"""Broker-neutral fill identity, Trade mapping, and processing contracts."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.enums import Side
from quantos.core.models import Order, Trade
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import SemanticVersion, Sha256Hex
from quantos.core.types import (
    NonEmptyStr,
    NonNegativeDecimal,
    PositiveDecimal,
    UtcDateTime,
)
from quantos.execution.broker_submission import (
    BrokerAdapterIdentity,
    OrderSubmissionBundle,
)
from quantos.portfolio.accounting_models import (
    PortfolioTradeApplication,
    trade_semantic_hash,
)
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.execution_handoff import ExecutionEnvironment

IDENTITY_POLICY_NAMESPACE = UUID("4be9e57c-f22d-58cf-9235-e2a1438f3cc7")
FILL_POLICY_NAMESPACE = UUID("a6615c4f-d4ca-56d4-9a31-b06633c26506")
FILL_NAMESPACE = UUID("9c55e326-855a-5a3e-8ae4-c16f805f7ef8")
TRADE_NAMESPACE = UUID("2ded236d-1af3-5d77-a528-dced676e003c")
LINK_NAMESPACE = UUID("218fa411-87d7-5b52-8f64-06758abfd9dd")
RECORD_NAMESPACE = UUID("4a8d69fd-bd63-5eab-a8dc-0233b743f77c")
AUDIT_NAMESPACE = UUID("86fcbf05-594b-5e55-9850-e901c3560056")
_H = TypeVar("_H", bound=DomainModel)


class FillProcessingState(StrEnum):
    RECEIVED = "received"
    VALIDATED = "validated"
    APPLIED = "applied"
    DUPLICATE = "duplicate"
    BLOCKED = "blocked"
    RECONCILIATION_REQUIRED = "reconciliation_required"
    FAILED = "failed"


class FillErrorCode(StrEnum):
    FILL_IDENTITY_INSUFFICIENT = "FILL_IDENTITY_INSUFFICIENT"
    FILL_IDENTITY_CONFLICT = "FILL_IDENTITY_CONFLICT"
    FILL_ORDER_MISMATCH = "FILL_ORDER_MISMATCH"
    FILL_SIDE_MISMATCH = "FILL_SIDE_MISMATCH"
    FILL_SYMBOL_MISMATCH = "FILL_SYMBOL_MISMATCH"
    FILL_QUANTITY_INVALID = "FILL_QUANTITY_INVALID"
    FILL_PRICE_INVALID = "FILL_PRICE_INVALID"
    FILL_COMMISSION_INVALID = "FILL_COMMISSION_INVALID"
    FILL_AFTER_TERMINAL_ORDER = "FILL_AFTER_TERMINAL_ORDER"
    FILL_ORDERING_AMBIGUOUS = "FILL_ORDERING_AMBIGUOUS"
    FILL_RESEQUENCING_REQUIRED = "FILL_RESEQUENCING_REQUIRED"
    FILL_ALREADY_APPLIED = "FILL_ALREADY_APPLIED"
    TRADE_CREATION_CONFLICT = "TRADE_CREATION_CONFLICT"
    PORTFOLIO_ACCOUNTING_AUTHORITY_MISMATCH = "PORTFOLIO_ACCOUNTING_AUTHORITY_MISMATCH"
    ORDER_FILL_REPLAY_DIVERGENCE = "ORDER_FILL_REPLAY_DIVERGENCE"
    TRADE_FILL_LINK_DIVERGENCE = "TRADE_FILL_LINK_DIVERGENCE"
    PORTFOLIO_ACCOUNTING_REPLAY_DIVERGENCE = "PORTFOLIO_ACCOUNTING_REPLAY_DIVERGENCE"
    FILL_PROCESSING_FAILED = "FILL_PROCESSING_FAILED"
    CANCEL_FILL_RACE_POLICY_UNRESOLVED = "CANCEL_FILL_RACE_POLICY_UNRESOLVED"
    ADAPTER_AUTHORITY_MISMATCH = "ADAPTER_AUTHORITY_MISMATCH"


class FillProcessingError(RuntimeError):
    def __init__(self, code: FillErrorCode) -> None:
        self.code = code
        super().__init__(code.value)


class FillIdentityPolicy(DomainModel):
    identity_policy_id: UUID
    version: SemanticVersion
    preferred_identity: Literal["ADAPTER_BROKER_ORDER_ID_BROKER_FILL_ID"]
    fallback_authority: Literal["NONE_FAIL_CLOSED"]
    ambiguity_handling: Literal["RECONCILIATION_REQUIRED"]
    conflict_behavior: Literal["FAIL_CLOSED"]
    identity_policy_hash: Sha256Hex

    @classmethod
    def create_testing(cls, *, version: str) -> FillIdentityPolicy:
        return _finalize(
            cls,
            {
                "version": version,
                "preferred_identity": "ADAPTER_BROKER_ORDER_ID_BROKER_FILL_ID",
                "fallback_authority": "NONE_FAIL_CLOSED",
                "ambiguity_handling": "RECONCILIATION_REQUIRED",
                "conflict_behavior": "FAIL_CLOSED",
            },
            "identity_policy",
            IDENTITY_POLICY_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        _validate(self, "identity_policy", IDENTITY_POLICY_NAMESPACE)
        return self


class BrokerFillPolicy(DomainModel):
    fill_policy_id: UUID
    version: SemanticVersion
    environment: Literal[ExecutionEnvironment.SIMULATION]
    adapter_identity_hash: Sha256Hex
    fill_identity_policy_hash: Sha256Hex
    ordering_policy: Literal["BROKER_SEQUENCE_ELSE_MONOTONIC_FILL_TIMESTAMP"]
    commission_handling: Literal["REQUIRED_EXPLICIT_NONNEGATIVE"]
    late_fill_behavior: Literal["RESEQUENCING_REQUIRED"]
    terminal_order_behavior: Literal["FAIL_CLOSED_CANCEL_RACE_UNRESOLVED"]
    authority: Literal[
        "TESTING_FAKE_BROKER_ONLY",
        "PAPER_BROKER_ENGINEERING_SIMULATION_ONLY",
    ]
    created_at: UtcDateTime
    fill_policy_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls,
        *,
        version: str,
        adapter: BrokerAdapterIdentity,
        identity_policy: FillIdentityPolicy,
        created_at: datetime,
    ) -> BrokerFillPolicy:
        return _finalize(
            cls,
            {
                "version": version,
                "environment": ExecutionEnvironment.SIMULATION,
                "adapter_identity_hash": adapter.identity_hash,
                "fill_identity_policy_hash": identity_policy.identity_policy_hash,
                "ordering_policy": "BROKER_SEQUENCE_ELSE_MONOTONIC_FILL_TIMESTAMP",
                "commission_handling": "REQUIRED_EXPLICIT_NONNEGATIVE",
                "late_fill_behavior": "RESEQUENCING_REQUIRED",
                "terminal_order_behavior": "FAIL_CLOSED_CANCEL_RACE_UNRESOLVED",
                "authority": (
                    "TESTING_FAKE_BROKER_ONLY"
                    if adapter.authority == "DETERMINISTIC_FAKE_BROKER_ONLY"
                    else "PAPER_BROKER_ENGINEERING_SIMULATION_ONLY"
                ),
                "created_at": created_at,
            },
            "fill_policy",
            FILL_POLICY_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        _validate(self, "fill_policy", FILL_POLICY_NAMESPACE)
        return self


class BrokerFillEvent(DomainModel):
    fill_event_id: UUID
    fill_identity_hash: Sha256Hex
    adapter_id: NonEmptyStr
    adapter_version: SemanticVersion
    adapter_identity_hash: Sha256Hex
    client_order_id: NonEmptyStr
    broker_order_id: NonEmptyStr
    broker_fill_id: NonEmptyStr
    order_id: UUID
    symbol: NonEmptyStr
    side: Side
    fill_quantity: PositiveDecimal
    fill_price: PositiveDecimal
    commission: NonNegativeDecimal
    fill_timestamp: UtcDateTime
    received_at: UtcDateTime
    broker_sequence: int | None
    event_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        adapter: BrokerAdapterIdentity,
        client_order_id: str,
        broker_order_id: str,
        broker_fill_id: str | None,
        order_id: UUID,
        symbol: str,
        side: Side,
        fill_quantity: Decimal,
        fill_price: Decimal,
        commission: Decimal,
        fill_timestamp: datetime,
        received_at: datetime,
        broker_sequence: int | None = None,
    ) -> BrokerFillEvent:
        if not broker_fill_id or not broker_fill_id.strip():
            raise FillProcessingError(FillErrorCode.FILL_IDENTITY_INSUFFICIENT)
        identity_hash = portfolio_semantic_hash(
            {
                "adapter_identity_hash": adapter.identity_hash,
                "broker_order_id": broker_order_id,
                "broker_fill_id": broker_fill_id.strip(),
            }
        )
        return _fill_finalize(
            {
                "fill_identity_hash": identity_hash,
                "adapter_id": adapter.adapter_id,
                "adapter_version": adapter.version,
                "adapter_identity_hash": adapter.identity_hash,
                "client_order_id": client_order_id,
                "broker_order_id": broker_order_id,
                "broker_fill_id": broker_fill_id.strip(),
                "order_id": order_id,
                "symbol": symbol,
                "side": side,
                "fill_quantity": fill_quantity,
                "fill_price": fill_price,
                "commission": commission,
                "fill_timestamp": fill_timestamp,
                "received_at": received_at,
                "broker_sequence": broker_sequence,
            }
        )

    @model_validator(mode="after")
    def validate_event(self) -> Self:
        if self.broker_sequence is not None and self.broker_sequence <= 0:
            raise ValueError("broker sequence must be positive")
        expected_identity = portfolio_semantic_hash(
            {
                "adapter_identity_hash": self.adapter_identity_hash,
                "broker_order_id": self.broker_order_id,
                "broker_fill_id": self.broker_fill_id,
            }
        )
        if self.fill_identity_hash != expected_identity or self.fill_event_id != uuid5(
            FILL_NAMESPACE, self.fill_identity_hash
        ):
            raise ValueError("fill identity differs")
        expected = portfolio_semantic_hash(
            self.model_dump(mode="json", exclude={"event_hash"})
        )
        if self.event_hash != expected:
            raise ValueError("fill event hash differs")
        return self


class TradeExecutionLink(DomainModel):
    link_id: UUID
    trade_id: UUID
    fill_event_id: UUID
    fill_identity_hash: Sha256Hex
    broker_fill_id: NonEmptyStr
    broker_order_id: NonEmptyStr
    client_order_id: NonEmptyStr
    order_id: UUID
    execution_attempt_id: UUID
    execution_request_id: UUID
    authorization_id: UUID
    link_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        _validate(self, "link", LINK_NAMESPACE)
        return self


class FillProcessingRecord(DomainModel):
    processing_record_id: UUID
    fill_event_id: UUID
    fill_identity_hash: Sha256Hex
    trade_id: UUID
    state: FillProcessingState
    lifecycle_event_identity: NonEmptyStr
    accounting_transition_id: UUID
    accounting_transition_hash: Sha256Hex
    result_hash: Sha256Hex
    created_at: UtcDateTime
    updated_at: UtcDateTime
    record_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        _validate(
            self,
            "processing_record",
            RECORD_NAMESPACE,
            id_field="processing_record_id",
            hash_field="record_hash",
        )
        return self


class FillExecutionAuditRecord(DomainModel):
    audit_id: UUID
    fill_identity_hash: Sha256Hex
    adapter_identity_hash: Sha256Hex
    order_id: UUID
    submission_record_id: UUID
    trade_id: UUID
    lifecycle_event_identity: NonEmptyStr
    accounting_transition_id: UUID
    processing_result_hash: Sha256Hex
    result: Literal["APPLIED"]
    audit_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        _validate(self, "audit", AUDIT_NAMESPACE)
        return self


class FillProcessingResult(DomainModel):
    fill: BrokerFillEvent
    trade: Trade
    link: TradeExecutionLink
    accounting: PortfolioTradeApplication
    record: FillProcessingRecord
    audit: FillExecutionAuditRecord

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        expected = portfolio_semantic_hash(
            {
                "fill_event_hash": self.fill.event_hash,
                "trade_hash": trade_semantic_hash(self.trade),
                "accounting_transition_hash": (
                    self.accounting.transition.transition_hash
                ),
                "lifecycle_event_identity": self.record.lifecycle_event_identity,
            }
        )
        if (
            self.trade.trade_id != self.link.trade_id
            or self.fill.fill_event_id != self.link.fill_event_id
            or self.record.trade_id != self.trade.trade_id
            or self.audit.trade_id != self.trade.trade_id
            or self.record.result_hash != expected
            or self.audit.processing_result_hash != expected
        ):
            raise ValueError("fill processing result integrity differs")
        return self


def create_trade(*, fill: BrokerFillEvent, order: Order) -> Trade:
    if fill.order_id != order.order_id:
        raise FillProcessingError(FillErrorCode.FILL_ORDER_MISMATCH)
    if fill.symbol != order.symbol:
        raise FillProcessingError(FillErrorCode.FILL_SYMBOL_MISMATCH)
    if fill.side is not order.side:
        raise FillProcessingError(FillErrorCode.FILL_SIDE_MISMATCH)
    trade_id = uuid5(
        TRADE_NAMESPACE,
        portfolio_semantic_hash(
            {
                "fill_identity_hash": fill.fill_identity_hash,
                "order_id": str(order.order_id),
                "adapter_identity_hash": fill.adapter_identity_hash,
            }
        ),
    )
    return Trade(
        trade_id=trade_id,
        order_id=order.order_id,
        symbol=fill.symbol,
        side=fill.side,
        quantity=fill.fill_quantity,
        price=fill.fill_price,
        timestamp=fill.fill_timestamp,
        commission=fill.commission,
        strategy_id=order.strategy_id,
    )


def create_trade_link(
    *, fill: BrokerFillEvent, trade: Trade, submission: OrderSubmissionBundle
) -> TradeExecutionLink:
    return _finalize(
        TradeExecutionLink,
        {
            "trade_id": trade.trade_id,
            "fill_event_id": fill.fill_event_id,
            "fill_identity_hash": fill.fill_identity_hash,
            "broker_fill_id": fill.broker_fill_id,
            "broker_order_id": fill.broker_order_id,
            "client_order_id": fill.client_order_id,
            "order_id": fill.order_id,
            "execution_attempt_id": submission.request.execution_attempt_id,
            "execution_request_id": submission.request.execution_request_id,
            "authorization_id": submission.request.authorization_id,
        },
        "link",
        LINK_NAMESPACE,
    )


def create_processing_record(
    *,
    fill: BrokerFillEvent,
    trade: Trade,
    application: PortfolioTradeApplication,
    lifecycle_event_identity: str,
    at: datetime,
) -> FillProcessingRecord:
    result_hash = portfolio_semantic_hash(
        {
            "fill_event_hash": fill.event_hash,
            "trade_hash": trade_semantic_hash(trade),
            "accounting_transition_hash": application.transition.transition_hash,
            "lifecycle_event_identity": lifecycle_event_identity,
        }
    )
    return _finalize(
        FillProcessingRecord,
        {
            "fill_event_id": fill.fill_event_id,
            "fill_identity_hash": fill.fill_identity_hash,
            "trade_id": trade.trade_id,
            "state": FillProcessingState.APPLIED,
            "lifecycle_event_identity": lifecycle_event_identity,
            "accounting_transition_id": application.transition.transition_id,
            "accounting_transition_hash": application.transition.transition_hash,
            "result_hash": result_hash,
            "created_at": at,
            "updated_at": at,
        },
        "processing_record",
        RECORD_NAMESPACE,
        id_field="processing_record_id",
        hash_field="record_hash",
    )


def create_audit(
    *,
    fill: BrokerFillEvent,
    submission: OrderSubmissionBundle,
    record: FillProcessingRecord,
) -> FillExecutionAuditRecord:
    return _finalize(
        FillExecutionAuditRecord,
        {
            "fill_identity_hash": fill.fill_identity_hash,
            "adapter_identity_hash": fill.adapter_identity_hash,
            "order_id": fill.order_id,
            "submission_record_id": submission.record.submission_record_id,
            "trade_id": record.trade_id,
            "lifecycle_event_identity": record.lifecycle_event_identity,
            "accounting_transition_id": record.accounting_transition_id,
            "processing_result_hash": record.result_hash,
            "result": "APPLIED",
        },
        "audit",
        AUDIT_NAMESPACE,
    )


class FillTradeIntegrityChecker:
    def validate(self, result: FillProcessingResult, *, order: Order) -> None:
        if (
            result.trade.trade_id != result.link.trade_id
            or result.fill.fill_event_id != result.link.fill_event_id
            or result.fill.fill_identity_hash != result.link.fill_identity_hash
        ):
            raise FillProcessingError(FillErrorCode.TRADE_FILL_LINK_DIVERGENCE)
        if (
            result.trade.order_id != order.order_id
            or result.trade.quantity != result.fill.fill_quantity
            or result.trade.commission != result.fill.commission
        ):
            raise FillProcessingError(FillErrorCode.ORDER_FILL_REPLAY_DIVERGENCE)
        if (
            result.accounting.transition.trade_id != result.trade.trade_id
            or result.accounting.transition.commission_delta != result.trade.commission
        ):
            raise FillProcessingError(
                FillErrorCode.PORTFOLIO_ACCOUNTING_REPLAY_DIVERGENCE
            )
        if result.record.result_hash != result.audit.processing_result_hash:
            raise FillProcessingError(FillErrorCode.FILL_PROCESSING_FAILED)


def _fill_finalize(values: dict[str, object]) -> BrokerFillEvent:
    identity = cast(str, values["fill_identity_hash"])
    event_id = uuid5(FILL_NAMESPACE, identity)
    provisional_values: dict[str, Any] = {
        **values,
        "fill_event_id": event_id,
        "event_hash": "0" * 64,
    }
    provisional = BrokerFillEvent.model_construct(**provisional_values)
    digest = portfolio_semantic_hash(
        provisional.model_dump(mode="json", exclude={"event_hash"})
    )
    return BrokerFillEvent.model_validate(
        {**values, "fill_event_id": event_id, "event_hash": digest}
    )


def _finalize(
    model: type[_H],
    values: dict[str, object],
    prefix: str,
    namespace: UUID,
    *,
    id_field: str | None = None,
    hash_field: str | None = None,
) -> _H:
    ident = id_field or f"{prefix}_id"
    digest = hash_field or f"{prefix}_hash"
    provisional_values: dict[str, Any] = {
        **values,
        ident: UUID(int=0),
        digest: "0" * 64,
    }
    provisional = model.model_construct(**provisional_values)
    value_hash = portfolio_semantic_hash(
        cast(DomainModel, provisional).model_dump(mode="json", exclude={ident, digest})
    )
    return model.model_validate(
        {**values, ident: uuid5(namespace, value_hash), digest: value_hash}
    )


def _validate(
    value: DomainModel,
    prefix: str,
    namespace: UUID,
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
        namespace, value_hash
    ):
        raise ValueError(f"{prefix} identity differs")
