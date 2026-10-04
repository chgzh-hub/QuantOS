"""Deterministic, engineering-only Paper runtime orchestration contracts."""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import IntEnum, StrEnum
from typing import Any, Literal, Protocol, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import SemanticVersion, Sha256Hex
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.execution_handoff import ExecutionEnvironment

RUNTIME_POLICY_NS = UUID("637c82af-d5aa-56af-9af7-46be769d1c40")
PRIORITY_POLICY_NS = UUID("c05735ee-2b9e-50c1-b290-5d252ed617a6")
RUNTIME_SESSION_NS = UUID("0e18e67d-9fc6-5476-909f-b4aff3d58fd4")
RUNTIME_EVENT_NS = UUID("764152e7-8459-5b1c-a857-d84a38793119")
EVENT_RECORD_NS = UUID("26fe2cd0-211c-5a08-a8f6-26ac11dbc938")
READINESS_NS = UUID("29d38fc4-ab07-5c7a-9e05-aee5383a4cd4")
AUDIT_NS = UUID("667aef9a-6ef0-50e2-af55-722614a157cc")
RUN_SPEC_NS = UUID("92c0a399-1ec7-5bf0-9c01-6ba83ec7cb82")
RUN_RESULT_NS = UUID("a9e919d4-a920-5393-b48e-a02db4bcb21d")
REPLAY_NS = UUID("1fc78007-9093-5538-acb2-c6fdc4def1b0")

_Hashed = TypeVar("_Hashed", bound=DomainModel)

_RUNTIME_SESSION_IDENTITY_FIELDS = (
    "venue_session_id",
    "market_session_ids",
    "paper_account_hash",
    "execution_policy_hash",
    "execution_model_set_hash",
    "market_data_authority_hash",
    "runtime_clock_authority",
    "runtime_policy_hash",
    "created_at",
    "environment",
    "authority",
)


class PaperRuntimeStatus(StrEnum):
    CREATED = "created"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPING = "stopping"
    STOPPED = "stopped"
    RECOVERY_REQUIRED = "recovery_required"
    FAILED = "failed"


class PaperRuntimeEventType(StrEnum):
    RUNTIME_STARTED = "runtime_started"
    MARKET_SESSION_TRANSITION = "market_session_transition"
    MARKET_CONTEXT_RECEIVED = "market_context_received"
    ORDER_AVAILABLE_FOR_SUBMISSION = "order_available_for_submission"
    MATCHING_EVALUATION_REQUESTED = "matching_evaluation_requested"
    VENUE_FILL_AVAILABLE = "venue_fill_available"
    CANCEL_REQUESTED = "cancel_requested"
    RECONCILIATION_REQUESTED = "reconciliation_requested"
    RECOVERY_REQUESTED = "recovery_requested"
    RUNTIME_PAUSE_REQUESTED = "runtime_pause_requested"
    RUNTIME_STOP_REQUESTED = "runtime_stop_requested"


class PaperRuntimePriority(IntEnum):
    RECOVERY_RECONCILIATION = 10
    SESSION_SAFETY = 20
    CANCELLATION = 30
    FILL_INGESTION = 40
    MARKET_CONTEXT = 50
    MATCHING = 60
    ORDINARY_ORCHESTRATION = 70


class PaperRuntimeEventProcessingStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    BLOCKED = "blocked"
    FAILED = "failed"
    RECONCILIATION_REQUIRED = "reconciliation_required"


class PaperRuntimeReadinessState(StrEnum):
    READY_FOR_ENGINEERING_RUN = "ready_for_engineering_run"
    PAUSED = "paused"
    RECOVERY_REQUIRED = "recovery_required"
    RECONCILIATION_REQUIRED = "reconciliation_required"
    BLOCKED = "blocked"


class PaperRuntimeCrashDisposition(StrEnum):
    COMPLETED = "completed"
    SAFE_RETRY = "safe_retry"
    RECONCILIATION_REQUIRED = "reconciliation_required"


class PaperRuntimeErrorCode(StrEnum):
    PAPER_RUNTIME_AUTHORITY_MISMATCH = "PAPER_RUNTIME_AUTHORITY_MISMATCH"
    PAPER_RUNTIME_EVENT_IDENTITY_CONFLICT = "PAPER_RUNTIME_EVENT_IDENTITY_CONFLICT"
    PAPER_RUNTIME_EVENT_SEQUENCE_INVALID = "PAPER_RUNTIME_EVENT_SEQUENCE_INVALID"
    PAPER_RUNTIME_EVENT_BLOCKED = "PAPER_RUNTIME_EVENT_BLOCKED"
    PAPER_RUNTIME_RECOVERY_REQUIRED = "PAPER_RUNTIME_RECOVERY_REQUIRED"
    PAPER_RUNTIME_REPLAY_DIVERGENCE = "PAPER_RUNTIME_REPLAY_DIVERGENCE"
    PAPER_RUNTIME_PERSISTENCE_FAILURE = "PAPER_RUNTIME_PERSISTENCE_FAILURE"
    PAPER_RUNTIME_INTEGRITY_FAILURE = "PAPER_RUNTIME_INTEGRITY_FAILURE"
    PAPER_RUNTIME_INVALID_TRANSITION = "PAPER_RUNTIME_INVALID_TRANSITION"


class PaperRuntimeError(RuntimeError):
    def __init__(self, code: PaperRuntimeErrorCode) -> None:
        self.code = code
        super().__init__(code.value)


class PaperRuntimeReconciliationRequired(PaperRuntimeError):
    def __init__(self) -> None:
        super().__init__(PaperRuntimeErrorCode.PAPER_RUNTIME_RECOVERY_REQUIRED)


class DeterministicRuntimeClock(DomainModel):
    current_time: UtcDateTime
    tick: int = 0
    authority: Literal["EXPLICIT_DETERMINISTIC_RUNTIME_CLOCK"] = (
        "EXPLICIT_DETERMINISTIC_RUNTIME_CLOCK"
    )

    def advance_to(self, value: datetime) -> DeterministicRuntimeClock:
        if value < self.current_time:
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_SEQUENCE_INVALID
            )
        return self.model_copy(update={"current_time": value, "tick": self.tick + 1})

    def advance(self, delta: timedelta) -> DeterministicRuntimeClock:
        if delta.total_seconds() < 0:
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_SEQUENCE_INVALID
            )
        return self.advance_to(self.current_time + delta)


class PaperRuntimeEventPriorityPolicy(DomainModel):
    priority_policy_id: UUID
    version: SemanticVersion
    priorities: dict[PaperRuntimeEventType, PaperRuntimePriority]
    safety_first: Literal[True]
    deterministic_tie_break: Literal["SEMANTIC_TIME_PRIORITY_SEQUENCE_EVENT_ID"]
    priority_policy_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls, *, version: str = "1.0.0"
    ) -> PaperRuntimeEventPriorityPolicy:
        priorities = {
            PaperRuntimeEventType.RECOVERY_REQUESTED: (
                PaperRuntimePriority.RECOVERY_RECONCILIATION
            ),
            PaperRuntimeEventType.RECONCILIATION_REQUESTED: (
                PaperRuntimePriority.RECOVERY_RECONCILIATION
            ),
            PaperRuntimeEventType.MARKET_SESSION_TRANSITION: (
                PaperRuntimePriority.SESSION_SAFETY
            ),
            PaperRuntimeEventType.RUNTIME_PAUSE_REQUESTED: (
                PaperRuntimePriority.SESSION_SAFETY
            ),
            PaperRuntimeEventType.RUNTIME_STOP_REQUESTED: (
                PaperRuntimePriority.SESSION_SAFETY
            ),
            PaperRuntimeEventType.CANCEL_REQUESTED: PaperRuntimePriority.CANCELLATION,
            PaperRuntimeEventType.VENUE_FILL_AVAILABLE: (
                PaperRuntimePriority.FILL_INGESTION
            ),
            PaperRuntimeEventType.MARKET_CONTEXT_RECEIVED: (
                PaperRuntimePriority.MARKET_CONTEXT
            ),
            PaperRuntimeEventType.MATCHING_EVALUATION_REQUESTED: (
                PaperRuntimePriority.MATCHING
            ),
            PaperRuntimeEventType.ORDER_AVAILABLE_FOR_SUBMISSION: (
                PaperRuntimePriority.ORDINARY_ORCHESTRATION
            ),
            PaperRuntimeEventType.RUNTIME_STARTED: (
                PaperRuntimePriority.ORDINARY_ORCHESTRATION
            ),
        }
        return _finish(
            cls,
            {
                "version": version,
                "priorities": priorities,
                "safety_first": True,
                "deterministic_tie_break": ("SEMANTIC_TIME_PRIORITY_SEQUENCE_EVENT_ID"),
            },
            "priority_policy",
            PRIORITY_POLICY_NS,
        )

    def priority_for(self, event_type: PaperRuntimeEventType) -> PaperRuntimePriority:
        return self.priorities[event_type]

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        if set(self.priorities) != set(PaperRuntimeEventType):
            raise ValueError("runtime priority policy is incomplete")
        _check(self, "priority_policy", PRIORITY_POLICY_NS)
        return self


class PaperRuntimePolicy(DomainModel):
    policy_id: UUID
    version: SemanticVersion
    environment: Literal[ExecutionEnvironment.SIMULATION]
    authority: Literal["ENGINEERING_ONLY"]
    priority_policy_hash: Sha256Hex
    max_events_per_step: int
    failure_behavior: Literal["FAIL_SAFE_AND_REQUIRE_INSPECTION"]
    pause_semantics: Literal["NO_NEW_ECONOMIC_EFFECTS_RECOVERY_INSPECTION_ALLOWED"]
    stop_semantics: Literal["GRACEFUL_CHECKPOINT_NOT_CANCEL_OR_MARKET_CLOSE"]
    recovery_behavior: Literal["INSPECT_DURABLE_DOWNSTREAM_FACTS_BEFORE_RETRY"]
    runtime_policy_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls,
        *,
        priority_policy: PaperRuntimeEventPriorityPolicy,
        version: str = "1.0.0",
        max_events_per_step: int = 100,
    ) -> PaperRuntimePolicy:
        if max_events_per_step <= 0:
            raise ValueError("runtime event batch bound must be positive")
        return _finish(
            cls,
            {
                "version": version,
                "environment": ExecutionEnvironment.SIMULATION,
                "authority": "ENGINEERING_ONLY",
                "priority_policy_hash": priority_policy.priority_policy_hash,
                "max_events_per_step": max_events_per_step,
                "failure_behavior": "FAIL_SAFE_AND_REQUIRE_INSPECTION",
                "pause_semantics": (
                    "NO_NEW_ECONOMIC_EFFECTS_RECOVERY_INSPECTION_ALLOWED"
                ),
                "stop_semantics": ("GRACEFUL_CHECKPOINT_NOT_CANCEL_OR_MARKET_CLOSE"),
                "recovery_behavior": ("INSPECT_DURABLE_DOWNSTREAM_FACTS_BEFORE_RETRY"),
            },
            "runtime_policy",
            RUNTIME_POLICY_NS,
            id_field="policy_id",
        )

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        _check(self, "runtime_policy", RUNTIME_POLICY_NS, id_field="policy_id")
        return self


class PaperRuntimeSession(DomainModel):
    runtime_session_id: UUID
    venue_session_id: UUID
    market_session_ids: tuple[UUID, ...]
    paper_account_hash: Sha256Hex
    execution_policy_hash: Sha256Hex
    execution_model_set_hash: Sha256Hex
    market_data_authority_hash: Sha256Hex
    runtime_clock_authority: Literal["EXPLICIT_DETERMINISTIC_RUNTIME_CLOCK"]
    runtime_policy_hash: Sha256Hex
    created_at: UtcDateTime
    last_semantic_time: UtcDateTime
    status: PaperRuntimeStatus
    status_sequence: int
    environment: Literal[ExecutionEnvironment.SIMULATION]
    authority: Literal["ORCHESTRATION_ONLY_NO_ECONOMIC_AUTHORITY"]
    runtime_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        venue_session_id: UUID,
        market_session_ids: tuple[UUID, ...],
        paper_account_hash: str,
        execution_policy_hash: str,
        execution_model_set_hash: str,
        market_data_authority_hash: str,
        clock: DeterministicRuntimeClock,
        policy: PaperRuntimePolicy,
    ) -> PaperRuntimeSession:
        if not market_session_ids or len(set(market_session_ids)) != len(
            market_session_ids
        ):
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_AUTHORITY_MISMATCH
            )
        values: dict[str, object] = {
            "venue_session_id": venue_session_id,
            "market_session_ids": market_session_ids,
            "paper_account_hash": paper_account_hash,
            "execution_policy_hash": execution_policy_hash,
            "execution_model_set_hash": execution_model_set_hash,
            "market_data_authority_hash": market_data_authority_hash,
            "runtime_clock_authority": clock.authority,
            "runtime_policy_hash": policy.runtime_policy_hash,
            "created_at": clock.current_time,
            "last_semantic_time": clock.current_time,
            "status": PaperRuntimeStatus.CREATED,
            "status_sequence": 1,
            "environment": ExecutionEnvironment.SIMULATION,
            "authority": "ORCHESTRATION_ONLY_NO_ECONOMIC_AUTHORITY",
        }
        provisional = cast(Any, cls).model_construct(
            **values, runtime_session_id=UUID(int=0), runtime_hash="0" * 64
        )
        identity_payload = provisional.model_dump(mode="json")
        identity_hash = portfolio_semantic_hash(
            {key: identity_payload[key] for key in _RUNTIME_SESSION_IDENTITY_FIELDS}
        )
        return _session_finish(values, uuid5(RUNTIME_SESSION_NS, identity_hash))

    def transition(
        self, status: PaperRuntimeStatus, *, semantic_time: datetime
    ) -> PaperRuntimeSession:
        allowed = {
            PaperRuntimeStatus.CREATED: {
                PaperRuntimeStatus.RUNNING,
                PaperRuntimeStatus.FAILED,
            },
            PaperRuntimeStatus.RUNNING: {
                PaperRuntimeStatus.PAUSED,
                PaperRuntimeStatus.STOPPING,
                PaperRuntimeStatus.RECOVERY_REQUIRED,
                PaperRuntimeStatus.FAILED,
            },
            PaperRuntimeStatus.PAUSED: {
                PaperRuntimeStatus.RUNNING,
                PaperRuntimeStatus.STOPPING,
                PaperRuntimeStatus.RECOVERY_REQUIRED,
                PaperRuntimeStatus.FAILED,
            },
            PaperRuntimeStatus.STOPPING: {
                PaperRuntimeStatus.STOPPED,
                PaperRuntimeStatus.RECOVERY_REQUIRED,
                PaperRuntimeStatus.FAILED,
            },
            PaperRuntimeStatus.RECOVERY_REQUIRED: {
                PaperRuntimeStatus.RUNNING,
                PaperRuntimeStatus.PAUSED,
                PaperRuntimeStatus.STOPPING,
                PaperRuntimeStatus.FAILED,
            },
            PaperRuntimeStatus.STOPPED: set(),
            PaperRuntimeStatus.FAILED: set(),
        }
        if status is self.status:
            return self
        if (
            status not in allowed[self.status]
            or semantic_time < self.last_semantic_time
        ):
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_INVALID_TRANSITION
            )
        return _session_finish(
            {
                **self.model_dump(exclude={"runtime_session_id", "runtime_hash"}),
                "status": status,
                "status_sequence": self.status_sequence + 1,
                "last_semantic_time": semantic_time,
            },
            self.runtime_session_id,
        )

    @model_validator(mode="after")
    def validate_session(self) -> Self:
        if self.status_sequence <= 0 or self.last_semantic_time < self.created_at:
            raise ValueError("runtime status sequence or time differs")
        identity_payload = self.model_dump(mode="json")
        identity_hash = portfolio_semantic_hash(
            {key: identity_payload[key] for key in _RUNTIME_SESSION_IDENTITY_FIELDS}
        )
        if self.runtime_session_id != uuid5(RUNTIME_SESSION_NS, identity_hash):
            raise ValueError("runtime session identity differs")
        expected = portfolio_semantic_hash(
            self.model_dump(mode="json", exclude={"runtime_hash"})
        )
        if self.runtime_hash != expected:
            raise ValueError("runtime session hash differs")
        return self


class PaperRuntimeEvent(DomainModel):
    runtime_event_id: UUID
    runtime_session_id: UUID
    event_type: PaperRuntimeEventType
    semantic_timestamp: UtcDateTime
    priority: PaperRuntimePriority
    sequence: int
    correlation_identity: NonEmptyStr
    payload: dict[str, object]
    payload_hash: Sha256Hex
    event_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        runtime_session_id: UUID,
        event_type: PaperRuntimeEventType,
        semantic_timestamp: datetime,
        sequence: int,
        correlation_identity: str,
        payload: dict[str, object],
        priority_policy: PaperRuntimeEventPriorityPolicy,
    ) -> PaperRuntimeEvent:
        if sequence <= 0:
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_SEQUENCE_INVALID
            )
        identity = portfolio_semantic_hash(
            {
                "runtime_session_id": str(runtime_session_id),
                "event_type": event_type.value,
                "semantic_timestamp": semantic_timestamp.isoformat(),
                "sequence": sequence,
                "correlation_identity": correlation_identity,
            }
        )
        return _finish(
            cls,
            {
                "runtime_session_id": runtime_session_id,
                "event_type": event_type,
                "semantic_timestamp": semantic_timestamp,
                "priority": priority_policy.priority_for(event_type),
                "sequence": sequence,
                "correlation_identity": correlation_identity,
                "payload": payload,
                "payload_hash": portfolio_semantic_hash(payload),
            },
            "event",
            RUNTIME_EVENT_NS,
            identity_hash=identity,
            id_field="runtime_event_id",
        )

    @property
    def ordering_key(self) -> tuple[datetime, int, int, str]:
        return (
            self.semantic_timestamp,
            int(self.priority),
            self.sequence,
            str(self.runtime_event_id),
        )

    @model_validator(mode="after")
    def validate_event(self) -> Self:
        if self.sequence <= 0 or self.payload_hash != portfolio_semantic_hash(
            self.payload
        ):
            raise ValueError("runtime event sequence or payload differs")
        identity = portfolio_semantic_hash(
            {
                "runtime_session_id": str(self.runtime_session_id),
                "event_type": self.event_type.value,
                "semantic_timestamp": self.semantic_timestamp.isoformat(),
                "sequence": self.sequence,
                "correlation_identity": self.correlation_identity,
            }
        )
        _check(
            self,
            "event",
            RUNTIME_EVENT_NS,
            identity_hash=identity,
            id_field="runtime_event_id",
        )
        return self


class PaperRuntimeEventResult(DomainModel):
    outcome: NonEmptyStr
    downstream_fact_hashes: tuple[Sha256Hex, ...] = ()
    economic_side_effect_acknowledged: bool = False
    result_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        outcome: str,
        downstream_fact_hashes: tuple[str, ...] = (),
        economic_side_effect_acknowledged: bool = False,
    ) -> PaperRuntimeEventResult:
        payload = {
            "outcome": outcome,
            "downstream_fact_hashes": downstream_fact_hashes,
            "economic_side_effect_acknowledged": economic_side_effect_acknowledged,
        }
        return cls(
            outcome=outcome,
            downstream_fact_hashes=downstream_fact_hashes,
            economic_side_effect_acknowledged=economic_side_effect_acknowledged,
            result_hash=portfolio_semantic_hash(payload),
        )

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if self.result_hash != portfolio_semantic_hash(
            self.model_dump(mode="json", exclude={"result_hash"})
        ):
            raise ValueError("runtime event result hash differs")
        return self


class PaperRuntimeEventRecord(DomainModel):
    record_id: UUID
    runtime_event_id: UUID
    runtime_session_id: UUID
    event_hash: Sha256Hex
    status: PaperRuntimeEventProcessingStatus
    processing_attempt: int
    started_semantic_time: UtcDateTime | None
    completed_semantic_time: UtcDateTime | None
    result: PaperRuntimeEventResult | None
    reason_code: NonEmptyStr | None
    record_hash: Sha256Hex

    @classmethod
    def pending(cls, event: PaperRuntimeEvent) -> PaperRuntimeEventRecord:
        return _record_finish(
            {
                "runtime_event_id": event.runtime_event_id,
                "runtime_session_id": event.runtime_session_id,
                "event_hash": event.event_hash,
                "status": PaperRuntimeEventProcessingStatus.PENDING,
                "processing_attempt": 0,
                "started_semantic_time": None,
                "completed_semantic_time": None,
                "result": None,
                "reason_code": None,
            },
            event.runtime_event_id,
        )

    def begin(self, at: datetime) -> PaperRuntimeEventRecord:
        if self.status not in {
            PaperRuntimeEventProcessingStatus.PENDING,
            PaperRuntimeEventProcessingStatus.PROCESSING,
        }:
            raise PaperRuntimeError(PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_BLOCKED)
        return _record_finish(
            {
                **self.model_dump(exclude={"record_id", "record_hash"}),
                "status": PaperRuntimeEventProcessingStatus.PROCESSING,
                "processing_attempt": self.processing_attempt + 1,
                "started_semantic_time": at,
                "completed_semantic_time": None,
                "result": None,
                "reason_code": None,
            },
            self.runtime_event_id,
        )

    def finish(
        self,
        *,
        status: PaperRuntimeEventProcessingStatus,
        at: datetime,
        result: PaperRuntimeEventResult | None,
        reason_code: str | None = None,
    ) -> PaperRuntimeEventRecord:
        if self.status is not PaperRuntimeEventProcessingStatus.PROCESSING:
            raise PaperRuntimeError(PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_BLOCKED)
        if status not in {
            PaperRuntimeEventProcessingStatus.COMPLETED,
            PaperRuntimeEventProcessingStatus.BLOCKED,
            PaperRuntimeEventProcessingStatus.FAILED,
            PaperRuntimeEventProcessingStatus.RECONCILIATION_REQUIRED,
        }:
            raise PaperRuntimeError(PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_BLOCKED)
        return _record_finish(
            {
                **self.model_dump(exclude={"record_id", "record_hash"}),
                "status": status,
                "completed_semantic_time": at,
                "result": result,
                "reason_code": reason_code,
            },
            self.runtime_event_id,
        )

    @model_validator(mode="after")
    def validate_record(self) -> Self:
        if self.processing_attempt < 0:
            raise ValueError("runtime event attempt differs")
        if self.status is PaperRuntimeEventProcessingStatus.COMPLETED and (
            self.result is None or self.completed_semantic_time is None
        ):
            raise ValueError("completed runtime event lacks result")
        expected = portfolio_semantic_hash(
            self.model_dump(mode="json", exclude={"record_hash"})
        )
        if self.record_hash != expected:
            raise ValueError("runtime event record hash differs")
        return self


class PaperRuntimeSnapshot(DomainModel):
    session: PaperRuntimeSession
    events: tuple[PaperRuntimeEvent, ...]
    records: tuple[PaperRuntimeEventRecord, ...]

    @property
    def pending_events(self) -> tuple[PaperRuntimeEvent, ...]:
        statuses = {item.runtime_event_id: item.status for item in self.records}
        return tuple(
            sorted(
                (
                    event
                    for event in self.events
                    if statuses.get(event.runtime_event_id)
                    is PaperRuntimeEventProcessingStatus.PENDING
                ),
                key=lambda event: event.ordering_key,
            )
        )


class PaperRuntimeReplayResult(DomainModel):
    replay_id: UUID
    runtime_session_id: UUID
    event_hashes: tuple[Sha256Hex, ...]
    completed_result_hashes: tuple[Sha256Hex, ...]
    unresolved_event_ids: tuple[UUID, ...]
    replay_hash: Sha256Hex

    @classmethod
    def replay(cls, snapshot: PaperRuntimeSnapshot) -> PaperRuntimeReplayResult:
        PaperRuntimeIntegrityChecker().validate(snapshot)
        records = {item.runtime_event_id: item for item in snapshot.records}
        values = {
            "runtime_session_id": snapshot.session.runtime_session_id,
            "event_hashes": tuple(event.event_hash for event in snapshot.events),
            "completed_result_hashes": tuple(
                cast(
                    PaperRuntimeEventResult, records[event.runtime_event_id].result
                ).result_hash
                for event in snapshot.events
                if records[event.runtime_event_id].status
                is PaperRuntimeEventProcessingStatus.COMPLETED
            ),
            "unresolved_event_ids": tuple(
                event.runtime_event_id
                for event in snapshot.events
                if records[event.runtime_event_id].status
                is not PaperRuntimeEventProcessingStatus.COMPLETED
            ),
        }
        return _finish(cls, values, "replay", REPLAY_NS)

    @model_validator(mode="after")
    def validate_replay(self) -> Self:
        _check(self, "replay", REPLAY_NS)
        return self


class PaperRuntimeReadinessEvaluation(DomainModel):
    evaluation_id: UUID
    runtime_session_id: UUID
    database_available: bool
    execution_ready: bool
    venue_ready: bool
    market_session_integrity: bool
    runtime_event_integrity: bool
    unresolved_reconciliation: bool
    authority_valid: bool
    environment_valid: bool
    paper_governance_enabled: Literal[False]
    live_governance_enabled: Literal[False]
    state: PaperRuntimeReadinessState
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        session: PaperRuntimeSession,
        database_available: bool,
        execution_ready: bool,
        venue_ready: bool,
        market_session_integrity: bool,
        runtime_event_integrity: bool,
        unresolved_reconciliation: bool,
        authority_valid: bool,
        environment_valid: bool,
    ) -> PaperRuntimeReadinessEvaluation:
        checks = (
            database_available,
            execution_ready,
            venue_ready,
            market_session_integrity,
            runtime_event_integrity,
            authority_valid,
            environment_valid,
        )
        if unresolved_reconciliation:
            state = PaperRuntimeReadinessState.RECONCILIATION_REQUIRED
        elif session.status is PaperRuntimeStatus.RECOVERY_REQUIRED:
            state = PaperRuntimeReadinessState.RECOVERY_REQUIRED
        elif session.status is PaperRuntimeStatus.PAUSED:
            state = PaperRuntimeReadinessState.PAUSED
        elif all(checks) and session.status in {
            PaperRuntimeStatus.CREATED,
            PaperRuntimeStatus.RUNNING,
        }:
            state = PaperRuntimeReadinessState.READY_FOR_ENGINEERING_RUN
        else:
            state = PaperRuntimeReadinessState.BLOCKED
        return _finish(
            cls,
            {
                "runtime_session_id": session.runtime_session_id,
                "database_available": database_available,
                "execution_ready": execution_ready,
                "venue_ready": venue_ready,
                "market_session_integrity": market_session_integrity,
                "runtime_event_integrity": runtime_event_integrity,
                "unresolved_reconciliation": unresolved_reconciliation,
                "authority_valid": authority_valid,
                "environment_valid": environment_valid,
                "paper_governance_enabled": False,
                "live_governance_enabled": False,
                "state": state,
            },
            "evaluation",
            READINESS_NS,
        )

    @model_validator(mode="after")
    def validate_readiness(self) -> Self:
        _check(self, "evaluation", READINESS_NS)
        return self


class PaperRuntimeAudit(DomainModel):
    audit_id: UUID
    runtime_session_id: UUID
    venue_session_id: UUID
    market_session_ids: tuple[UUID, ...]
    event_count: int
    completed_count: int
    blocked_count: int
    failed_count: int
    reconciliation_count: int
    downstream_fact_hashes: tuple[Sha256Hex, ...]
    paper_enabled: Literal[False]
    live_enabled: Literal[False]
    governance_status: Literal["ENGINEERING_ONLY"]
    audit_hash: Sha256Hex

    @classmethod
    def create(cls, snapshot: PaperRuntimeSnapshot) -> PaperRuntimeAudit:
        return _finish(
            cls,
            {
                "runtime_session_id": snapshot.session.runtime_session_id,
                "venue_session_id": snapshot.session.venue_session_id,
                "market_session_ids": snapshot.session.market_session_ids,
                "event_count": len(snapshot.events),
                "completed_count": sum(
                    item.status is PaperRuntimeEventProcessingStatus.COMPLETED
                    for item in snapshot.records
                ),
                "blocked_count": sum(
                    item.status is PaperRuntimeEventProcessingStatus.BLOCKED
                    for item in snapshot.records
                ),
                "failed_count": sum(
                    item.status is PaperRuntimeEventProcessingStatus.FAILED
                    for item in snapshot.records
                ),
                "reconciliation_count": sum(
                    item.status
                    is PaperRuntimeEventProcessingStatus.RECONCILIATION_REQUIRED
                    for item in snapshot.records
                ),
                "downstream_fact_hashes": tuple(
                    fact
                    for record in snapshot.records
                    if record.result is not None
                    for fact in record.result.downstream_fact_hashes
                ),
                "paper_enabled": False,
                "live_enabled": False,
                "governance_status": "ENGINEERING_ONLY",
            },
            "audit",
            AUDIT_NS,
        )

    @model_validator(mode="after")
    def validate_audit(self) -> Self:
        _check(self, "audit", AUDIT_NS)
        return self


class PaperSessionRunAction(DomainModel):
    event_type: PaperRuntimeEventType
    semantic_timestamp: UtcDateTime
    correlation_identity: NonEmptyStr
    payload: dict[str, object]


class PaperSessionRunSpec(DomainModel):
    run_spec_id: UUID
    runtime_policy: PaperRuntimePolicy
    priority_policy: PaperRuntimeEventPriorityPolicy
    venue_session_id: UUID
    market_session_ids: tuple[UUID, ...]
    paper_account_hash: Sha256Hex
    execution_policy_hash: Sha256Hex
    execution_model_set_hash: Sha256Hex
    market_data_authority_hash: Sha256Hex
    initial_clock: DeterministicRuntimeClock
    actions: tuple[PaperSessionRunAction, ...]
    authority: Literal["SYNTHETIC_AUTHORIZED_EXECUTION_FIXTURES_ONLY"]
    run_spec_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        runtime_policy: PaperRuntimePolicy,
        priority_policy: PaperRuntimeEventPriorityPolicy,
        venue_session_id: UUID,
        market_session_ids: tuple[UUID, ...],
        paper_account_hash: str,
        execution_policy_hash: str,
        execution_model_set_hash: str,
        market_data_authority_hash: str,
        initial_clock: DeterministicRuntimeClock,
        actions: tuple[PaperSessionRunAction, ...],
    ) -> PaperSessionRunSpec:
        values = {
            "runtime_policy": runtime_policy,
            "priority_policy": priority_policy,
            "venue_session_id": venue_session_id,
            "market_session_ids": market_session_ids,
            "paper_account_hash": paper_account_hash,
            "execution_policy_hash": execution_policy_hash,
            "execution_model_set_hash": execution_model_set_hash,
            "market_data_authority_hash": market_data_authority_hash,
            "initial_clock": initial_clock,
            "actions": actions,
            "authority": "SYNTHETIC_AUTHORIZED_EXECUTION_FIXTURES_ONLY",
        }
        return _finish(cls, values, "run_spec", RUN_SPEC_NS)

    @model_validator(mode="after")
    def validate_spec(self) -> Self:
        _check(self, "run_spec", RUN_SPEC_NS)
        return self


class PaperSessionRunResult(DomainModel):
    run_result_id: UUID
    run_spec_hash: Sha256Hex
    runtime_session_id: UUID
    runtime_event_hashes: tuple[Sha256Hex, ...]
    venue_order_hashes: tuple[Sha256Hex, ...]
    fill_hashes: tuple[Sha256Hex, ...]
    trade_hashes: tuple[Sha256Hex, ...]
    final_accounting_state_hash: Sha256Hex
    final_order_states: dict[str, str]
    reconciliation_status: NonEmptyStr
    readiness: PaperRuntimeReadinessState
    paper_enabled: Literal[False]
    live_enabled: Literal[False]
    result_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        spec: PaperSessionRunSpec,
        snapshot: PaperRuntimeSnapshot,
        venue_order_hashes: tuple[str, ...],
        fill_hashes: tuple[str, ...],
        trade_hashes: tuple[str, ...],
        final_accounting_state_hash: str,
        final_order_states: dict[str, str],
        reconciliation_status: str,
        readiness: PaperRuntimeReadinessState,
    ) -> PaperSessionRunResult:
        return _finish(
            cls,
            {
                "run_spec_hash": spec.run_spec_hash,
                "runtime_session_id": snapshot.session.runtime_session_id,
                "runtime_event_hashes": tuple(
                    event.event_hash for event in snapshot.events
                ),
                "venue_order_hashes": venue_order_hashes,
                "fill_hashes": fill_hashes,
                "trade_hashes": trade_hashes,
                "final_accounting_state_hash": final_accounting_state_hash,
                "final_order_states": final_order_states,
                "reconciliation_status": reconciliation_status,
                "readiness": readiness,
                "paper_enabled": False,
                "live_enabled": False,
            },
            "result",
            RUN_RESULT_NS,
            identity_hash=spec.run_spec_hash,
            id_field="run_result_id",
        )

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        _check(
            self,
            "result",
            RUN_RESULT_NS,
            identity_hash=self.run_spec_hash,
            id_field="run_result_id",
        )
        return self


class PaperRuntimeIntegrityChecker:
    def validate(
        self, snapshot: PaperRuntimeSnapshot
    ) -> PaperRuntimeReplayResult | None:
        try:
            PaperRuntimeSession.model_validate(snapshot.session.model_dump(mode="json"))
        except ValueError as exc:
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_INTEGRITY_FAILURE
            ) from exc
        if len(snapshot.events) != len(snapshot.records):
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_INTEGRITY_FAILURE
            )
        event_ids: set[UUID] = set()
        record_by_id = {record.runtime_event_id: record for record in snapshot.records}
        if len(record_by_id) != len(snapshot.records):
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_IDENTITY_CONFLICT
            )
        sequences: set[int] = set()
        for event in snapshot.events:
            if (
                event.runtime_session_id != snapshot.session.runtime_session_id
                or event.runtime_event_id in event_ids
                or event.sequence in sequences
            ):
                raise PaperRuntimeError(
                    PaperRuntimeErrorCode.PAPER_RUNTIME_INTEGRITY_FAILURE
                )
            record = record_by_id.get(event.runtime_event_id)
            if (
                record is None
                or record.runtime_session_id != snapshot.session.runtime_session_id
                or record.event_hash != event.event_hash
            ):
                raise PaperRuntimeError(
                    PaperRuntimeErrorCode.PAPER_RUNTIME_REPLAY_DIVERGENCE
                )
            event_ids.add(event.runtime_event_id)
            sequences.add(event.sequence)
        if sequences and sequences != set(range(1, len(sequences) + 1)):
            raise PaperRuntimeError(
                PaperRuntimeErrorCode.PAPER_RUNTIME_EVENT_SEQUENCE_INVALID
            )
        return None


class PaperRuntimeDispatcher(Protocol):
    """Calls existing M4/M5 services; never becomes economic authority."""

    async def process(self, event: PaperRuntimeEvent) -> PaperRuntimeEventResult: ...

    async def inspect_processing_event(
        self, event: PaperRuntimeEvent, record: PaperRuntimeEventRecord
    ) -> PaperRuntimeCrashDisposition: ...

    async def summarize(
        self,
    ) -> tuple[
        tuple[str, ...], tuple[str, ...], tuple[str, ...], str, dict[str, str], str
    ]: ...


def _finish(
    model: type[_Hashed],
    values: dict[str, Any],
    stem: str,
    namespace: UUID,
    *,
    identity_hash: str | None = None,
    id_field: str | None = None,
) -> _Hashed:
    resolved_id = id_field or f"{stem}_id"
    resolved_hash = f"{stem}_hash"
    provisional = cast(Any, model).model_construct(
        **values, **{resolved_id: UUID(int=0), resolved_hash: "0" * 64}
    )
    payload = provisional.model_dump(mode="json", exclude={resolved_hash, resolved_id})
    semantic_hash = portfolio_semantic_hash(payload)
    return model.model_validate(
        {
            **values,
            resolved_id: uuid5(namespace, identity_hash or semantic_hash),
            resolved_hash: semantic_hash,
        }
    )


def _check(
    value: DomainModel,
    stem: str,
    namespace: UUID,
    *,
    identity_hash: str | None = None,
    id_field: str | None = None,
) -> None:
    resolved_id = id_field or f"{stem}_id"
    resolved_hash = f"{stem}_hash"
    payload = value.model_dump(mode="json", exclude={resolved_hash, resolved_id})
    expected_hash = portfolio_semantic_hash(payload)
    if getattr(value, resolved_hash) != expected_hash or getattr(
        value, resolved_id
    ) != uuid5(namespace, identity_hash or expected_hash):
        raise ValueError(f"paper runtime {stem} identity differs")


def _session_finish(
    values: dict[str, object], runtime_session_id: UUID
) -> PaperRuntimeSession:
    payload = {**values, "runtime_session_id": runtime_session_id}
    provisional = cast(Any, PaperRuntimeSession).model_construct(
        **payload, runtime_hash="0" * 64
    )
    digest = portfolio_semantic_hash(
        provisional.model_dump(mode="json", exclude={"runtime_hash"})
    )
    return PaperRuntimeSession.model_validate({**payload, "runtime_hash": digest})


def _record_finish(
    values: dict[str, object], runtime_event_id: UUID
) -> PaperRuntimeEventRecord:
    record_id = uuid5(EVENT_RECORD_NS, str(runtime_event_id))
    payload = {**values, "record_id": record_id}
    provisional = cast(Any, PaperRuntimeEventRecord).model_construct(
        **payload, record_hash="0" * 64
    )
    digest = portfolio_semantic_hash(
        provisional.model_dump(mode="json", exclude={"record_hash"})
    )
    return PaperRuntimeEventRecord.model_validate({**payload, "record_hash": digest})
