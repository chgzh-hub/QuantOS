"""Deterministic Paper market-session and orderbook engineering contracts."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.enums import OrderType, Side
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonEmptyStr, NonNegativeDecimal, UtcDateTime
from quantos.execution.paper import PaperMarketState
from quantos.execution.paper_execution_models import PaperMarketContextV2
from quantos.execution.paper_venue import (
    DurablePaperVenueOrderStatus,
    PaperVenueOrder,
    PaperVenueSnapshot,
)
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.execution_handoff import ExecutionEnvironment

SESSION_NS = UUID("84283e44-ec5c-586d-b341-d969084c5f65")
EVENT_NS = UUID("155a2acb-ed26-582e-8eca-fb4ce3f456c4")
PRIORITY_NS = UUID("c0ce7356-c178-55eb-bf08-f751f60ce70e")
POLICY_NS = UUID("84c5eac8-a6ef-5b25-b922-9f51d8ca25f1")
BINDING_NS = UUID("ff46a73f-4191-566a-9752-b7e098efea77")
BOOK_NS = UUID("82fcb24e-5858-5c7d-a07f-f1d7f46e2529")
EVALUATION_NS = UUID("c5f4530e-0252-58b8-a915-c13fc2e0de45")
REPLAY_NS = UUID("fb00e4a6-b0c1-51bd-9158-0e123093bb51")

_Hashed = TypeVar("_Hashed", bound=DomainModel)


class PaperMarketSessionStatus(StrEnum):
    PRE_OPEN = "pre_open"
    OPEN = "open"
    HALTED = "halted"
    CLOSED = "closed"


class PaperMarketSessionEventType(StrEnum):
    SESSION_CREATED = "session_created"
    SESSION_TRANSITIONED = "session_transitioned"
    ORDER_BOUND = "order_bound"
    ORDER_EXPIRED = "order_expired"
    GTC_CARRY_FORWARD_PENDING = "gtc_carry_forward_pending"
    MATCHING_EVALUATED = "matching_evaluated"


class PaperOrderTimeInForce(StrEnum):
    DAY = "day"
    GTC = "gtc"


class PaperMatchingPriorityKind(StrEnum):
    PRICE_TIME_ENGINEERING_ONLY = "price_time_engineering_only"


class PaperClosedDayOrderBehavior(StrEnum):
    EXPIRE_VENUE_MAP_LOCAL_CANCELLED = "expire_venue_map_local_cancelled"


class PaperGtcBehavior(StrEnum):
    CARRY_FORWARD_FOUNDATION_ONLY = "carry_forward_foundation_only"


class PaperMarketSessionErrorCode(StrEnum):
    PAPER_MARKET_SESSION_TRANSITION_INVALID = "PAPER_MARKET_SESSION_TRANSITION_INVALID"
    PAPER_MARKET_SESSION_CONTEXT_CONFLICT = "PAPER_MARKET_SESSION_CONTEXT_CONFLICT"
    PAPER_MARKET_SESSION_AUTHORITY_MISMATCH = "PAPER_MARKET_SESSION_AUTHORITY_MISMATCH"
    PAPER_MARKET_SESSION_NOT_OPEN = "PAPER_MARKET_SESSION_NOT_OPEN"
    PAPER_MARKET_SESSION_SUBMIT_BLOCKED = "PAPER_MARKET_SESSION_SUBMIT_BLOCKED"
    PAPER_MARKET_SESSION_PREOPEN_MARKET_BLOCKED = (
        "PAPER_MARKET_SESSION_PREOPEN_MARKET_BLOCKED"
    )
    PAPER_MARKET_SESSION_ORDER_BINDING_CONFLICT = (
        "PAPER_MARKET_SESSION_ORDER_BINDING_CONFLICT"
    )
    PAPER_MARKET_SESSION_EVENT_SEQUENCE_INVALID = (
        "PAPER_MARKET_SESSION_EVENT_SEQUENCE_INVALID"
    )
    PAPER_ORDERBOOK_PRIORITY_CONFLICT = "PAPER_ORDERBOOK_PRIORITY_CONFLICT"
    PAPER_ORDERBOOK_REPLAY_DIVERGENCE = "PAPER_ORDERBOOK_REPLAY_DIVERGENCE"
    PAPER_ORDERBOOK_INTEGRITY_FAILURE = "PAPER_ORDERBOOK_INTEGRITY_FAILURE"
    PAPER_MATCHING_CONTEXT_CONFLICT = "PAPER_MATCHING_CONTEXT_CONFLICT"
    PAPER_MATCHING_EVALUATION_CONFLICT = "PAPER_MATCHING_EVALUATION_CONFLICT"
    PAPER_MARKET_SESSION_PERSISTENCE_FAILURE = (
        "PAPER_MARKET_SESSION_PERSISTENCE_FAILURE"
    )


class PaperMarketSessionError(RuntimeError):
    def __init__(self, code: PaperMarketSessionErrorCode) -> None:
        self.code = code
        super().__init__(code.value)


LEGAL_MARKET_SESSION_TRANSITIONS: dict[
    PaperMarketSessionStatus, frozenset[PaperMarketSessionStatus]
] = {
    PaperMarketSessionStatus.PRE_OPEN: frozenset(
        {PaperMarketSessionStatus.OPEN, PaperMarketSessionStatus.CLOSED}
    ),
    PaperMarketSessionStatus.OPEN: frozenset(
        {PaperMarketSessionStatus.HALTED, PaperMarketSessionStatus.CLOSED}
    ),
    PaperMarketSessionStatus.HALTED: frozenset(
        {PaperMarketSessionStatus.OPEN, PaperMarketSessionStatus.CLOSED}
    ),
    PaperMarketSessionStatus.CLOSED: frozenset(),
}


class PaperMatchingPriorityPolicy(DomainModel):
    priority_policy_id: UUID
    version: NonEmptyStr
    kind: Literal[PaperMatchingPriorityKind.PRICE_TIME_ENGINEERING_ONLY]
    market_before_limit: Literal[True]
    accepted_at_then_sequence: Literal[True]
    real_queue_position_claimed: Literal[False]
    environment: Literal[ExecutionEnvironment.SIMULATION]
    authority: Literal["ENGINEERING_ONLY"]
    priority_policy_hash: Sha256Hex

    @classmethod
    def create_testing(cls, *, version: str) -> PaperMatchingPriorityPolicy:
        return _finish(
            cls,
            {
                "version": version,
                "kind": PaperMatchingPriorityKind.PRICE_TIME_ENGINEERING_ONLY,
                "market_before_limit": True,
                "accepted_at_then_sequence": True,
                "real_queue_position_claimed": False,
                "environment": ExecutionEnvironment.SIMULATION,
                "authority": "ENGINEERING_ONLY",
            },
            "priority_policy",
            PRIORITY_NS,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "priority_policy", PRIORITY_NS)
        return self


class PaperVenueLifecyclePolicy(DomainModel):
    lifecycle_policy_id: UUID
    version: NonEmptyStr
    matching_priority_policy_hash: Sha256Hex
    transition_rules: tuple[NonEmptyStr, ...]
    pre_open_limit_allowed: Literal[True]
    pre_open_market_allowed: Literal[False]
    halted_cancel_allowed: Literal[True]
    halted_submit_allowed: Literal[False]
    closed_day_order_behavior: Literal[
        PaperClosedDayOrderBehavior.EXPIRE_VENUE_MAP_LOCAL_CANCELLED
    ]
    gtc_behavior: Literal[PaperGtcBehavior.CARRY_FORWARD_FOUNDATION_ONLY]
    explicit_tif_required: Literal[True]
    internal_cross_matching_supported: Literal[False]
    environment: Literal[ExecutionEnvironment.SIMULATION]
    authority: Literal["TESTING_ENGINEERING_ONLY"]
    lifecycle_policy_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls, *, version: str, priority_policy: PaperMatchingPriorityPolicy
    ) -> PaperVenueLifecyclePolicy:
        rules = tuple(
            f"{source.value}->{target.value}"
            for source, targets in LEGAL_MARKET_SESSION_TRANSITIONS.items()
            for target in sorted(targets, key=lambda item: item.value)
        )
        return _finish(
            cls,
            {
                "version": version,
                "matching_priority_policy_hash": priority_policy.priority_policy_hash,
                "transition_rules": rules,
                "pre_open_limit_allowed": True,
                "pre_open_market_allowed": False,
                "halted_cancel_allowed": True,
                "halted_submit_allowed": False,
                "closed_day_order_behavior": (
                    PaperClosedDayOrderBehavior.EXPIRE_VENUE_MAP_LOCAL_CANCELLED
                ),
                "gtc_behavior": PaperGtcBehavior.CARRY_FORWARD_FOUNDATION_ONLY,
                "explicit_tif_required": True,
                "internal_cross_matching_supported": False,
                "environment": ExecutionEnvironment.SIMULATION,
                "authority": "TESTING_ENGINEERING_ONLY",
            },
            "lifecycle_policy",
            POLICY_NS,
        )

    def allows_submit(
        self, status: PaperMarketSessionStatus, order_type: OrderType
    ) -> bool:
        if status is PaperMarketSessionStatus.OPEN:
            return True
        if status is PaperMarketSessionStatus.PRE_OPEN:
            return (
                self.pre_open_limit_allowed
                if order_type is OrderType.LIMIT
                else self.pre_open_market_allowed
            )
        if status is PaperMarketSessionStatus.HALTED:
            return self.halted_submit_allowed
        return False

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "lifecycle_policy", POLICY_NS)
        return self


class PaperMarketSession(DomainModel):
    market_session_id: UUID
    venue_session_id: UUID
    instrument_id: NonEmptyStr
    symbol: NonEmptyStr
    exchange: NonEmptyStr
    session_date: date
    opened_at: UtcDateTime
    scheduled_close_at: UtcDateTime | None
    closed_at: UtcDateTime | None
    last_transition_at: UtcDateTime
    status: PaperMarketSessionStatus
    status_sequence: int
    lifecycle_policy_hash: Sha256Hex
    market_authority_hash: Sha256Hex
    environment: Literal[ExecutionEnvironment.SIMULATION]
    authority: Literal["ENGINEERING_MARKET_SESSION_ONLY"]
    session_hash: Sha256Hex

    @classmethod
    def create_pre_open(
        cls,
        *,
        venue_session_id: UUID,
        instrument_id: str,
        symbol: str,
        exchange: str,
        session_date: date,
        opened_at: datetime,
        scheduled_close_at: datetime | None,
        lifecycle_policy: PaperVenueLifecyclePolicy,
        market_authority_hash: str,
    ) -> PaperMarketSession:
        values: dict[str, object] = {
            "venue_session_id": venue_session_id,
            "instrument_id": instrument_id,
            "symbol": symbol,
            "exchange": exchange,
            "session_date": session_date,
            "opened_at": opened_at,
            "scheduled_close_at": scheduled_close_at,
            "closed_at": None,
            "last_transition_at": opened_at,
            "status": PaperMarketSessionStatus.PRE_OPEN,
            "status_sequence": 1,
            "lifecycle_policy_hash": lifecycle_policy.lifecycle_policy_hash,
            "market_authority_hash": market_authority_hash,
            "environment": ExecutionEnvironment.SIMULATION,
            "authority": "ENGINEERING_MARKET_SESSION_ONLY",
        }
        provisional = cast(Any, cls).model_construct(
            **values, market_session_id=UUID(int=0), session_hash="0" * 64
        )
        payload = provisional.model_dump(mode="json")
        identity_hash = portfolio_semantic_hash(
            {key: payload[key] for key in _MARKET_SESSION_IDENTITY_FIELDS}
        )
        return _session_finish(values, uuid5(SESSION_NS, identity_hash))

    def transition(
        self, new_status: PaperMarketSessionStatus, *, effective_at: datetime
    ) -> PaperMarketSession:
        if new_status not in LEGAL_MARKET_SESSION_TRANSITIONS[self.status]:
            raise PaperMarketSessionError(
                PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_TRANSITION_INVALID
            )
        return _session_finish(
            {
                **self.model_dump(exclude={"market_session_id", "session_hash"}),
                "status": new_status,
                "status_sequence": self.status_sequence + 1,
                "last_transition_at": effective_at,
                "closed_at": (
                    effective_at
                    if new_status is PaperMarketSessionStatus.CLOSED
                    else None
                ),
            },
            self.market_session_id,
        )

    @model_validator(mode="after")
    def validate_session(self) -> Self:
        if self.status_sequence <= 0 or self.last_transition_at < self.opened_at:
            raise ValueError("market session sequence or time differs")
        if (
            self.scheduled_close_at is not None
            and self.scheduled_close_at < self.opened_at
        ):
            raise ValueError("market session scheduled close predates session")
        if (self.status is PaperMarketSessionStatus.CLOSED) != (
            self.closed_at is not None
        ):
            raise ValueError("market session close semantics differ")
        payload = self.model_dump(mode="json")
        identity_hash = portfolio_semantic_hash(
            {key: payload[key] for key in _MARKET_SESSION_IDENTITY_FIELDS}
        )
        if self.market_session_id != uuid5(SESSION_NS, identity_hash):
            raise ValueError("market session identity differs")
        expected = portfolio_semantic_hash(
            self.model_dump(mode="json", exclude={"session_hash"})
        )
        if self.session_hash != expected:
            raise ValueError("market session hash differs")
        return self


_MARKET_SESSION_IDENTITY_FIELDS = (
    "venue_session_id",
    "instrument_id",
    "symbol",
    "exchange",
    "session_date",
    "opened_at",
    "scheduled_close_at",
    "lifecycle_policy_hash",
    "market_authority_hash",
    "environment",
    "authority",
)


class PaperMarketSessionEvent(DomainModel):
    event_id: UUID
    market_session_id: UUID
    sequence: int
    event_type: PaperMarketSessionEventType
    previous_status: PaperMarketSessionStatus
    new_status: PaperMarketSessionStatus
    reason_code: NonEmptyStr
    effective_at: UtcDateTime
    payload: dict[str, object]
    payload_hash: Sha256Hex
    event_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        market_session_id: UUID,
        sequence: int,
        event_type: PaperMarketSessionEventType,
        previous_status: PaperMarketSessionStatus,
        new_status: PaperMarketSessionStatus,
        reason_code: str,
        effective_at: datetime,
        payload: dict[str, object],
    ) -> PaperMarketSessionEvent:
        if sequence <= 0:
            raise PaperMarketSessionError(
                PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_EVENT_SEQUENCE_INVALID
            )
        return _finish(
            cls,
            {
                "market_session_id": market_session_id,
                "sequence": sequence,
                "event_type": event_type,
                "previous_status": previous_status,
                "new_status": new_status,
                "reason_code": reason_code,
                "effective_at": effective_at,
                "payload": payload,
                "payload_hash": portfolio_semantic_hash(payload),
            },
            "event",
            EVENT_NS,
        )

    @model_validator(mode="after")
    def validate_event(self) -> Self:
        if self.sequence <= 0 or self.payload_hash != portfolio_semantic_hash(
            self.payload
        ):
            raise ValueError("market session event payload or sequence differs")
        _check(self, "event", EVENT_NS)
        return self


class PaperVenueOrderBinding(DomainModel):
    binding_id: UUID
    market_session_id: UUID
    venue_order_id: NonEmptyStr
    time_in_force: PaperOrderTimeInForce
    priority_sequence: int
    accepted_at: UtcDateTime
    lifecycle_policy_hash: Sha256Hex
    order_hash_at_binding: Sha256Hex
    binding_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        market_session: PaperMarketSession,
        order: PaperVenueOrder,
        time_in_force: PaperOrderTimeInForce,
        priority_sequence: int,
    ) -> PaperVenueOrderBinding:
        if (
            priority_sequence <= 0
            or order.session_id != market_session.venue_session_id
        ):
            raise PaperMarketSessionError(
                PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_AUTHORITY_MISMATCH
            )
        return _finish(
            cls,
            {
                "market_session_id": market_session.market_session_id,
                "venue_order_id": order.venue_order_id,
                "time_in_force": time_in_force,
                "priority_sequence": priority_sequence,
                "accepted_at": order.accepted_at,
                "lifecycle_policy_hash": market_session.lifecycle_policy_hash,
                "order_hash_at_binding": order.order_hash,
            },
            "binding",
            BINDING_NS,
        )

    def event_payload(self) -> dict[str, object]:
        return self.model_dump(mode="json")

    @model_validator(mode="after")
    def validate_binding(self) -> Self:
        if self.priority_sequence <= 0:
            raise ValueError("paper order priority sequence must be positive")
        _check(self, "binding", BINDING_NS)
        return self


class PaperOrderBookEntry(DomainModel):
    venue_order_id: NonEmptyStr
    client_order_id: NonEmptyStr
    market_session_id: UUID
    side: Side
    order_type: OrderType
    limit_price: Decimal | None
    accepted_at: UtcDateTime
    priority_sequence: int
    time_in_force: PaperOrderTimeInForce
    remaining_quantity: NonNegativeDecimal
    current_order_hash: Sha256Hex
    binding_hash: Sha256Hex

    @property
    def priority_key(self) -> tuple[int, Decimal, datetime, int, str]:
        bucket = 0 if self.order_type is OrderType.MARKET else 1
        price = self.limit_price or Decimal("0")
        return (
            bucket,
            -price if self.side is Side.BUY else price,
            self.accepted_at,
            self.priority_sequence,
            self.venue_order_id,
        )

    @model_validator(mode="after")
    def validate_entry(self) -> Self:
        if (self.order_type is OrderType.LIMIT) != (self.limit_price is not None):
            raise ValueError("paper orderbook limit semantics differ")
        if self.priority_sequence <= 0:
            raise ValueError("paper orderbook priority must be positive")
        return self


class PaperOrderBook(DomainModel):
    orderbook_id: UUID
    market_session_id: UUID
    market_session_hash: Sha256Hex
    lifecycle_policy_hash: Sha256Hex
    symbol: NonEmptyStr
    exchange: NonEmptyStr
    market_orders: tuple[PaperOrderBookEntry, ...]
    buy_orders: tuple[PaperOrderBookEntry, ...]
    sell_orders: tuple[PaperOrderBookEntry, ...]
    source_event_hashes: tuple[Sha256Hex, ...]
    orderbook_hash: Sha256Hex

    @classmethod
    def project(
        cls,
        *,
        market_session: PaperMarketSession,
        venue_snapshot: PaperVenueSnapshot,
        events: tuple[PaperMarketSessionEvent, ...],
    ) -> PaperOrderBook:
        if venue_snapshot.session.session_id != market_session.venue_session_id:
            raise PaperMarketSessionError(
                PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_AUTHORITY_MISMATCH
            )
        _validate_event_sequence(events, market_session.market_session_id)
        bindings: dict[str, PaperVenueOrderBinding] = {}
        binding_event_hashes: list[str] = []
        for event in events:
            if event.event_type is not PaperMarketSessionEventType.ORDER_BOUND:
                continue
            try:
                binding = PaperVenueOrderBinding.model_validate(event.payload)
            except ValueError as exc:
                raise PaperMarketSessionError(
                    PaperMarketSessionErrorCode.PAPER_ORDERBOOK_INTEGRITY_FAILURE
                ) from exc
            if binding.market_session_id != market_session.market_session_id:
                raise PaperMarketSessionError(
                    PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_AUTHORITY_MISMATCH
                )
            existing = bindings.get(binding.venue_order_id)
            if existing is not None and existing != binding:
                raise PaperMarketSessionError(
                    PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_ORDER_BINDING_CONFLICT
                )
            bindings[binding.venue_order_id] = binding
            binding_event_hashes.append(event.event_hash)
        if len({item.priority_sequence for item in bindings.values()}) != len(bindings):
            raise PaperMarketSessionError(
                PaperMarketSessionErrorCode.PAPER_ORDERBOOK_PRIORITY_CONFLICT
            )
        order_by_id = {order.venue_order_id: order for order in venue_snapshot.orders}
        entries: list[PaperOrderBookEntry] = []
        if market_session.status is not PaperMarketSessionStatus.CLOSED:
            for venue_order_id, binding in bindings.items():
                order = order_by_id.get(venue_order_id)
                if order is None:
                    raise PaperMarketSessionError(
                        PaperMarketSessionErrorCode.PAPER_ORDERBOOK_INTEGRITY_FAILURE
                    )
                if (
                    order.session_id != market_session.venue_session_id
                    or order.symbol != market_session.symbol
                ):
                    raise PaperMarketSessionError(
                        PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_AUTHORITY_MISMATCH
                    )
                if order.status not in _ACTIVE_VENUE_ORDER_STATUSES:
                    continue
                remaining = order.quantity - order.filled_quantity
                if remaining <= 0:
                    continue
                entries.append(
                    PaperOrderBookEntry(
                        venue_order_id=order.venue_order_id,
                        client_order_id=order.client_order_id,
                        market_session_id=market_session.market_session_id,
                        side=order.side,
                        order_type=order.order_type,
                        limit_price=order.limit_price,
                        accepted_at=binding.accepted_at,
                        priority_sequence=binding.priority_sequence,
                        time_in_force=binding.time_in_force,
                        remaining_quantity=remaining,
                        current_order_hash=order.order_hash,
                        binding_hash=binding.binding_hash,
                    )
                )
        markets = tuple(
            sorted(
                (item for item in entries if item.order_type is OrderType.MARKET),
                key=lambda item: item.priority_key,
            )
        )
        buys = tuple(
            sorted(
                (
                    item
                    for item in entries
                    if item.order_type is OrderType.LIMIT and item.side is Side.BUY
                ),
                key=lambda item: item.priority_key,
            )
        )
        sells = tuple(
            sorted(
                (
                    item
                    for item in entries
                    if item.order_type is OrderType.LIMIT and item.side is Side.SELL
                ),
                key=lambda item: item.priority_key,
            )
        )
        return _finish(
            cls,
            {
                "market_session_id": market_session.market_session_id,
                "market_session_hash": market_session.session_hash,
                "lifecycle_policy_hash": market_session.lifecycle_policy_hash,
                "symbol": market_session.symbol,
                "exchange": market_session.exchange,
                "market_orders": markets,
                "buy_orders": buys,
                "sell_orders": sells,
                "source_event_hashes": tuple(binding_event_hashes),
            },
            "orderbook",
            BOOK_NS,
        )

    @property
    def ordered_candidates(self) -> tuple[PaperOrderBookEntry, ...]:
        return (*self.market_orders, *self.buy_orders, *self.sell_orders)

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "orderbook", BOOK_NS)
        return self


_ACTIVE_VENUE_ORDER_STATUSES = {
    DurablePaperVenueOrderStatus.ACCEPTED,
    DurablePaperVenueOrderStatus.OPEN,
    DurablePaperVenueOrderStatus.PARTIALLY_FILLED,
}


class PaperMatchingEvaluation(DomainModel):
    evaluation_id: UUID
    market_session_id: UUID
    market_session_hash: Sha256Hex
    context_id: UUID
    context_hash: Sha256Hex
    context_sequence: int
    orderbook_snapshot_hash: Sha256Hex
    ordered_candidate_ids: tuple[NonEmptyStr, ...]
    model_set_hash: Sha256Hex
    evaluation_sequence: int
    evaluated_at: UtcDateTime
    internal_cross_matching_supported: Literal[False]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        market_session: PaperMarketSession,
        context: PaperMarketContextV2,
        orderbook: PaperOrderBook,
        model_set_hash: str,
        evaluation_sequence: int,
        evaluated_at: datetime,
    ) -> PaperMatchingEvaluation:
        if evaluation_sequence <= 0:
            raise PaperMarketSessionError(
                PaperMarketSessionErrorCode.PAPER_MATCHING_EVALUATION_CONFLICT
            )
        validate_matching_context(
            market_session=market_session,
            context=context,
            evaluated_at=evaluated_at,
        )
        if orderbook.market_session_id != market_session.market_session_id:
            raise PaperMarketSessionError(
                PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_AUTHORITY_MISMATCH
            )
        return _finish(
            cls,
            {
                "market_session_id": market_session.market_session_id,
                "market_session_hash": market_session.session_hash,
                "context_id": context.context_id,
                "context_hash": context.context_hash,
                "context_sequence": context.sequence,
                "orderbook_snapshot_hash": orderbook.orderbook_hash,
                "ordered_candidate_ids": tuple(
                    item.venue_order_id for item in orderbook.ordered_candidates
                ),
                "model_set_hash": model_set_hash,
                "evaluation_sequence": evaluation_sequence,
                "evaluated_at": evaluated_at,
                "internal_cross_matching_supported": False,
            },
            "evaluation",
            EVALUATION_NS,
        )

    def event_payload(self) -> dict[str, object]:
        return self.model_dump(mode="json")

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "evaluation", EVALUATION_NS)
        return self


class PaperMarketSessionSnapshot(DomainModel):
    session: PaperMarketSession
    events: tuple[PaperMarketSessionEvent, ...]


class PaperMarketSessionReplay(DomainModel):
    replay_id: UUID
    market_session_id: UUID
    status: PaperMarketSessionStatus
    status_sequence: int
    event_hashes: tuple[Sha256Hex, ...]
    bound_order_ids: tuple[NonEmptyStr, ...]
    evaluated_context_ids: tuple[UUID, ...]
    replay_hash: Sha256Hex

    @classmethod
    def replay(
        cls,
        *,
        initial_status: PaperMarketSessionStatus,
        market_session_id: UUID,
        events: tuple[PaperMarketSessionEvent, ...],
    ) -> PaperMarketSessionReplay:
        _validate_event_sequence(events, market_session_id)
        status = initial_status
        status_sequence = 1
        bound: list[str] = []
        contexts: list[UUID] = []
        for index, event in enumerate(events):
            if (
                index == 0
                and event.event_type is PaperMarketSessionEventType.SESSION_CREATED
            ):
                if (
                    event.previous_status is not initial_status
                    or event.new_status is not initial_status
                ):
                    raise PaperMarketSessionError(
                        PaperMarketSessionErrorCode.PAPER_ORDERBOOK_REPLAY_DIVERGENCE
                    )
                continue
            if event.event_type is PaperMarketSessionEventType.SESSION_TRANSITIONED:
                if (
                    event.previous_status is not status
                    or event.new_status not in LEGAL_MARKET_SESSION_TRANSITIONS[status]
                ):
                    raise PaperMarketSessionError(
                        PaperMarketSessionErrorCode.PAPER_ORDERBOOK_REPLAY_DIVERGENCE
                    )
                status = event.new_status
                status_sequence += 1
            elif event.previous_status is not status or event.new_status is not status:
                raise PaperMarketSessionError(
                    PaperMarketSessionErrorCode.PAPER_ORDERBOOK_REPLAY_DIVERGENCE
                )
            if event.event_type is PaperMarketSessionEventType.ORDER_BOUND:
                bound.append(str(event.payload["venue_order_id"]))
            if event.event_type is PaperMarketSessionEventType.MATCHING_EVALUATED:
                contexts.append(UUID(str(event.payload["context_id"])))
        return _finish(
            cls,
            {
                "market_session_id": market_session_id,
                "status": status,
                "status_sequence": status_sequence,
                "event_hashes": tuple(event.event_hash for event in events),
                "bound_order_ids": tuple(bound),
                "evaluated_context_ids": tuple(contexts),
            },
            "replay",
            REPLAY_NS,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "replay", REPLAY_NS)
        return self


class PaperOrderBookIntegrityChecker:
    def validate(
        self,
        *,
        market_session: PaperMarketSession,
        venue_snapshot: PaperVenueSnapshot,
        events: tuple[PaperMarketSessionEvent, ...],
    ) -> PaperOrderBook:
        book = PaperOrderBook.project(
            market_session=market_session,
            venue_snapshot=venue_snapshot,
            events=events,
        )
        entries = book.ordered_candidates
        if len({entry.venue_order_id for entry in entries}) != len(entries) or len(
            {entry.client_order_id for entry in entries}
        ) != len(entries):
            raise PaperMarketSessionError(
                PaperMarketSessionErrorCode.PAPER_ORDERBOOK_INTEGRITY_FAILURE
            )
        if any(entry.remaining_quantity <= 0 for entry in entries):
            raise PaperMarketSessionError(
                PaperMarketSessionErrorCode.PAPER_ORDERBOOK_INTEGRITY_FAILURE
            )
        groups = (book.market_orders, book.buy_orders, book.sell_orders)
        if any(
            tuple(sorted(group, key=lambda item: item.priority_key)) != group
            for group in groups
        ):
            raise PaperMarketSessionError(
                PaperMarketSessionErrorCode.PAPER_ORDERBOOK_PRIORITY_CONFLICT
            )
        return book


class PaperMarketSessionIntegrityChecker:
    def validate(
        self,
        *,
        market_session: PaperMarketSession,
        events: tuple[PaperMarketSessionEvent, ...],
    ) -> PaperMarketSessionReplay:
        replay = PaperMarketSessionReplay.replay(
            initial_status=PaperMarketSessionStatus.PRE_OPEN,
            market_session_id=market_session.market_session_id,
            events=events,
        )
        if (
            replay.status is not market_session.status
            or replay.status_sequence != market_session.status_sequence
        ):
            raise PaperMarketSessionError(
                PaperMarketSessionErrorCode.PAPER_ORDERBOOK_REPLAY_DIVERGENCE
            )
        return replay

    def validate_close_completeness(
        self,
        *,
        market_session: PaperMarketSession,
        events: tuple[PaperMarketSessionEvent, ...],
        venue_snapshot: PaperVenueSnapshot,
    ) -> None:
        if market_session.status is not PaperMarketSessionStatus.CLOSED:
            return
        bindings = {
            str(event.payload["venue_order_id"])
            for event in events
            if event.event_type is PaperMarketSessionEventType.ORDER_BOUND
        }
        actions = {
            str(event.payload["venue_order_id"])
            for event in events
            if event.event_type
            in {
                PaperMarketSessionEventType.ORDER_EXPIRED,
                PaperMarketSessionEventType.GTC_CARRY_FORWARD_PENDING,
            }
        }
        order_by_id = {order.venue_order_id: order for order in venue_snapshot.orders}
        for venue_order_id in bindings:
            order = order_by_id.get(venue_order_id)
            if order is None:
                raise PaperMarketSessionError(
                    PaperMarketSessionErrorCode.PAPER_ORDERBOOK_INTEGRITY_FAILURE
                )
            unresolved = order.status in _ACTIVE_VENUE_ORDER_STATUSES
            expired_without_event = (
                order.status is DurablePaperVenueOrderStatus.EXPIRED
                and venue_order_id not in actions
            )
            if (unresolved and venue_order_id not in actions) or expired_without_event:
                raise PaperMarketSessionError(
                    PaperMarketSessionErrorCode.PAPER_ORDERBOOK_INTEGRITY_FAILURE
                )


def validate_matching_context(
    *,
    market_session: PaperMarketSession,
    context: PaperMarketContextV2,
    evaluated_at: datetime,
) -> None:
    if market_session.status is not PaperMarketSessionStatus.OPEN:
        raise PaperMarketSessionError(
            PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_NOT_OPEN
        )
    if (
        context.market_state is not PaperMarketState.OPEN
        or context.instrument_id != market_session.instrument_id
        or context.symbol != market_session.symbol
        or context.exchange != market_session.exchange
        or context.authority_hash != market_session.market_authority_hash
    ):
        raise PaperMarketSessionError(
            PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_CONTEXT_CONFLICT
        )
    if context.market_timestamp > evaluated_at:
        raise PaperMarketSessionError(
            PaperMarketSessionErrorCode.PAPER_MATCHING_CONTEXT_CONFLICT
        )


def _validate_event_sequence(
    events: tuple[PaperMarketSessionEvent, ...], market_session_id: UUID
) -> None:
    if tuple(event.sequence for event in events) != tuple(
        range(1, len(events) + 1)
    ) or any(event.market_session_id != market_session_id for event in events):
        raise PaperMarketSessionError(
            PaperMarketSessionErrorCode.PAPER_MARKET_SESSION_EVENT_SEQUENCE_INVALID
        )


def _session_finish(
    values: dict[str, object], market_session_id: UUID
) -> PaperMarketSession:
    provisional = cast(Any, PaperMarketSession).model_construct(
        **values, market_session_id=market_session_id, session_hash="0" * 64
    )
    material = provisional.model_dump(mode="json", exclude={"session_hash"})
    return PaperMarketSession.model_validate(
        {**material, "session_hash": portfolio_semantic_hash(material)}
    )


def _finish(
    model: type[_Hashed],
    values: dict[str, object],
    prefix: str,
    namespace: UUID,
) -> _Hashed:
    identity = f"{prefix}_id"
    digest = f"{prefix}_hash"
    provisional = cast(Any, model).model_construct(
        **{**values, identity: UUID(int=0), digest: "0" * 64}
    )
    value_hash = portfolio_semantic_hash(
        cast(DomainModel, provisional).model_dump(
            mode="json", exclude={identity, digest}
        )
    )
    return model.model_validate(
        {**values, identity: uuid5(namespace, value_hash), digest: value_hash}
    )


def _check(value: DomainModel, prefix: str, namespace: UUID) -> None:
    identity = f"{prefix}_id"
    digest = f"{prefix}_hash"
    expected = portfolio_semantic_hash(
        value.model_dump(mode="json", exclude={identity, digest})
    )
    if getattr(value, digest) != expected or getattr(value, identity) != uuid5(
        namespace, expected
    ):
        raise ValueError(f"{prefix} identity differs")
