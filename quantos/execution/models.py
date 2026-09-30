"""Immutable M4 execution identities and state facts."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.models import OrderIntent
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import SemanticVersion, Sha256Hex
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.execution_handoff import (
    ExecutionAuthorizationEnvelope,
    ExecutionEnvironment,
)

POLICY_NAMESPACE = UUID("c3657831-fe26-5124-a171-6e37719c50d1")
REQUEST_NAMESPACE = UUID("616013d6-f655-50ec-ac2a-c48c582f7a74")
ATTEMPT_NAMESPACE = UUID("555e737f-a900-5191-9966-885ad9bfb255")
AUDIT_NAMESPACE = UUID("34715cc5-8d5b-5714-83fb-2d334af8c54f")
RESULT_NAMESPACE = UUID("223c0702-3dda-5d51-ad42-69d2dfa63458")
ORDER_LINK_NAMESPACE = UUID("50cb3a1c-eb78-566e-8ce7-ab094653f112")

_Hashed = TypeVar("_Hashed", bound=DomainModel)


class ExecutionAttemptState(StrEnum):
    CREATED = "created"
    BLOCKED = "blocked"
    READY_FOR_ORDER_CREATION = "ready_for_order_creation"
    FAILED = "failed"


class ExecutionStartStatus(StrEnum):
    STARTED = "started"
    BLOCKED = "blocked"
    ALREADY_STARTED = "already_started"
    FAILED = "failed"


class ExecutionFailureCode(StrEnum):
    AUTHORIZATION_NOT_ELIGIBLE = "AUTHORIZATION_NOT_ELIGIBLE"
    AUTHORIZATION_ALREADY_CONSUMED = "AUTHORIZATION_ALREADY_CONSUMED"
    AUTHORIZATION_LEDGER_UNAVAILABLE = "AUTHORIZATION_LEDGER_UNAVAILABLE"
    AUTHORITY_MISMATCH = "AUTHORITY_MISMATCH"
    RECOVERY_NOT_READY = "RECOVERY_NOT_READY"
    ENVIRONMENT_DISABLED = "ENVIRONMENT_DISABLED"
    ENVIRONMENT_NOT_AUTHORIZED = "ENVIRONMENT_NOT_AUTHORIZED"
    EXECUTION_IDENTITY_CONFLICT = "EXECUTION_IDENTITY_CONFLICT"
    CONSUMED_WITHOUT_EXECUTION_FACT = "CONSUMED_WITHOUT_EXECUTION_FACT"
    EXECUTION_FACT_WITH_UNCONSUMED_AUTHORIZATION = (
        "EXECUTION_FACT_WITH_UNCONSUMED_AUTHORIZATION"
    )
    EXECUTION_TRANSACTION_FAILED = "EXECUTION_TRANSACTION_FAILED"
    ORDER_FACTORY_NOT_ENABLED = "ORDER_FACTORY_NOT_ENABLED"


class ExecutionPolicy(DomainModel):
    policy_id: UUID
    version: SemanticVersion
    status: Literal["TESTING"]
    environment: ExecutionEnvironment
    authorization_consumption_semantics: Literal[
        "SINGLE_TRANSACTION_WITH_FIRST_EXECUTION_FACT"
    ]
    order_creation_mode: Literal["ATTEMPT_ONLY_NO_ORDER"]
    failure_behavior: Literal["BLOCK"]
    retry_behavior: Literal["RETURN_EXISTING_SEMANTIC_ATTEMPT"]
    authority: Literal["SYNTHETIC_TEST_ONLY"]
    created_at: UtcDateTime
    policy_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls,
        *,
        version: str,
        environment: ExecutionEnvironment,
        created_at: datetime,
    ) -> ExecutionPolicy:
        if environment in {ExecutionEnvironment.PAPER, ExecutionEnvironment.LIVE}:
            raise ValueError("PAPER and LIVE execution policy are not authorized")
        return _finalize(
            cls,
            {
                "version": version,
                "status": "TESTING",
                "environment": environment,
                "authorization_consumption_semantics": (
                    "SINGLE_TRANSACTION_WITH_FIRST_EXECUTION_FACT"
                ),
                "order_creation_mode": "ATTEMPT_ONLY_NO_ORDER",
                "failure_behavior": "BLOCK",
                "retry_behavior": "RETURN_EXISTING_SEMANTIC_ATTEMPT",
                "authority": "SYNTHETIC_TEST_ONLY",
                "created_at": created_at,
            },
            "policy",
            POLICY_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        if self.environment in {ExecutionEnvironment.PAPER, ExecutionEnvironment.LIVE}:
            raise ValueError("production execution environment is not authorized")
        _validate(self, "policy", POLICY_NAMESPACE)
        return self


class ExecutionRequest(DomainModel):
    execution_request_id: UUID
    authorization_id: UUID
    envelope_hash: Sha256Hex
    order_intent_id: UUID
    effective_intent_hash: Sha256Hex
    effective_intent: OrderIntent
    request_timestamp: UtcDateTime
    environment: ExecutionEnvironment
    correlation_id: UUID
    execution_policy_hash: Sha256Hex
    execution_request_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        envelope: ExecutionAuthorizationEnvelope,
        policy: ExecutionPolicy,
        correlation_id: UUID,
        request_timestamp: datetime,
    ) -> ExecutionRequest:
        return _finalize(
            cls,
            {
                "authorization_id": envelope.authorization_id,
                "envelope_hash": envelope.envelope_hash,
                "order_intent_id": envelope.order_intent_id,
                "effective_intent_hash": envelope.effective_intent_hash,
                "effective_intent": envelope.effective_intent,
                "request_timestamp": request_timestamp,
                "environment": policy.environment,
                "correlation_id": correlation_id,
                "execution_policy_hash": policy.policy_hash,
            },
            "execution_request",
            REQUEST_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_request(self) -> Self:
        if self.effective_intent.order_intent_id != self.order_intent_id:
            raise ValueError("execution request intent identity differs")
        if self.environment in {ExecutionEnvironment.PAPER, ExecutionEnvironment.LIVE}:
            raise ValueError("production execution request is not authorized")
        _validate(self, "execution_request", REQUEST_NAMESPACE)
        return self


class ExecutionAttempt(DomainModel):
    execution_attempt_id: UUID
    execution_request_id: UUID
    authorization_id: UUID
    correlation_id: UUID
    effective_intent_hash: Sha256Hex
    environment: Literal[ExecutionEnvironment.SIMULATION]
    state: Literal[ExecutionAttemptState.READY_FOR_ORDER_CREATION]
    created_at: UtcDateTime
    attempt_hash: Sha256Hex

    @classmethod
    def create(
        cls, *, request: ExecutionRequest, created_at: datetime
    ) -> ExecutionAttempt:
        if request.environment is not ExecutionEnvironment.SIMULATION:
            raise ValueError("only engineering SIMULATION may create an attempt")
        return _finalize(
            cls,
            {
                "execution_request_id": request.execution_request_id,
                "authorization_id": request.authorization_id,
                "correlation_id": request.correlation_id,
                "effective_intent_hash": request.effective_intent_hash,
                "environment": ExecutionEnvironment.SIMULATION,
                "state": ExecutionAttemptState.READY_FOR_ORDER_CREATION,
                "created_at": created_at,
            },
            "execution_attempt",
            ATTEMPT_NAMESPACE,
            id_field="execution_attempt_id",
            hash_field="attempt_hash",
        )

    @model_validator(mode="after")
    def validate_attempt(self) -> Self:
        _validate(
            self,
            "execution_attempt",
            ATTEMPT_NAMESPACE,
            id_field="execution_attempt_id",
            hash_field="attempt_hash",
        )
        return self


class ExecutionAuditRecord(DomainModel):
    execution_audit_id: UUID
    execution_request_id: UUID
    authorization_id: UUID
    envelope_hash: Sha256Hex
    eligibility_result: Literal["ELIGIBLE"]
    consumption_result: Literal["CONSUMED"]
    execution_attempt_id: UUID
    environment: Literal[ExecutionEnvironment.SIMULATION]
    reason_code: Literal["EXECUTION_ATTEMPT_STARTED"]
    timestamp: UtcDateTime
    audit_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        request: ExecutionRequest,
        attempt: ExecutionAttempt,
        timestamp: datetime,
    ) -> ExecutionAuditRecord:
        return _finalize(
            cls,
            {
                "execution_request_id": request.execution_request_id,
                "authorization_id": request.authorization_id,
                "envelope_hash": request.envelope_hash,
                "eligibility_result": "ELIGIBLE",
                "consumption_result": "CONSUMED",
                "execution_attempt_id": attempt.execution_attempt_id,
                "environment": ExecutionEnvironment.SIMULATION,
                "reason_code": "EXECUTION_ATTEMPT_STARTED",
                "timestamp": timestamp,
            },
            "execution_audit",
            AUDIT_NAMESPACE,
            id_field="execution_audit_id",
            hash_field="audit_hash",
        )

    @model_validator(mode="after")
    def validate_audit(self) -> Self:
        _validate(
            self,
            "execution_audit",
            AUDIT_NAMESPACE,
            id_field="execution_audit_id",
            hash_field="audit_hash",
        )
        return self


class ExecutionStartResult(DomainModel):
    result_id: UUID
    status: ExecutionStartStatus
    execution_attempt_id: UUID | None
    authorization_id: UUID
    execution_request_id: UUID
    machine_safe_reason: NonEmptyStr
    idempotent_replay: bool
    result_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        status: ExecutionStartStatus,
        request: ExecutionRequest,
        attempt_id: UUID | None,
        reason: str,
        idempotent_replay: bool,
    ) -> ExecutionStartResult:
        return _finalize(
            cls,
            {
                "status": status,
                "execution_attempt_id": attempt_id,
                "authorization_id": request.authorization_id,
                "execution_request_id": request.execution_request_id,
                "machine_safe_reason": reason,
                "idempotent_replay": idempotent_replay,
            },
            "result",
            RESULT_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if (self.execution_attempt_id is None) != (
            self.status in {ExecutionStartStatus.BLOCKED, ExecutionStartStatus.FAILED}
        ):
            raise ValueError("execution result attempt semantics differ")
        _validate(self, "result", RESULT_NAMESPACE)
        return self


class ExecutionStartBundle(DomainModel):
    attempt: ExecutionAttempt
    audit: ExecutionAuditRecord
    result: ExecutionStartResult

    @model_validator(mode="after")
    def validate_bundle(self) -> Self:
        if (
            self.audit.execution_attempt_id != self.attempt.execution_attempt_id
            or self.audit.execution_request_id != self.attempt.execution_request_id
            or self.result.execution_attempt_id != self.attempt.execution_attempt_id
            or self.result.execution_request_id != self.attempt.execution_request_id
        ):
            raise ValueError("execution start bundle identities differ")
        return self


class ExecutionOrderLink(DomainModel):
    link_id: UUID
    order_id: UUID
    execution_attempt_id: UUID
    authorization_id: UUID
    execution_request_id: UUID
    effective_intent_hash: Sha256Hex
    link_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        order_id: UUID,
        attempt: ExecutionAttempt,
    ) -> ExecutionOrderLink:
        return _finalize(
            cls,
            {
                "order_id": order_id,
                "execution_attempt_id": attempt.execution_attempt_id,
                "authorization_id": attempt.authorization_id,
                "execution_request_id": attempt.execution_request_id,
                "effective_intent_hash": attempt.effective_intent_hash,
            },
            "link",
            ORDER_LINK_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_link(self) -> Self:
        _validate(self, "link", ORDER_LINK_NAMESPACE)
        return self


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
