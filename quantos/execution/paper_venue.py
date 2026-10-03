"""Durable simulated paper-venue domain, recovery, and reconciliation contracts."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.enums import OrderStatus, OrderType, Side
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import (
    NonEmptyStr,
    NonNegativeDecimal,
    PositiveDecimal,
    UtcDateTime,
)
from quantos.execution.broker_fill import BrokerFillEvent
from quantos.execution.broker_submission import BrokerSubmissionRequest
from quantos.execution.paper_execution_models import PaperFillEconomicProvenance
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.execution_handoff import ExecutionEnvironment

SESSION_NS = UUID("32ed29f8-26b3-5ca1-85de-285aabff7b2b")
FILL_NS = UUID("19e1ce09-3e06-56a5-9c8c-29d48c5c401d")
EVENT_NS = UUID("54a24933-b697-592b-b5e2-f1559a7c30c1")
RECONCILIATION_NS = UUID("e3a6b15a-4504-5ab5-9fb8-42ba98d5b15a")
REPLAY_NS = UUID("35606cd6-f316-516c-8435-0afcab3e12fb")
PLAN_NS = UUID("c2ab4843-0e35-5aec-a8b8-82021960f1ad")
READINESS_NS = UUID("f6a194e0-647d-5584-9f6a-45f9ca53283f")
AUDIT_NS = UUID("3f0a44fe-b230-5141-98a1-440d3982041e")

_Hashed = TypeVar("_Hashed", bound=DomainModel)


class PaperVenueSessionStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    RECOVERY_REQUIRED = "recovery_required"
    FAILED = "failed"


class DurablePaperVenueOrderStatus(StrEnum):
    ACCEPTED = "accepted"
    OPEN = "open"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    REJECTED = "rejected"


class PaperVenueEventType(StrEnum):
    SESSION_OPENED = "session_opened"
    ORDER_ACCEPTED = "order_accepted"
    ORDER_REJECTED = "order_rejected"
    FILL_CREATED = "fill_created"
    ORDER_PARTIALLY_FILLED = "order_partially_filled"
    ORDER_FILLED = "order_filled"
    CANCEL_ACCEPTED = "cancel_accepted"
    CANCEL_REJECTED = "cancel_rejected"
    ORDER_EXPIRED = "order_expired"
    SESSION_CLOSED = "session_closed"
    RECOVERY_MARKED = "recovery_marked"


class PaperVenueReconciliationOutcome(StrEnum):
    CONSISTENT = "consistent"
    LOCAL_SUBMISSION_MISSING = "local_submission_missing"
    LOCAL_BEHIND_VENUE = "local_behind_venue"
    VENUE_BEHIND_LOCAL = "venue_behind_local"
    MISSING_LOCAL_FILL = "missing_local_fill"
    MISSING_VENUE_FILL = "missing_venue_fill"
    ORDER_STATE_DIVERGENCE = "order_state_divergence"
    SESSION_AUTHORITY_MISMATCH = "session_authority_mismatch"
    RECOVERY_REQUIRED = "recovery_required"


class PaperVenueReadinessState(StrEnum):
    READY_FOR_ENGINEERING_SIMULATION = "ready_for_engineering_simulation"
    RECOVERY_REQUIRED = "recovery_required"
    DEGRADED = "degraded"
    BLOCKED = "blocked"


class PaperVenueErrorCode(StrEnum):
    PAPER_VENUE_SESSION_AUTHORITY_MISMATCH = "PAPER_VENUE_SESSION_AUTHORITY_MISMATCH"
    PAPER_VENUE_SESSION_NOT_OPEN = "PAPER_VENUE_SESSION_NOT_OPEN"
    PAPER_VENUE_SESSION_CLOSE_BLOCKED = "PAPER_VENUE_SESSION_CLOSE_BLOCKED"
    PAPER_VENUE_ORDER_IDENTITY_CONFLICT = "PAPER_VENUE_ORDER_IDENTITY_CONFLICT"
    PAPER_VENUE_ORDER_NOT_FOUND = "PAPER_VENUE_ORDER_NOT_FOUND"
    PAPER_VENUE_FILL_IDENTITY_CONFLICT = "PAPER_VENUE_FILL_IDENTITY_CONFLICT"
    PAPER_VENUE_FILL_QUANTITY_INVALID = "PAPER_VENUE_FILL_QUANTITY_INVALID"
    PAPER_VENUE_EVENT_SEQUENCE_INVALID = "PAPER_VENUE_EVENT_SEQUENCE_INVALID"
    PAPER_VENUE_REPLAY_DIVERGENCE = "PAPER_VENUE_REPLAY_DIVERGENCE"
    PAPER_VENUE_INTEGRITY_FAILURE = "PAPER_VENUE_INTEGRITY_FAILURE"
    PAPER_VENUE_PERSISTENCE_FAILURE = "PAPER_VENUE_PERSISTENCE_FAILURE"
    PAPER_VENUE_ACTION_FORBIDDEN = "PAPER_VENUE_ACTION_FORBIDDEN"


class PaperVenueError(RuntimeError):
    def __init__(self, code: PaperVenueErrorCode) -> None:
        self.code = code
        super().__init__(code.value)


class PaperVenueSession(DomainModel):
    session_id: UUID
    venue_identity_hash: Sha256Hex
    paper_account_hash: Sha256Hex
    execution_policy_hash: Sha256Hex
    execution_model_set_hash: Sha256Hex
    market_data_authority_hash: Sha256Hex
    randomness_policy_hash: Sha256Hex
    scenario_authority: NonEmptyStr
    opened_at: UtcDateTime
    closed_at: UtcDateTime | None
    status: PaperVenueSessionStatus
    environment: Literal[ExecutionEnvironment.SIMULATION]
    authority: Literal["ENGINEERING_SIMULATION_ONLY"]
    session_hash: Sha256Hex

    @classmethod
    def open(
        cls,
        *,
        venue_identity_hash: str,
        paper_account_hash: str,
        execution_policy_hash: str,
        execution_model_set_hash: str,
        market_data_authority_hash: str,
        randomness_policy_hash: str,
        scenario_authority: str,
        opened_at: datetime,
    ) -> PaperVenueSession:
        values: dict[str, object] = {
            "venue_identity_hash": venue_identity_hash,
            "paper_account_hash": paper_account_hash,
            "execution_policy_hash": execution_policy_hash,
            "execution_model_set_hash": execution_model_set_hash,
            "market_data_authority_hash": market_data_authority_hash,
            "randomness_policy_hash": randomness_policy_hash,
            "scenario_authority": scenario_authority,
            "opened_at": opened_at,
            "closed_at": None,
            "status": PaperVenueSessionStatus.OPEN,
            "environment": ExecutionEnvironment.SIMULATION,
            "authority": "ENGINEERING_SIMULATION_ONLY",
        }
        provisional = cast(Any, cls).model_construct(
            **values, session_id=UUID(int=0), session_hash="0" * 64
        )
        payload = provisional.model_dump(mode="json")
        identity = portfolio_semantic_hash(
            {key: payload[key] for key in _SESSION_IDENTITY_FIELDS}
        )
        return _session_finish(values, uuid5(SESSION_NS, identity))

    def close(self, *, closed_at: datetime) -> PaperVenueSession:
        if self.status is not PaperVenueSessionStatus.OPEN:
            raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_SESSION_NOT_OPEN)
        return _session_finish(
            {
                **self.model_dump(exclude={"session_id", "session_hash"}),
                "status": PaperVenueSessionStatus.CLOSED,
                "closed_at": closed_at,
            },
            self.session_id,
        )

    def mark_recovery_required(self) -> PaperVenueSession:
        if self.status is PaperVenueSessionStatus.CLOSED:
            raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_ACTION_FORBIDDEN)
        return _session_finish(
            {
                **self.model_dump(exclude={"session_id", "session_hash"}),
                "status": PaperVenueSessionStatus.RECOVERY_REQUIRED,
            },
            self.session_id,
        )

    @model_validator(mode="after")
    def validate_session(self) -> Self:
        payload = self.model_dump(mode="json")
        identity = portfolio_semantic_hash(
            {key: payload[key] for key in _SESSION_IDENTITY_FIELDS}
        )
        if self.session_id != uuid5(SESSION_NS, identity):
            raise ValueError("paper venue session identity differs")
        if (self.status is PaperVenueSessionStatus.CLOSED) != (
            self.closed_at is not None
        ):
            raise ValueError("paper venue session close semantics differ")
        expected = portfolio_semantic_hash(
            self.model_dump(mode="json", exclude={"session_hash"})
        )
        if self.session_hash != expected:
            raise ValueError("paper venue session hash differs")
        return self


_SESSION_IDENTITY_FIELDS = (
    "venue_identity_hash",
    "paper_account_hash",
    "execution_policy_hash",
    "execution_model_set_hash",
    "market_data_authority_hash",
    "randomness_policy_hash",
    "scenario_authority",
    "opened_at",
    "environment",
    "authority",
)


class PaperVenueOrder(DomainModel):
    venue_order_id: NonEmptyStr
    session_id: UUID
    client_order_id: NonEmptyStr
    local_order_id: UUID
    request_hash: Sha256Hex
    symbol: NonEmptyStr
    side: Side
    order_type: OrderType
    quantity: PositiveDecimal
    limit_price: PositiveDecimal | None
    status: DurablePaperVenueOrderStatus
    accepted_at: UtcDateTime
    cancelled_at: UtcDateTime | None
    expired_at: UtcDateTime | None = None
    filled_quantity: NonNegativeDecimal
    order_hash: Sha256Hex

    @classmethod
    def accepted(
        cls,
        *,
        session: PaperVenueSession,
        request: BrokerSubmissionRequest,
        venue_order_id: str,
        accepted_at: datetime,
    ) -> PaperVenueOrder:
        if session.status is not PaperVenueSessionStatus.OPEN:
            raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_SESSION_NOT_OPEN)
        return _order_finish(
            {
                "venue_order_id": venue_order_id,
                "session_id": session.session_id,
                "client_order_id": request.client_order_id,
                "local_order_id": request.order_id,
                "request_hash": request.request_hash,
                "symbol": request.symbol,
                "side": request.side,
                "order_type": request.order_type,
                "quantity": request.quantity,
                "limit_price": request.limit_price,
                "status": DurablePaperVenueOrderStatus.OPEN,
                "accepted_at": accepted_at,
                "cancelled_at": None,
                "expired_at": None,
                "filled_quantity": Decimal("0"),
            }
        )

    def apply_fill(self, quantity: Decimal) -> PaperVenueOrder:
        if self.status not in {
            DurablePaperVenueOrderStatus.OPEN,
            DurablePaperVenueOrderStatus.PARTIALLY_FILLED,
        }:
            raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_ACTION_FORBIDDEN)
        cumulative = self.filled_quantity + quantity
        if quantity <= 0 or cumulative > self.quantity:
            raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_FILL_QUANTITY_INVALID)
        status = (
            DurablePaperVenueOrderStatus.FILLED
            if cumulative == self.quantity
            else DurablePaperVenueOrderStatus.PARTIALLY_FILLED
        )
        return _order_finish(
            {
                **self.model_dump(exclude={"order_hash"}),
                "filled_quantity": cumulative,
                "status": status,
            }
        )

    def cancel(self, *, cancelled_at: datetime) -> PaperVenueOrder:
        if self.status not in {
            DurablePaperVenueOrderStatus.OPEN,
            DurablePaperVenueOrderStatus.PARTIALLY_FILLED,
        }:
            raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_ACTION_FORBIDDEN)
        return _order_finish(
            {
                **self.model_dump(exclude={"order_hash"}),
                "status": DurablePaperVenueOrderStatus.CANCELLED,
                "cancelled_at": cancelled_at,
            }
        )

    def expire(self, *, expired_at: datetime) -> PaperVenueOrder:
        if self.status not in {
            DurablePaperVenueOrderStatus.OPEN,
            DurablePaperVenueOrderStatus.PARTIALLY_FILLED,
        }:
            raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_ACTION_FORBIDDEN)
        return _order_finish(
            {
                **self.model_dump(exclude={"order_hash"}),
                "status": DurablePaperVenueOrderStatus.EXPIRED,
                "expired_at": expired_at,
                "cancelled_at": None,
            }
        )

    @model_validator(mode="after")
    def validate_order(self) -> Self:
        if (self.order_type is OrderType.LIMIT) != (self.limit_price is not None):
            raise ValueError("paper venue limit semantics differ")
        if self.filled_quantity > self.quantity:
            raise ValueError("paper venue fill exceeds quantity")
        if (self.status is DurablePaperVenueOrderStatus.CANCELLED) != (
            self.cancelled_at is not None
        ):
            raise ValueError("paper venue cancel semantics differ")
        if (self.status is DurablePaperVenueOrderStatus.EXPIRED) != (
            self.expired_at is not None
        ):
            raise ValueError("paper venue expiry semantics differ")
        expected = portfolio_semantic_hash(
            self.model_dump(mode="json", exclude={"order_hash"})
        )
        if self.order_hash != expected:
            raise ValueError("paper venue order hash differs")
        return self


class PaperVenueFill(DomainModel):
    paper_fill_id: UUID
    broker_fill_id: NonEmptyStr
    session_id: UUID
    venue_order_id: NonEmptyStr
    sequence: int
    fill_quantity: PositiveDecimal
    fill_price: PositiveDecimal
    commission: NonNegativeDecimal
    execution_timestamp: UtcDateTime
    market_context_hash: Sha256Hex
    model_provenance_hash: Sha256Hex
    broker_fill_event_hash: Sha256Hex
    fill_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        session: PaperVenueSession,
        order: PaperVenueOrder,
        fill: BrokerFillEvent,
        provenance: PaperFillEconomicProvenance,
    ) -> PaperVenueFill:
        if (
            fill.broker_order_id != order.venue_order_id
            or fill.client_order_id != order.client_order_id
            or fill.order_id != order.local_order_id
            or fill.broker_sequence is None
        ):
            raise PaperVenueError(
                PaperVenueErrorCode.PAPER_VENUE_FILL_IDENTITY_CONFLICT
            )
        identity_hash = portfolio_semantic_hash(
            {
                "session_id": str(session.session_id),
                "venue_order_id": order.venue_order_id,
                "broker_fill_id": fill.broker_fill_id,
            }
        )
        return _finish(
            cls,
            {
                "broker_fill_id": fill.broker_fill_id,
                "session_id": session.session_id,
                "venue_order_id": order.venue_order_id,
                "sequence": fill.broker_sequence,
                "fill_quantity": fill.fill_quantity,
                "fill_price": fill.fill_price,
                "commission": fill.commission,
                "execution_timestamp": fill.fill_timestamp,
                "market_context_hash": provenance.market_context_hash,
                "model_provenance_hash": provenance.provenance_hash,
                "broker_fill_event_hash": fill.event_hash,
            },
            "fill",
            FILL_NS,
            identity_hash=identity_hash,
            id_field="paper_fill_id",
        )

    @model_validator(mode="after")
    def validate_fill(self) -> Self:
        if self.sequence <= 0:
            raise ValueError("paper venue fill sequence must be positive")
        _check(self, "fill", FILL_NS, id_field="paper_fill_id")
        return self


class PaperVenueEvent(DomainModel):
    event_id: UUID
    session_id: UUID
    venue_order_id: NonEmptyStr | None
    sequence: int
    event_type: PaperVenueEventType
    before_status: NonEmptyStr | None
    after_status: NonEmptyStr
    payload: dict[str, object]
    payload_hash: Sha256Hex
    effective_timestamp: UtcDateTime
    event_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        session_id: UUID,
        venue_order_id: str | None,
        sequence: int,
        event_type: PaperVenueEventType,
        before_status: str | None,
        after_status: str,
        payload: dict[str, object],
        effective_timestamp: datetime,
    ) -> PaperVenueEvent:
        if sequence <= 0:
            raise PaperVenueError(
                PaperVenueErrorCode.PAPER_VENUE_EVENT_SEQUENCE_INVALID
            )
        return _finish(
            cls,
            {
                "session_id": session_id,
                "venue_order_id": venue_order_id,
                "sequence": sequence,
                "event_type": event_type,
                "before_status": before_status,
                "after_status": after_status,
                "payload": payload,
                "payload_hash": portfolio_semantic_hash(payload),
                "effective_timestamp": effective_timestamp,
            },
            "event",
            EVENT_NS,
        )

    @model_validator(mode="after")
    def validate_event(self) -> Self:
        if self.sequence <= 0 or self.payload_hash != portfolio_semantic_hash(
            self.payload
        ):
            raise ValueError("paper venue event payload or sequence differs")
        _check(self, "event", EVENT_NS)
        return self


class PaperVenueSnapshot(DomainModel):
    session: PaperVenueSession
    orders: tuple[PaperVenueOrder, ...]
    fills: tuple[PaperVenueFill, ...]
    events: tuple[PaperVenueEvent, ...]


class PaperVenueLocalFacts(DomainModel):
    session_id: UUID
    submitted_client_order_ids: tuple[NonEmptyStr, ...]
    local_order_statuses: dict[str, OrderStatus]
    broker_fill_ids: tuple[NonEmptyStr, ...]
    trade_broker_fill_ids: tuple[NonEmptyStr, ...]


class PaperVenueReconciliation(DomainModel):
    reconciliation_id: UUID
    session_id: UUID
    outcome: PaperVenueReconciliationOutcome
    issue_codes: tuple[NonEmptyStr, ...]
    reemittable_broker_fill_ids: tuple[NonEmptyStr, ...]
    manual_review_required: bool
    reconciliation_hash: Sha256Hex

    @classmethod
    def compare(
        cls,
        snapshot: PaperVenueSnapshot,
        local: PaperVenueLocalFacts,
    ) -> PaperVenueReconciliation:
        if local.session_id != snapshot.session.session_id:
            return cls._create(
                snapshot.session.session_id,
                PaperVenueReconciliationOutcome.SESSION_AUTHORITY_MISMATCH,
                ("SESSION_AUTHORITY_MISMATCH",),
                (),
                True,
            )
        venue_clients = {order.client_order_id for order in snapshot.orders}
        local_clients = set(local.submitted_client_order_ids)
        venue_fills = {fill.broker_fill_id for fill in snapshot.fills}
        local_fills = set(local.broker_fill_ids)
        trade_fills = set(local.trade_broker_fill_ids)
        issues: list[str] = []
        reemit: tuple[str, ...] = ()
        outcome = PaperVenueReconciliationOutcome.CONSISTENT
        manual = False
        if venue_clients - local_clients:
            outcome = PaperVenueReconciliationOutcome.LOCAL_SUBMISSION_MISSING
            issues.append("LOCAL_SUBMISSION_MISSING")
        if venue_fills - local_fills:
            outcome = PaperVenueReconciliationOutcome.MISSING_LOCAL_FILL
            issues.append("MISSING_LOCAL_FILL")
            reemit = tuple(sorted(venue_fills - local_fills))
        if (local_fills | trade_fills) - venue_fills:
            outcome = PaperVenueReconciliationOutcome.MISSING_VENUE_FILL
            issues.append("MISSING_VENUE_FILL")
            manual = True
        for order in snapshot.orders:
            local_status = local.local_order_statuses.get(str(order.local_order_id))
            if local_status is None:
                continue
            venue_terminal = order.status in {
                DurablePaperVenueOrderStatus.FILLED,
                DurablePaperVenueOrderStatus.CANCELLED,
                DurablePaperVenueOrderStatus.EXPIRED,
            }
            local_terminal = local_status in {
                OrderStatus.FILLED,
                OrderStatus.CANCELLED,
            }
            if local_terminal and not venue_terminal:
                outcome = PaperVenueReconciliationOutcome.VENUE_BEHIND_LOCAL
                issues.append("VENUE_BEHIND_LOCAL")
                manual = True
            elif venue_terminal and not local_terminal:
                outcome = PaperVenueReconciliationOutcome.LOCAL_BEHIND_VENUE
                issues.append("LOCAL_BEHIND_VENUE")
        return cls._create(
            snapshot.session.session_id,
            outcome,
            tuple(dict.fromkeys(issues)),
            reemit,
            manual,
        )

    @classmethod
    def _create(
        cls,
        session_id: UUID,
        outcome: PaperVenueReconciliationOutcome,
        issues: tuple[str, ...],
        reemit: tuple[str, ...],
        manual: bool,
    ) -> PaperVenueReconciliation:
        return _finish(
            cls,
            {
                "session_id": session_id,
                "outcome": outcome,
                "issue_codes": issues,
                "reemittable_broker_fill_ids": reemit,
                "manual_review_required": manual,
            },
            "reconciliation",
            RECONCILIATION_NS,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "reconciliation", RECONCILIATION_NS)
        return self


class PaperVenueReplayResult(DomainModel):
    replay_id: UUID
    session_id: UUID
    session_status: PaperVenueSessionStatus
    order_statuses: dict[str, DurablePaperVenueOrderStatus]
    filled_quantities: dict[str, NonNegativeDecimal]
    event_hashes: tuple[Sha256Hex, ...]
    replay_hash: Sha256Hex

    @classmethod
    def replay(cls, snapshot: PaperVenueSnapshot) -> PaperVenueReplayResult:
        expected = tuple(range(1, len(snapshot.events) + 1))
        sequences = tuple(event.sequence for event in snapshot.events)
        if sequences != expected:
            raise PaperVenueError(
                PaperVenueErrorCode.PAPER_VENUE_EVENT_SEQUENCE_INVALID
            )
        statuses: dict[str, DurablePaperVenueOrderStatus] = {}
        quantities: dict[str, Decimal] = {}
        session_status = PaperVenueSessionStatus.OPEN
        for event in snapshot.events:
            if event.event_type is PaperVenueEventType.SESSION_CLOSED:
                session_status = PaperVenueSessionStatus.CLOSED
            elif event.event_type is PaperVenueEventType.RECOVERY_MARKED:
                session_status = PaperVenueSessionStatus.RECOVERY_REQUIRED
            if event.venue_order_id is not None:
                statuses[event.venue_order_id] = DurablePaperVenueOrderStatus(
                    event.after_status
                )
                if event.event_type is PaperVenueEventType.FILL_CREATED:
                    quantities[event.venue_order_id] = quantities.get(
                        event.venue_order_id, Decimal("0")
                    ) + Decimal(str(event.payload["fill_quantity"]))
        return _finish(
            cls,
            {
                "session_id": snapshot.session.session_id,
                "session_status": session_status,
                "order_statuses": statuses,
                "filled_quantities": quantities,
                "event_hashes": tuple(event.event_hash for event in snapshot.events),
            },
            "replay",
            REPLAY_NS,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "replay", REPLAY_NS)
        return self


class PaperVenueIntegrityChecker:
    def validate(self, snapshot: PaperVenueSnapshot) -> PaperVenueReplayResult:
        if any(
            order.session_id != snapshot.session.session_id for order in snapshot.orders
        ):
            raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_INTEGRITY_FAILURE)
        order_by_id = {order.venue_order_id: order for order in snapshot.orders}
        if len(order_by_id) != len(snapshot.orders) or len(
            {order.client_order_id for order in snapshot.orders}
        ) != len(snapshot.orders):
            raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_INTEGRITY_FAILURE)
        fills_by_order: dict[str, Decimal] = {}
        for fill in snapshot.fills:
            if (
                fill.session_id != snapshot.session.session_id
                or fill.venue_order_id not in order_by_id
            ):
                raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_INTEGRITY_FAILURE)
            fills_by_order[fill.venue_order_id] = (
                fills_by_order.get(fill.venue_order_id, Decimal("0"))
                + fill.fill_quantity
            )
        if any(
            order.filled_quantity
            != fills_by_order.get(order.venue_order_id, Decimal("0"))
            for order in snapshot.orders
        ):
            raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_REPLAY_DIVERGENCE)
        replay = PaperVenueReplayResult.replay(snapshot)
        if replay.session_status is not snapshot.session.status or any(
            replay.order_statuses.get(order.venue_order_id) is not order.status
            or replay.filled_quantities.get(order.venue_order_id, Decimal("0"))
            != order.filled_quantity
            for order in snapshot.orders
        ):
            raise PaperVenueError(PaperVenueErrorCode.PAPER_VENUE_REPLAY_DIVERGENCE)
        return replay


class PaperVenueRecoveryPlan(DomainModel):
    plan_id: UUID
    session_id: UUID
    reconciliation_hash: Sha256Hex
    detected_issues: tuple[NonEmptyStr, ...]
    venue_fact_hashes: tuple[Sha256Hex, ...]
    local_fact_hash: Sha256Hex
    safe_auto_actions: tuple[NonEmptyStr, ...]
    reconciliation_actions: tuple[NonEmptyStr, ...]
    manual_review_required: bool
    forbidden_actions: tuple[NonEmptyStr, ...]
    plan_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        snapshot: PaperVenueSnapshot,
        local: PaperVenueLocalFacts,
        reconciliation: PaperVenueReconciliation,
    ) -> PaperVenueRecoveryPlan:
        safe = ["RELOAD_DURABLE_STATE", "REPLAY_DERIVED_VENUE_SNAPSHOT"]
        actions: list[str] = []
        if reconciliation.reemittable_broker_fill_ids:
            safe.append("REEMIT_EXISTING_STRONG_FILL")
            actions.append("INGEST_EXISTING_FILL_THROUGH_M4")
        if (
            reconciliation.outcome
            is PaperVenueReconciliationOutcome.LOCAL_SUBMISSION_MISSING
        ):
            actions.append("RECONCILE_BY_CLIENT_ORDER_ID_THROUGH_M4")
        return _finish(
            cls,
            {
                "session_id": snapshot.session.session_id,
                "reconciliation_hash": reconciliation.reconciliation_hash,
                "detected_issues": reconciliation.issue_codes,
                "venue_fact_hashes": tuple(
                    [snapshot.session.session_hash]
                    + [order.order_hash for order in snapshot.orders]
                    + [fill.fill_hash for fill in snapshot.fills]
                    + [event.event_hash for event in snapshot.events]
                ),
                "local_fact_hash": portfolio_semantic_hash(
                    local.model_dump(mode="json")
                ),
                "safe_auto_actions": tuple(safe),
                "reconciliation_actions": tuple(actions),
                "manual_review_required": reconciliation.manual_review_required,
                "forbidden_actions": (
                    "FABRICATE_FILL",
                    "RESUBMIT_UNKNOWN_ORDER",
                    "RECANCEL_AMBIGUOUS_ORDER",
                    "REWRITE_VENUE_HISTORY",
                ),
            },
            "plan",
            PLAN_NS,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "plan", PLAN_NS)
        return self


class PaperVenueReadinessEvaluation(DomainModel):
    readiness_id: UUID
    session_id: UUID
    database_available: bool
    session_authority_valid: bool
    repository_healthy: bool
    replay_consistent: bool
    reconciliation_clean: bool
    unresolved_ambiguity: bool
    environment: Literal[ExecutionEnvironment.SIMULATION]
    paper_governance_enabled: Literal[False]
    state: PaperVenueReadinessState
    readiness_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        session: PaperVenueSession,
        database_available: bool,
        repository_healthy: bool,
        replay_consistent: bool,
        reconciliation: PaperVenueReconciliation,
    ) -> PaperVenueReadinessEvaluation:
        clean = reconciliation.outcome is PaperVenueReconciliationOutcome.CONSISTENT
        ready = all(
            (
                database_available,
                repository_healthy,
                replay_consistent,
                clean,
                session.status is PaperVenueSessionStatus.OPEN,
            )
        )
        return _finish(
            cls,
            {
                "session_id": session.session_id,
                "database_available": database_available,
                "session_authority_valid": True,
                "repository_healthy": repository_healthy,
                "replay_consistent": replay_consistent,
                "reconciliation_clean": clean,
                "unresolved_ambiguity": not clean,
                "environment": ExecutionEnvironment.SIMULATION,
                "paper_governance_enabled": False,
                "state": PaperVenueReadinessState.READY_FOR_ENGINEERING_SIMULATION
                if ready
                else PaperVenueReadinessState.RECOVERY_REQUIRED,
            },
            "readiness",
            READINESS_NS,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "readiness", READINESS_NS)
        return self


class PaperVenueSessionAudit(DomainModel):
    audit_id: UUID
    session_hash: Sha256Hex
    order_hashes: tuple[Sha256Hex, ...]
    fill_hashes: tuple[Sha256Hex, ...]
    event_hashes: tuple[Sha256Hex, ...]
    recovery_plan_hash: Sha256Hex | None
    reconciliation_hash: Sha256Hex | None
    audit_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        snapshot: PaperVenueSnapshot,
        *,
        plan: PaperVenueRecoveryPlan | None = None,
        reconciliation: PaperVenueReconciliation | None = None,
    ) -> PaperVenueSessionAudit:
        return _finish(
            cls,
            {
                "session_hash": snapshot.session.session_hash,
                "order_hashes": tuple(order.order_hash for order in snapshot.orders),
                "fill_hashes": tuple(fill.fill_hash for fill in snapshot.fills),
                "event_hashes": tuple(event.event_hash for event in snapshot.events),
                "recovery_plan_hash": None if plan is None else plan.plan_hash,
                "reconciliation_hash": None
                if reconciliation is None
                else reconciliation.reconciliation_hash,
            },
            "audit",
            AUDIT_NS,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "audit", AUDIT_NS)
        return self


def _session_finish(values: dict[str, object], session_id: UUID) -> PaperVenueSession:
    provisional = cast(Any, PaperVenueSession).model_construct(
        **values, session_id=session_id, session_hash="0" * 64
    )
    material = provisional.model_dump(mode="json", exclude={"session_hash"})
    return PaperVenueSession.model_validate(
        {**material, "session_hash": portfolio_semantic_hash(material)}
    )


def _order_finish(values: dict[str, object]) -> PaperVenueOrder:
    provisional = cast(Any, PaperVenueOrder).model_construct(
        **values, order_hash="0" * 64
    )
    material = provisional.model_dump(mode="json", exclude={"order_hash"})
    return PaperVenueOrder.model_validate(
        {**material, "order_hash": portfolio_semantic_hash(material)}
    )


def _finish(
    model: type[_Hashed],
    values: dict[str, object],
    prefix: str,
    namespace: UUID,
    *,
    identity_hash: str | None = None,
    id_field: str | None = None,
) -> _Hashed:
    identity = id_field or f"{prefix}_id"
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
        {
            **values,
            identity: uuid5(namespace, identity_hash or value_hash),
            digest: value_hash,
        }
    )


def _check(
    value: DomainModel,
    prefix: str,
    namespace: UUID,
    *,
    id_field: str | None = None,
) -> None:
    identity = id_field or f"{prefix}_id"
    digest = f"{prefix}_hash"
    expected = portfolio_semantic_hash(
        value.model_dump(mode="json", exclude={identity, digest})
    )
    if getattr(value, digest) != expected:
        raise ValueError(f"{prefix} hash differs")
    if prefix == "fill":
        fill = cast(PaperVenueFill, value)
        identity_hash = portfolio_semantic_hash(
            {
                "session_id": str(fill.session_id),
                "venue_order_id": fill.venue_order_id,
                "broker_fill_id": fill.broker_fill_id,
            }
        )
        if fill.paper_fill_id != uuid5(namespace, identity_hash):
            raise ValueError("fill identity differs")
    elif getattr(value, identity) != uuid5(namespace, expected):
        raise ValueError(f"{prefix} identity differs")
