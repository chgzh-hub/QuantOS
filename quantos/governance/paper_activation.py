"""Immutable M6-01 Paper activation prerequisite and governance contracts."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.authorization import (
    AuthorizationConsumptionState,
    RiskAuthorizationStatus,
)
from quantos.risk.enums import KillSwitch

_Model = TypeVar("_Model", bound=DomainModel)
NAMESPACES = tuple(
    UUID(value)
    for value in (
        "68f9a307-b50a-5a6b-a346-cdb0fa871313",
        "5d65f847-3f53-57d7-9ff4-cda13f29bc9b",
        "ad93ae73-ed83-5d02-a3e3-50224bbc7a06",
        "a471f724-9c3a-5fdc-9914-f70710e89d0a",
        "f986235f-360c-535d-8900-e24c3888e2a1",
        "92cfd522-567e-553e-8d6e-507928659bb5",
        "f34cf4a4-c513-521b-b706-10f4075a467c",
        "600d6b42-8057-51f5-a782-b8a30016c7ea",
        "9c7f738e-e35e-5b26-b7d9-5f073df456ea",
        "a15df326-683a-5a7c-8858-51d69ee705de",
        "4829c32b-b1a4-5115-ad65-b2101431e873",
    )
)


class GovernanceLifecycle(StrEnum):
    DRAFT = "DRAFT"
    APPROVED = "APPROVED"
    SUSPENDED = "SUSPENDED"
    REVOKED = "REVOKED"
    EXPIRED = "EXPIRED"


class GovernanceEventType(StrEnum):
    CREATED = "CREATED"
    APPROVED = "APPROVED"
    SUSPENDED = "SUSPENDED"
    REVOKED = "REVOKED"
    EXPIRED = "EXPIRED"


class ActivationAuthorityState(StrEnum):
    DRAFT = "DRAFT"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    REVOKED = "REVOKED"
    EXPIRED = "EXPIRED"


class MarketSourceClass(StrEnum):
    SYNTHETIC_ENGINEERING = "SYNTHETIC_ENGINEERING"
    OPERATIONAL_PAPER_FEED = "OPERATIONAL_PAPER_FEED"
    REAL_LIVE_FEED = "REAL_LIVE_FEED"


class FeedReadinessStatus(StrEnum):
    READY = "READY"
    NOT_CONFIGURED = "NOT_CONFIGURED"
    BLOCKED = "BLOCKED"


class InstrumentScopeStatus(StrEnum):
    CONFIGURED = "CONFIGURED"
    INSTRUMENT_ALLOWLIST_NOT_CONFIGURED = "INSTRUMENT_ALLOWLIST_NOT_CONFIGURED"


class PrerequisiteState(StrEnum):
    RESOLVED = "RESOLVED"
    RESOLVED_BY_SCOPE_LIMITATION = "RESOLVED_BY_SCOPE_LIMITATION"
    BLOCKED = "BLOCKED"
    NOT_CONFIGURED = "NOT_CONFIGURED"
    REQUIRES_HUMAN_APPROVAL = "REQUIRES_HUMAN_APPROVAL"
    LIVE_ONLY = "LIVE_ONLY"
    INFORMATIONAL = "INFORMATIONAL"


class KillSwitchAuthorizationRevocationPolicy(DomainModel):
    policy_id: UUID
    version: NonEmptyStr
    lifecycle: Literal["ACTIVE_ENGINEERING_POLICY"]
    applicable_modes: tuple[KillSwitch, ...]
    affected_statuses: tuple[RiskAuthorizationStatus, ...]
    affected_consumption_states: tuple[AuthorizationConsumptionState, ...]
    eligibility_semantics: NonEmptyStr
    revocation_semantics: tuple[NonEmptyStr, ...]
    effective_timestamp_semantics: NonEmptyStr
    audit_requirements: tuple[NonEmptyStr, ...]
    reason_taxonomy: tuple[NonEmptyStr, ...]
    created_at: UtcDateTime
    policy_hash: Sha256Hex

    @classmethod
    def create(cls, *, version: str, created_at: UtcDateTime) -> Self:
        return _finish(
            cls,
            {
                "version": version,
                "lifecycle": "ACTIVE_ENGINEERING_POLICY",
                "applicable_modes": (KillSwitch.STOP_NEW_ORDERS,),
                "affected_statuses": (RiskAuthorizationStatus.AUTHORIZED,),
                "affected_consumption_states": (
                    AuthorizationConsumptionState.AVAILABLE,
                ),
                "eligibility_semantics": (
                    "recheck durable authorization immediately before execution start"
                ),
                "revocation_semantics": (
                    "append existing RiskAuthorization REVOKED event",
                    "preserve evaluations decisions orders trades and accounting",
                    "consumed authorization and existing execution facts "
                    "remain historical",
                    "CANCEL_OPEN_ORDERS routes to formal cancellation",
                    "CLOSE_POSITIONS is unsupported automation",
                ),
                "effective_timestamp_semantics": (
                    "switch semantic UTC timestamp controls availability boundary"
                ),
                "audit_requirements": (
                    "append policy provenance audit",
                    "retain switch correlation identity",
                    "exact retry idempotent and conflicting retry fail closed",
                ),
                "reason_taxonomy": ("KILL_SWITCH_STOP_NEW_ORDERS",),
                "created_at": created_at,
            },
            "policy_id",
            "policy_hash",
            NAMESPACES[0],
        )

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        _check(self, "policy_id", "policy_hash", NAMESPACES[0])
        return self


class KillSwitchActivationFact(DomainModel):
    switch_event_id: UUID
    mode: KillSwitch
    correlation_id: UUID
    effective_at: UtcDateTime
    authority: NonEmptyStr
    event_hash: Sha256Hex

    @classmethod
    def create(cls, **values: object) -> Self:
        return _finish(cls, values, "switch_event_id", "event_hash", NAMESPACES[1])

    @model_validator(mode="after")
    def validate_fact(self) -> Self:
        _check(self, "switch_event_id", "event_hash", NAMESPACES[1])
        return self


class RiskAuthorizationRevocationAuditRecord(DomainModel):
    audit_id: UUID
    authorization_id: UUID
    kill_switch_mode: KillSwitch
    switch_event_id: UUID
    correlation_id: UUID
    policy_id: UUID
    policy_version: NonEmptyStr
    policy_hash: Sha256Hex
    eligibility_before: Literal["AUTHORIZED_AVAILABLE"]
    resulting_status: Literal["REVOKED"]
    reason_code: Literal["KILL_SWITCH_STOP_NEW_ORDERS"]
    effective_at: UtcDateTime
    created_at: UtcDateTime
    record_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        authorization_id: UUID,
        fact: KillSwitchActivationFact,
        policy: KillSwitchAuthorizationRevocationPolicy,
        created_at: UtcDateTime,
    ) -> Self:
        if fact.mode is not KillSwitch.STOP_NEW_ORDERS:
            raise ValueError("only STOP_NEW_ORDERS revokes available authorization")
        return _finish(
            cls,
            {
                "authorization_id": authorization_id,
                "kill_switch_mode": fact.mode,
                "switch_event_id": fact.switch_event_id,
                "correlation_id": fact.correlation_id,
                "policy_id": policy.policy_id,
                "policy_version": policy.version,
                "policy_hash": policy.policy_hash,
                "eligibility_before": "AUTHORIZED_AVAILABLE",
                "resulting_status": "REVOKED",
                "reason_code": "KILL_SWITCH_STOP_NEW_ORDERS",
                "effective_at": fact.effective_at,
                "created_at": created_at,
            },
            "audit_id",
            "record_hash",
            NAMESPACES[2],
        )

    @model_validator(mode="after")
    def validate_record(self) -> Self:
        _check(self, "audit_id", "record_hash", NAMESPACES[2])
        return self


class PaperClosePositionsCapabilityDecision(DomainModel):
    decision_id: UUID
    capability_status: Literal["PAPER_CLOSE_POSITIONS_AUTOMATION_NOT_IMPLEMENTED"]
    implemented: Literal[False]
    supported_modes: tuple[KillSwitch, KillSwitch]
    unsupported_semantics: tuple[NonEmptyStr, ...]
    minimum_scope_restriction: Literal["AUTOMATED_CLOSE_POSITIONS_EXCLUDED"]
    blocking_classification: Literal["BLOCKS_FEATURE_SCOPE"]
    decision_hash: Sha256Hex

    @classmethod
    def create(cls) -> Self:
        return _finish(
            cls,
            {
                "capability_status": (
                    "PAPER_CLOSE_POSITIONS_AUTOMATION_NOT_IMPLEMENTED"
                ),
                "implemented": False,
                "supported_modes": (
                    KillSwitch.STOP_NEW_ORDERS,
                    KillSwitch.CANCEL_OPEN_ORDERS,
                ),
                "unsupported_semantics": (
                    "CLOSE_POSITIONS is not CANCEL_OPEN_ORDERS",
                    "operator cannot request unsupported automatic liquidation",
                    "no silent fallback or synthetic liquidation",
                ),
                "minimum_scope_restriction": "AUTOMATED_CLOSE_POSITIONS_EXCLUDED",
                "blocking_classification": "BLOCKS_FEATURE_SCOPE",
            },
            "decision_id",
            "decision_hash",
            NAMESPACES[3],
        )

    @model_validator(mode="after")
    def validate_decision(self) -> Self:
        _check(self, "decision_id", "decision_hash", NAMESPACES[3])
        return self


class OperationalPaperMarketDataAuthority(DomainModel):
    authority_id: UUID
    version: NonEmptyStr
    source_class: Literal[MarketSourceClass.OPERATIONAL_PAPER_FEED]
    environment: Literal["PAPER"]
    instrument_allowlist_hash: Sha256Hex
    schema_contract: tuple[NonEmptyStr, ...]
    timestamp_policy: NonEmptyStr
    freshness_policy: NonEmptyStr
    reconnect_policy: NonEmptyStr
    outage_policy: NonEmptyStr
    source_identity: NonEmptyStr
    provenance_hash: Sha256Hex
    authority_hash: Sha256Hex

    @classmethod
    def define_contract(
        cls,
        *,
        version: str,
        instrument_allowlist_hash: Sha256Hex,
        source_identity: str,
        provenance_hash: Sha256Hex,
    ) -> Self:
        return _finish(
            cls,
            {
                "version": version,
                "source_class": MarketSourceClass.OPERATIONAL_PAPER_FEED,
                "environment": "PAPER",
                "instrument_allowlist_hash": instrument_allowlist_hash,
                "schema_contract": (
                    "typed quote or bar schema",
                    "Decimal prices and quantities",
                    "timezone-aware source timestamp",
                ),
                "timestamp_policy": "source time monotonic per instrument",
                "freshness_policy": "versioned maximum age required",
                "reconnect_policy": (
                    "revalidate authority and freshness after reconnect"
                ),
                "outage_policy": "stop new matching and fail closed on stale data",
                "source_identity": source_identity,
                "provenance_hash": provenance_hash,
            },
            "authority_id",
            "authority_hash",
            NAMESPACES[4],
        )

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        _check(self, "authority_id", "authority_hash", NAMESPACES[4])
        return self


class PaperMarketFeedReadiness(DomainModel):
    readiness_id: UUID
    source_configured: bool
    source_class: MarketSourceClass | None
    source_reachable: bool
    authority_valid: bool
    schema_valid: bool
    freshness_valid: bool
    timestamp_valid: bool
    allowlist_valid: bool
    reconnect_ready: bool
    stale_data_behavior: Literal["FAIL_CLOSED_STOP_NEW_MATCHING"]
    status: FeedReadinessStatus
    readiness_hash: Sha256Hex

    @classmethod
    def evaluate(
        cls,
        *,
        authority: OperationalPaperMarketDataAuthority | None,
        source_reachable: bool = False,
        schema_valid: bool = False,
        freshness_valid: bool = False,
        timestamp_valid: bool = False,
        allowlist_valid: bool = False,
        reconnect_ready: bool = False,
    ) -> Self:
        configured = authority is not None
        checks = (
            source_reachable,
            schema_valid,
            freshness_valid,
            timestamp_valid,
            allowlist_valid,
            reconnect_ready,
        )
        status = (
            FeedReadinessStatus.READY
            if configured and all(checks)
            else FeedReadinessStatus.BLOCKED
            if configured
            else FeedReadinessStatus.NOT_CONFIGURED
        )
        return _finish(
            cls,
            {
                "source_configured": configured,
                "source_class": None if authority is None else authority.source_class,
                "source_reachable": source_reachable,
                "authority_valid": configured,
                "schema_valid": schema_valid,
                "freshness_valid": freshness_valid,
                "timestamp_valid": timestamp_valid,
                "allowlist_valid": allowlist_valid,
                "reconnect_ready": reconnect_ready,
                "stale_data_behavior": "FAIL_CLOSED_STOP_NEW_MATCHING",
                "status": status,
            },
            "readiness_id",
            "readiness_hash",
            NAMESPACES[5],
        )

    @model_validator(mode="after")
    def validate_readiness(self) -> Self:
        _check(self, "readiness_id", "readiness_hash", NAMESPACES[5])
        if self.source_class is MarketSourceClass.SYNTHETIC_ENGINEERING and (
            self.status is FeedReadinessStatus.READY
        ):
            raise ValueError("synthetic authority cannot satisfy operational readiness")
        return self


class PaperActivationInstrumentScope(DomainModel):
    scope_id: UUID
    version: NonEmptyStr
    instruments: tuple[NonEmptyStr, ...]
    exchanges: tuple[NonEmptyStr, ...]
    allowed_order_types: tuple[Literal["MARKET", "LIMIT"], Literal["MARKET", "LIMIT"]]
    allowed_tif: tuple[Literal["DAY"]]
    venue_identity: NonEmptyStr
    execution_policy_hash: Sha256Hex
    model_set_hash: Sha256Hex
    market_authority_hash: Sha256Hex
    status: InstrumentScopeStatus
    scope_hash: Sha256Hex

    @classmethod
    def not_configured(
        cls,
        *,
        version: str,
        venue_identity: str,
        execution_policy_hash: Sha256Hex,
        model_set_hash: Sha256Hex,
        market_authority_hash: Sha256Hex,
    ) -> Self:
        return _finish(
            cls,
            {
                "version": version,
                "instruments": (),
                "exchanges": (),
                "allowed_order_types": ("MARKET", "LIMIT"),
                "allowed_tif": ("DAY",),
                "venue_identity": venue_identity,
                "execution_policy_hash": execution_policy_hash,
                "model_set_hash": model_set_hash,
                "market_authority_hash": market_authority_hash,
                "status": InstrumentScopeStatus.INSTRUMENT_ALLOWLIST_NOT_CONFIGURED,
            },
            "scope_id",
            "scope_hash",
            NAMESPACES[6],
        )

    @model_validator(mode="after")
    def validate_scope(self) -> Self:
        _check(self, "scope_id", "scope_hash", NAMESPACES[6])
        configured = bool(self.instruments) and bool(self.exchanges)
        if configured != (self.status is InstrumentScopeStatus.CONFIGURED):
            raise ValueError("instrument scope configuration status differs")
        return self


class PaperGovernanceApprovalRecord(DomainModel):
    approval_id: UUID
    governance_version: NonEmptyStr
    target_environment: Literal["PAPER"]
    account_hash: Sha256Hex
    venue_hash: Sha256Hex
    execution_policy_hash: Sha256Hex
    model_set_hash: Sha256Hex
    market_authority_hash: Sha256Hex
    runtime_policy_hash: Sha256Hex
    instrument_scope_hash: Sha256Hex
    effective_from: UtcDateTime
    expires_at: UtcDateTime | None = None
    approver_ref: NonEmptyStr
    status: GovernanceLifecycle
    authority: Literal["SYNTHETIC_TEST_ONLY", "HUMAN_COMMAND_REQUIRED"]
    approval_hash: Sha256Hex
    created_at: UtcDateTime

    @classmethod
    def create_draft(cls, **values: object) -> Self:
        return _finish(
            cls,
            {
                **values,
                "target_environment": "PAPER",
                "status": GovernanceLifecycle.DRAFT,
                "authority": "HUMAN_COMMAND_REQUIRED",
            },
            "approval_id",
            "approval_hash",
            NAMESPACES[7],
        )

    @model_validator(mode="after")
    def validate_approval(self) -> Self:
        _check(self, "approval_id", "approval_hash", NAMESPACES[7])
        if self.expires_at and self.expires_at <= self.effective_from:
            raise ValueError("approval expiry must follow effective time")
        return self


class PaperGovernanceApprovalEvent(DomainModel):
    event_id: UUID
    approval_id: UUID
    sequence: int = Field(gt=0)
    event_type: GovernanceEventType
    event_at: UtcDateTime
    actor_ref: NonEmptyStr
    reason: NonEmptyStr
    authority: Literal["SYNTHETIC_TEST_ONLY", "EXPLICIT_HUMAN_COMMAND"]
    event_hash: Sha256Hex

    @classmethod
    def create(cls, **values: object) -> Self:
        return _finish(cls, values, "event_id", "event_hash", NAMESPACES[8])

    @model_validator(mode="after")
    def validate_event(self) -> Self:
        _check(self, "event_id", "event_hash", NAMESPACES[8])
        return self


class PaperActivationAuthorityRecord(DomainModel):
    activation_id: UUID
    approval_id: UUID
    approval_hash: Sha256Hex
    instrument_scope_hash: Sha256Hex
    account_hash: Sha256Hex
    venue_hash: Sha256Hex
    execution_policy_hash: Sha256Hex
    model_set_hash: Sha256Hex
    market_authority_hash: Sha256Hex
    runtime_policy_hash: Sha256Hex
    effective_from: UtcDateTime
    expires_at: UtcDateTime | None = None
    state: ActivationAuthorityState
    approver_ref: NonEmptyStr
    activation_hash: Sha256Hex
    created_at: UtcDateTime

    @classmethod
    def create_draft(cls, **values: object) -> Self:
        requested = values.get("state", ActivationAuthorityState.DRAFT)
        if requested is ActivationAuthorityState.ACTIVE:
            raise ValueError("M6-01 prohibits ACTIVE activation authority")
        return _finish(
            cls,
            {**values, "state": requested},
            "activation_id",
            "activation_hash",
            NAMESPACES[9],
        )

    def authority_matches(self, approval: PaperGovernanceApprovalRecord) -> bool:
        return all(
            (
                self.approval_id == approval.approval_id,
                self.approval_hash == approval.approval_hash,
                self.instrument_scope_hash == approval.instrument_scope_hash,
                self.account_hash == approval.account_hash,
                self.venue_hash == approval.venue_hash,
                self.execution_policy_hash == approval.execution_policy_hash,
                self.model_set_hash == approval.model_set_hash,
                self.market_authority_hash == approval.market_authority_hash,
                self.runtime_policy_hash == approval.runtime_policy_hash,
            )
        )

    @model_validator(mode="after")
    def validate_activation(self) -> Self:
        _check(self, "activation_id", "activation_hash", NAMESPACES[9])
        if self.state is ActivationAuthorityState.ACTIVE:
            raise ValueError("M6-01 cannot create ACTIVE authority")
        return self


class PaperActivationDryRunV2(DomainModel):
    dry_run_id: UUID
    technical_ready: bool
    governance_ready: bool
    scope_ready: bool
    market_feed_ready: bool
    kill_switch_ready: bool
    blocker_codes: tuple[NonEmptyStr, ...]
    would_be_eligible_for_activation_review: bool
    actual_activation_allowed: Literal[False]
    paper_enabled: Literal[False]
    live_enabled: Literal[False]
    result_hash: Sha256Hex

    @classmethod
    def evaluate(
        cls,
        *,
        technical_ready: bool,
        approval: PaperGovernanceApprovalRecord | None,
        scope: PaperActivationInstrumentScope,
        feed: PaperMarketFeedReadiness,
        kill_switch_ready: bool,
        blockers: tuple[str, ...],
    ) -> Self:
        governance_ready = bool(
            approval and approval.status is GovernanceLifecycle.APPROVED
        )
        scope_ready = scope.status is InstrumentScopeStatus.CONFIGURED
        feed_ready = feed.status is FeedReadinessStatus.READY
        eligible = all(
            (
                technical_ready,
                governance_ready,
                scope_ready,
                feed_ready,
                kill_switch_ready,
                not blockers,
            )
        )
        return _finish(
            cls,
            {
                "technical_ready": technical_ready,
                "governance_ready": governance_ready,
                "scope_ready": scope_ready,
                "market_feed_ready": feed_ready,
                "kill_switch_ready": kill_switch_ready,
                "blocker_codes": blockers,
                "would_be_eligible_for_activation_review": eligible,
                "actual_activation_allowed": False,
                "paper_enabled": False,
                "live_enabled": False,
            },
            "dry_run_id",
            "result_hash",
            NAMESPACES[10],
        )

    @model_validator(mode="after")
    def validate_dry_run(self) -> Self:
        _check(self, "dry_run_id", "result_hash", NAMESPACES[10])
        return self


def _finish(
    model: type[_Model],
    values: dict[str, object],
    id_field: str,
    hash_field: str,
    namespace: UUID,
) -> _Model:
    provisional = cast(Any, model).model_construct(
        **{**values, id_field: UUID(int=0), hash_field: "0" * 64}
    )
    digest = portfolio_semantic_hash(
        cast(DomainModel, provisional).model_dump(
            mode="json", exclude={id_field, hash_field}
        )
    )
    return model.model_validate(
        {**values, id_field: uuid5(namespace, digest), hash_field: digest}
    )


def _check(value: DomainModel, id_field: str, hash_field: str, namespace: UUID) -> None:
    expected = portfolio_semantic_hash(
        value.model_dump(mode="json", exclude={id_field, hash_field})
    )
    if getattr(value, hash_field) != expected or getattr(value, id_field) != uuid5(
        namespace, expected
    ):
        raise ValueError(f"{hash_field} identity differs")
