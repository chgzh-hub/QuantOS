"""Deterministic core Order factory and broker-free lifecycle state machine."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.enums import OrderStatus, OrderType, Side
from quantos.core.models import Instrument, Order
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import SemanticVersion, Sha256Hex
from quantos.core.types import NonEmptyStr, PositiveDecimal, UtcDateTime
from quantos.execution.models import (
    ExecutionAttempt,
    ExecutionAttemptState,
    ExecutionOrderLink,
    ExecutionPolicy,
    ExecutionRequest,
)
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.execution_handoff import ExecutionEnvironment
from quantos.risk.integration import IntegratedRiskContext
from quantos.risk.models import domain_model_hash

FACTORY_POLICY_NAMESPACE = UUID("c01b96f0-259b-5cdf-b044-4be44d3eb13b")
INSTRUCTION_NAMESPACE = UUID("0ea17533-e41f-53a8-8116-a682f0a38451")
ORDER_NAMESPACE = UUID("4cf82dd0-53d1-5e78-a40d-026642f91911")
CREATION_IDENTITY_NAMESPACE = UUID("8b1e55a5-793f-5937-9941-ddde2bd47136")
COMMAND_NAMESPACE = UUID("16d997b1-32d0-5d27-8f91-199892074951")
EVENT_NAMESPACE = UUID("7c4ebed0-e6c3-5ea1-af29-c0e2d7437e5c")

ZERO = Decimal("0")
_Hashed = TypeVar("_Hashed", bound=DomainModel)


class OrderLifecycleErrorCode(StrEnum):
    ORDER_FACTORY_NOT_AUTHORIZED = "ORDER_FACTORY_NOT_AUTHORIZED"
    ORDER_FACTORY_POLICY_MISMATCH = "ORDER_FACTORY_POLICY_MISMATCH"
    ORDER_QUANTITY_INVALID = "ORDER_QUANTITY_INVALID"
    ORDER_LIMIT_PRICE_INVALID = "ORDER_LIMIT_PRICE_INVALID"
    ORDER_QUANTIZATION_REQUIRED = "ORDER_QUANTIZATION_REQUIRED"
    ORDER_ALREADY_CREATED = "ORDER_ALREADY_CREATED"
    ORDER_CREATION_CONFLICT = "ORDER_CREATION_CONFLICT"
    ORDER_EVENT_IDENTITY_CONFLICT = "ORDER_EVENT_IDENTITY_CONFLICT"
    ORDER_EVENT_OUT_OF_ORDER = "ORDER_EVENT_OUT_OF_ORDER"
    ORDER_TRANSITION_INVALID = "ORDER_TRANSITION_INVALID"
    ORDER_OVERFILL = "ORDER_OVERFILL"
    ORDER_TERMINAL_STATE = "ORDER_TERMINAL_STATE"
    ORDER_LIFECYCLE_REPLAY_DIVERGENCE = "ORDER_LIFECYCLE_REPLAY_DIVERGENCE"
    ORDER_PERSISTENCE_INTEGRITY_ERROR = "ORDER_PERSISTENCE_INTEGRITY_ERROR"


class OrderLifecycleError(RuntimeError):
    def __init__(self, code: OrderLifecycleErrorCode) -> None:
        self.code = code
        super().__init__(code.value)


class OrderLifecycleEventType(StrEnum):
    CREATED = "created"
    STATUS_CHANGED = "status_changed"


class OrderFactoryPolicy(DomainModel):
    factory_policy_id: UUID
    version: SemanticVersion
    status: Literal["TESTING"]
    allowed_order_types: tuple[OrderType, ...]
    quantity_handling: Literal["AUTHORIZED_PROJECTED_DELTA_EXACT"]
    lot_size_behavior: Literal["REQUIRE_EXACT_INSTRUMENT_MULTIPLE"]
    limit_price_behavior: Literal["REQUIRE_EXACT_INSTRUMENT_TICK"]
    economic_modification_allowed: Literal[False]
    environment: Literal[ExecutionEnvironment.SIMULATION]
    authority: Literal["SYNTHETIC_TEST_ONLY"]
    created_at: UtcDateTime
    factory_policy_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls, *, version: str, created_at: datetime
    ) -> OrderFactoryPolicy:
        return _finalize(
            cls,
            {
                "version": version,
                "status": "TESTING",
                "allowed_order_types": (OrderType.MARKET, OrderType.LIMIT),
                "quantity_handling": "AUTHORIZED_PROJECTED_DELTA_EXACT",
                "lot_size_behavior": "REQUIRE_EXACT_INSTRUMENT_MULTIPLE",
                "limit_price_behavior": "REQUIRE_EXACT_INSTRUMENT_TICK",
                "economic_modification_allowed": False,
                "environment": ExecutionEnvironment.SIMULATION,
                "authority": "SYNTHETIC_TEST_ONLY",
                "created_at": created_at,
            },
            "factory_policy",
            FACTORY_POLICY_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        if self.allowed_order_types != (OrderType.MARKET, OrderType.LIMIT):
            raise ValueError("order factory type authority differs")
        _validate(self, "factory_policy", FACTORY_POLICY_NAMESPACE)
        return self


class ExecutableOrderInstruction(DomainModel):
    instruction_id: UUID
    execution_attempt_id: UUID
    execution_request_id: UUID
    authorization_id: UUID
    instrument_id: UUID
    symbol: NonEmptyStr
    exchange: NonEmptyStr
    side: Side
    quantity: PositiveDecimal
    order_type: OrderType
    limit_price: PositiveDecimal | None
    lot_size: PositiveDecimal
    tick_size: PositiveDecimal
    source_effective_intent_hash: Sha256Hex
    source_execution_request_hash: Sha256Hex
    source_risk_context_hash: Sha256Hex
    source_normalized_intent_hash: Sha256Hex
    source_projected_facts_hash: Sha256Hex
    factory_policy_hash: Sha256Hex
    created_at: UtcDateTime
    instruction_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        request: ExecutionRequest,
        attempt: ExecutionAttempt,
        authorized_context: IntegratedRiskContext,
        instrument: Instrument,
        policy: OrderFactoryPolicy,
    ) -> ExecutableOrderInstruction:
        if (
            attempt.state is not ExecutionAttemptState.READY_FOR_ORDER_CREATION
            or attempt.execution_request_id != request.execution_request_id
            or attempt.authorization_id != request.authorization_id
            or attempt.effective_intent_hash != request.effective_intent_hash
            or request.environment is not ExecutionEnvironment.SIMULATION
        ):
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_FACTORY_NOT_AUTHORIZED
            )
        intent = request.effective_intent
        if (
            authorized_context.order_intent != intent
            or authorized_context.normalized_intent.order_intent_id
            != intent.order_intent_id
            or instrument.symbol != intent.symbol
            or intent.order_type not in policy.allowed_order_types
        ):
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_FACTORY_POLICY_MISMATCH
            )
        delta = authorized_context.projected_facts.quantity_delta
        if delta == ZERO:
            raise OrderLifecycleError(OrderLifecycleErrorCode.ORDER_QUANTITY_INVALID)
        side = Side.BUY if delta > ZERO else Side.SELL
        quantity = abs(delta)
        if side is not intent.side:
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_FACTORY_POLICY_MISMATCH
            )
        if quantity % instrument.lot_size != ZERO:
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_QUANTIZATION_REQUIRED
            )
        limit_price = intent.limit_price
        if intent.order_type is OrderType.LIMIT:
            if limit_price is None or limit_price % instrument.tick_size != ZERO:
                raise OrderLifecycleError(
                    OrderLifecycleErrorCode.ORDER_LIMIT_PRICE_INVALID
                )
        elif limit_price is not None:
            raise OrderLifecycleError(OrderLifecycleErrorCode.ORDER_LIMIT_PRICE_INVALID)
        return _finalize(
            cls,
            {
                "execution_attempt_id": attempt.execution_attempt_id,
                "execution_request_id": request.execution_request_id,
                "authorization_id": request.authorization_id,
                "instrument_id": instrument.instrument_id,
                "symbol": intent.symbol,
                "exchange": instrument.exchange,
                "side": side,
                "quantity": quantity,
                "order_type": intent.order_type,
                "limit_price": limit_price,
                "lot_size": instrument.lot_size,
                "tick_size": instrument.tick_size,
                "source_effective_intent_hash": request.effective_intent_hash,
                "source_execution_request_hash": request.execution_request_hash,
                "source_risk_context_hash": authorized_context.context_hash,
                "source_normalized_intent_hash": (
                    authorized_context.normalized_intent_hash
                ),
                "source_projected_facts_hash": domain_model_hash(
                    authorized_context.projected_facts
                ),
                "factory_policy_hash": policy.factory_policy_hash,
                "created_at": request.request_timestamp,
            },
            "instruction",
            INSTRUCTION_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_instruction(self) -> Self:
        if self.quantity % self.lot_size != ZERO:
            raise ValueError("instruction quantity requires explicit quantization")
        if self.order_type is OrderType.LIMIT:
            if self.limit_price is None or self.limit_price % self.tick_size != ZERO:
                raise ValueError("instruction limit price differs from exact tick")
        elif self.limit_price is not None:
            raise ValueError("market instruction cannot carry a limit price")
        _validate(self, "instruction", INSTRUCTION_NAMESPACE)
        return self


class OrderCreationIdentity(DomainModel):
    creation_identity_id: UUID
    execution_attempt_id: UUID
    execution_request_id: UUID
    instruction_hash: Sha256Hex
    factory_policy_hash: Sha256Hex
    order_id: UUID
    creation_identity_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        attempt: ExecutionAttempt,
        instruction: ExecutableOrderInstruction,
        policy: OrderFactoryPolicy,
    ) -> OrderCreationIdentity:
        order_material = portfolio_semantic_hash(
            {
                "execution_attempt_id": str(attempt.execution_attempt_id),
                "execution_request_id": str(attempt.execution_request_id),
                "instruction_hash": instruction.instruction_hash,
                "factory_policy_hash": policy.factory_policy_hash,
            }
        )
        return _finalize(
            cls,
            {
                "execution_attempt_id": attempt.execution_attempt_id,
                "execution_request_id": attempt.execution_request_id,
                "instruction_hash": instruction.instruction_hash,
                "factory_policy_hash": policy.factory_policy_hash,
                "order_id": uuid5(ORDER_NAMESPACE, order_material),
            },
            "creation_identity",
            CREATION_IDENTITY_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        order_material = portfolio_semantic_hash(
            {
                "execution_attempt_id": str(self.execution_attempt_id),
                "execution_request_id": str(self.execution_request_id),
                "instruction_hash": self.instruction_hash,
                "factory_policy_hash": self.factory_policy_hash,
            }
        )
        if self.order_id != uuid5(ORDER_NAMESPACE, order_material):
            raise ValueError("deterministic core Order identity differs")
        _validate(self, "creation_identity", CREATION_IDENTITY_NAMESPACE)
        return self


class CoreOrderFactory:
    """Pure conversion; it performs no persistence, risk, or broker operation."""

    def create_order(
        self,
        *,
        request: ExecutionRequest,
        attempt: ExecutionAttempt,
        instruction: ExecutableOrderInstruction,
        execution_policy: ExecutionPolicy,
        factory_policy: OrderFactoryPolicy,
    ) -> tuple[Order, OrderCreationIdentity]:
        if (
            execution_policy.environment is not ExecutionEnvironment.SIMULATION
            or factory_policy.environment is not ExecutionEnvironment.SIMULATION
            or instruction.execution_attempt_id != attempt.execution_attempt_id
            or instruction.execution_request_id != request.execution_request_id
            or instruction.authorization_id != request.authorization_id
            or instruction.source_effective_intent_hash != request.effective_intent_hash
            or instruction.source_execution_request_hash
            != request.execution_request_hash
            or instruction.factory_policy_hash != factory_policy.factory_policy_hash
        ):
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_FACTORY_NOT_AUTHORIZED
            )
        identity = OrderCreationIdentity.create(
            attempt=attempt, instruction=instruction, policy=factory_policy
        )
        intent = request.effective_intent
        order = Order(
            order_id=identity.order_id,
            order_intent_id=request.order_intent_id,
            strategy_id=intent.strategy_id,
            symbol=instruction.symbol,
            side=instruction.side,
            order_type=instruction.order_type,
            quantity=instruction.quantity,
            filled_quantity=ZERO,
            status=OrderStatus.CREATED,
            limit_price=instruction.limit_price,
            created_at=instruction.created_at,
            updated_at=instruction.created_at,
        )
        return order, identity


class OrderLifecycleCommand(DomainModel):
    command_id: UUID
    event_identity: NonEmptyStr
    order_id: UUID
    execution_attempt_id: UUID
    target_status: OrderStatus
    cumulative_filled_quantity: Decimal
    effective_at: UtcDateTime
    reason_code: NonEmptyStr
    command_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        event_identity: str,
        order_id: UUID,
        execution_attempt_id: UUID,
        target_status: OrderStatus,
        cumulative_filled_quantity: Decimal,
        effective_at: datetime,
        reason_code: str,
    ) -> OrderLifecycleCommand:
        return _finalize(
            cls,
            {
                "event_identity": event_identity,
                "order_id": order_id,
                "execution_attempt_id": execution_attempt_id,
                "target_status": target_status,
                "cumulative_filled_quantity": cumulative_filled_quantity,
                "effective_at": effective_at,
                "reason_code": reason_code,
            },
            "command",
            COMMAND_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_command(self) -> Self:
        if self.cumulative_filled_quantity < ZERO:
            raise ValueError("cumulative fill cannot be negative")
        _validate(self, "command", COMMAND_NAMESPACE)
        return self


class OrderLifecycleEvent(DomainModel):
    event_id: UUID
    event_identity: NonEmptyStr
    order_id: UUID
    execution_attempt_id: UUID
    sequence: int
    previous_status: OrderStatus | None
    new_status: OrderStatus
    filled_quantity_before: Decimal
    filled_quantity_after: Decimal
    event_type: OrderLifecycleEventType
    reason_code: NonEmptyStr
    effective_at: UtcDateTime
    traceability_link_hash: Sha256Hex
    factory_policy_hash: Sha256Hex
    command_hash: Sha256Hex | None
    event_hash: Sha256Hex

    @classmethod
    def create_initial(
        cls,
        *,
        order: Order,
        attempt: ExecutionAttempt,
        link: ExecutionOrderLink,
        policy: OrderFactoryPolicy,
    ) -> OrderLifecycleEvent:
        return _finalize(
            cls,
            {
                "event_identity": f"order-created:{order.order_id}",
                "order_id": order.order_id,
                "execution_attempt_id": attempt.execution_attempt_id,
                "sequence": 1,
                "previous_status": None,
                "new_status": OrderStatus.CREATED,
                "filled_quantity_before": ZERO,
                "filled_quantity_after": ZERO,
                "event_type": OrderLifecycleEventType.CREATED,
                "reason_code": "ORDER_CREATED_FROM_AUTHORIZED_EXECUTION_ATTEMPT",
                "effective_at": order.created_at,
                "traceability_link_hash": link.link_hash,
                "factory_policy_hash": policy.factory_policy_hash,
                "command_hash": None,
            },
            "event",
            EVENT_NAMESPACE,
        )

    @classmethod
    def create_transition(
        cls,
        *,
        before: Order,
        after: Order,
        attempt_id: UUID,
        sequence: int,
        command: OrderLifecycleCommand,
        link_hash: str,
        factory_policy_hash: str,
    ) -> OrderLifecycleEvent:
        return _finalize(
            cls,
            {
                "event_identity": command.event_identity,
                "order_id": before.order_id,
                "execution_attempt_id": attempt_id,
                "sequence": sequence,
                "previous_status": before.status,
                "new_status": after.status,
                "filled_quantity_before": before.filled_quantity,
                "filled_quantity_after": after.filled_quantity,
                "event_type": OrderLifecycleEventType.STATUS_CHANGED,
                "reason_code": command.reason_code,
                "effective_at": command.effective_at,
                "traceability_link_hash": link_hash,
                "factory_policy_hash": factory_policy_hash,
                "command_hash": command.command_hash,
            },
            "event",
            EVENT_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_event(self) -> Self:
        if self.sequence <= 0 or self.filled_quantity_before < ZERO:
            raise ValueError("order lifecycle event sequence/fill differs")
        initial = self.event_type is OrderLifecycleEventType.CREATED
        if initial != (self.sequence == 1 and self.previous_status is None):
            raise ValueError("initial order lifecycle event differs")
        if initial != (self.command_hash is None):
            raise ValueError("lifecycle command linkage differs")
        _validate(self, "event", EVENT_NAMESPACE)
        return self


class OrderLifecycleBundle(DomainModel):
    initial_order: Order
    current_order: Order
    link: ExecutionOrderLink
    instruction: ExecutableOrderInstruction
    factory_policy: OrderFactoryPolicy
    events: tuple[OrderLifecycleEvent, ...]


class OrderLifecycleStateMachine:
    TERMINAL = frozenset(
        {OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.REJECTED}
    )
    LEGAL: dict[OrderStatus, frozenset[OrderStatus]] = {
        OrderStatus.CREATED: frozenset(
            {OrderStatus.SUBMITTED, OrderStatus.CANCELLED, OrderStatus.REJECTED}
        ),
        OrderStatus.SUBMITTED: frozenset(
            {
                OrderStatus.ACCEPTED,
                OrderStatus.PARTIALLY_FILLED,
                OrderStatus.FILLED,
                OrderStatus.CANCELLED,
                OrderStatus.REJECTED,
            }
        ),
        OrderStatus.ACCEPTED: frozenset(
            {
                OrderStatus.PARTIALLY_FILLED,
                OrderStatus.FILLED,
                OrderStatus.CANCELLED,
                OrderStatus.REJECTED,
            }
        ),
        OrderStatus.PARTIALLY_FILLED: frozenset(
            {
                OrderStatus.PARTIALLY_FILLED,
                OrderStatus.FILLED,
                OrderStatus.CANCELLED,
            }
        ),
    }

    def transition(
        self,
        *,
        current: Order,
        command: OrderLifecycleCommand,
        attempt_id: UUID,
        sequence: int,
        link_hash: str,
        factory_policy_hash: str,
    ) -> tuple[Order, OrderLifecycleEvent]:
        if (
            current.order_id != command.order_id
            or attempt_id != command.execution_attempt_id
        ):
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_EVENT_IDENTITY_CONFLICT
            )
        if command.effective_at < current.updated_at:
            raise OrderLifecycleError(OrderLifecycleErrorCode.ORDER_EVENT_OUT_OF_ORDER)
        if current.status in self.TERMINAL:
            raise OrderLifecycleError(OrderLifecycleErrorCode.ORDER_TERMINAL_STATE)
        if command.target_status not in self.LEGAL.get(current.status, frozenset()):
            raise OrderLifecycleError(OrderLifecycleErrorCode.ORDER_TRANSITION_INVALID)
        filled = command.cumulative_filled_quantity
        if filled > current.quantity:
            raise OrderLifecycleError(OrderLifecycleErrorCode.ORDER_OVERFILL)
        if filled < current.filled_quantity:
            raise OrderLifecycleError(OrderLifecycleErrorCode.ORDER_EVENT_OUT_OF_ORDER)
        target = command.target_status
        if target is OrderStatus.PARTIALLY_FILLED and not (
            ZERO < filled < current.quantity
        ):
            raise OrderLifecycleError(OrderLifecycleErrorCode.ORDER_TRANSITION_INVALID)
        if target is OrderStatus.FILLED and filled != current.quantity:
            raise OrderLifecycleError(OrderLifecycleErrorCode.ORDER_TRANSITION_INVALID)
        if (
            target
            in {
                OrderStatus.SUBMITTED,
                OrderStatus.ACCEPTED,
                OrderStatus.CANCELLED,
                OrderStatus.REJECTED,
            }
            and filled != current.filled_quantity
        ):
            raise OrderLifecycleError(OrderLifecycleErrorCode.ORDER_TRANSITION_INVALID)
        payload = current.model_dump()
        payload.update(
            status=target,
            filled_quantity=filled,
            updated_at=command.effective_at,
        )
        after = Order.model_validate(payload)
        event = OrderLifecycleEvent.create_transition(
            before=current,
            after=after,
            attempt_id=attempt_id,
            sequence=sequence,
            command=command,
            link_hash=link_hash,
            factory_policy_hash=factory_policy_hash,
        )
        return after, event


class OrderLifecycleIntegrityChecker:
    def validate(self, bundle: OrderLifecycleBundle) -> Order:
        if (
            not bundle.events
            or bundle.events[0].event_type is not OrderLifecycleEventType.CREATED
        ):
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_PERSISTENCE_INTEGRITY_ERROR
            )
        if (
            bundle.link.order_id != bundle.initial_order.order_id
            or bundle.link.execution_attempt_id
            != bundle.instruction.execution_attempt_id
            or bundle.link.effective_intent_hash
            != bundle.instruction.source_effective_intent_hash
        ):
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_PERSISTENCE_INTEGRITY_ERROR
            )
        initial = bundle.events[0]
        if (
            initial.sequence != 1
            or initial.order_id != bundle.initial_order.order_id
            or initial.new_status is not OrderStatus.CREATED
            or initial.filled_quantity_after != ZERO
            or initial.traceability_link_hash != bundle.link.link_hash
        ):
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_LIFECYCLE_REPLAY_DIVERGENCE
            )
        current = bundle.initial_order
        expected_sequence = 2
        machine = OrderLifecycleStateMachine()
        for event in bundle.events[1:]:
            if event.sequence != expected_sequence or event.command_hash is None:
                raise OrderLifecycleError(
                    OrderLifecycleErrorCode.ORDER_EVENT_OUT_OF_ORDER
                )
            command = OrderLifecycleCommand.create(
                event_identity=event.event_identity,
                order_id=event.order_id,
                execution_attempt_id=event.execution_attempt_id,
                target_status=event.new_status,
                cumulative_filled_quantity=event.filled_quantity_after,
                effective_at=event.effective_at,
                reason_code=event.reason_code,
            )
            if command.command_hash != event.command_hash:
                raise OrderLifecycleError(
                    OrderLifecycleErrorCode.ORDER_LIFECYCLE_REPLAY_DIVERGENCE
                )
            current, expected_event = machine.transition(
                current=current,
                command=command,
                attempt_id=bundle.link.execution_attempt_id,
                sequence=expected_sequence,
                link_hash=bundle.link.link_hash,
                factory_policy_hash=bundle.factory_policy.factory_policy_hash,
            )
            if expected_event != event:
                raise OrderLifecycleError(
                    OrderLifecycleErrorCode.ORDER_LIFECYCLE_REPLAY_DIVERGENCE
                )
            expected_sequence += 1
        if current != bundle.current_order:
            raise OrderLifecycleError(
                OrderLifecycleErrorCode.ORDER_LIFECYCLE_REPLAY_DIVERGENCE
            )
        return current


def order_semantic_hash(order: Order) -> str:
    return portfolio_semantic_hash(order.model_dump(mode="json"))


def _finalize(
    model: type[_Hashed], values: dict[str, object], prefix: str, namespace: UUID
) -> _Hashed:
    provisional_values: dict[str, Any] = {
        **values,
        f"{prefix}_id": UUID(int=0),
        f"{prefix}_hash": "0" * 64,
    }
    provisional = model.model_construct(**provisional_values)
    value_hash = portfolio_semantic_hash(
        cast(DomainModel, provisional).model_dump(
            mode="json", exclude={f"{prefix}_id", f"{prefix}_hash"}
        )
    )
    return model.model_validate(
        {
            **values,
            f"{prefix}_id": uuid5(namespace, value_hash),
            f"{prefix}_hash": value_hash,
        }
    )


def _validate(value: DomainModel, prefix: str, namespace: UUID) -> None:
    value_hash = portfolio_semantic_hash(
        value.model_dump(mode="json", exclude={f"{prefix}_id", f"{prefix}_hash"})
    )
    if getattr(value, f"{prefix}_hash") != value_hash or getattr(
        value, f"{prefix}_id"
    ) != uuid5(namespace, value_hash):
        raise ValueError(f"{prefix} identity differs")
