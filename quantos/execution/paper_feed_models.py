"""Immutable operational-feed facts; no network or economic actions."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID, uuid4

from pydantic import BeforeValidator, Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.portfolio.models import portfolio_semantic_hash


def _exact(value: object) -> object:
    if isinstance(value, (float, bool)):
        raise ValueError("PAPER_FEED_SCHEMA_INVALID")
    return value


Price = Annotated[Decimal, BeforeValidator(_exact), Field(gt=0, allow_inf_nan=False)]
Size = Annotated[Decimal, BeforeValidator(_exact), Field(ge=0, allow_inf_nan=False)]


class FeedErrorCode(StrEnum):
    NOT_CONFIGURED = "PAPER_FEED_NOT_CONFIGURED"
    PROVIDER_MISMATCH = "PAPER_FEED_PROVIDER_MISMATCH"
    AUTHORITY_MISMATCH = "PAPER_FEED_AUTHORITY_MISMATCH"
    CONNECTION_FAILED = "PAPER_FEED_CONNECTION_FAILED"
    DISCONNECTED = "PAPER_FEED_DISCONNECTED"
    STALE = "PAPER_FEED_STALE"
    FUTURE_DATA = "PAPER_FEED_FUTURE_DATA"
    SCHEMA_INVALID = "PAPER_FEED_SCHEMA_INVALID"
    SEQUENCE_CONFLICT = "PAPER_FEED_SEQUENCE_CONFLICT"
    OUT_OF_ORDER = "PAPER_FEED_OUT_OF_ORDER"
    SCOPE_MISMATCH = "PAPER_FEED_SCOPE_MISMATCH"
    INSTRUMENT_NOT_ALLOWED = "PAPER_FEED_INSTRUMENT_NOT_ALLOWED"
    SEQUENCE_GAP = "PAPER_FEED_SEQUENCE_GAP"
    AUDIT_FAILURE = "PAPER_FEED_AUDIT_FAILURE"


class PaperFeedError(RuntimeError):
    def __init__(self, code: FeedErrorCode) -> None:
        self.code = code
        super().__init__(code.value)


class FeedSealedModel(DomainModel):
    """Canonical hash excludes only itself; reload rejects modified payloads."""

    content_hash: Sha256Hex | Literal[""] = ""

    @model_validator(mode="after")
    def seal(self) -> Self:
        expected = portfolio_semantic_hash(
            self.model_dump(mode="json", exclude={"content_hash"})
        )
        if self.content_hash and self.content_hash != expected:
            raise ValueError("PAPER_FEED_CONTENT_HASH_MISMATCH")
        object.__setattr__(self, "content_hash", expected)
        return self


class FeedInstrument(DomainModel):
    instrument_id: UUID
    symbol: NonEmptyStr
    exchange: NonEmptyStr


class PaperMarketDataProviderIdentity(FeedSealedModel):
    provider_id: NonEmptyStr
    provider_version: NonEmptyStr
    source_class: Literal["OPERATIONAL_PAPER_FEED"] = "OPERATIONAL_PAPER_FEED"
    environment: Literal["TEST_ONLY", "PAPER"]
    supported_instruments: tuple[FeedInstrument, ...]
    supported_schemas: tuple[Literal["QUOTE_V1", "BAR_V1"], ...]
    supported_timeframes: tuple[NonEmptyStr, ...]
    sequence_semantics: Literal["CONTIGUOUS_PER_INSTRUMENT_SCHEMA"] = (
        "CONTIGUOUS_PER_INSTRUMENT_SCHEMA"
    )

    @property
    def capability_hash(self) -> str:
        return self.content_hash

    @model_validator(mode="after")
    def capabilities(self) -> Self:
        if not self.supported_schemas or len(set(self.supported_instruments)) != len(
            self.supported_instruments
        ):
            raise ValueError("PAPER_FEED_SCHEMA_INVALID")
        return self


class AllowlistStatus(StrEnum):
    DRAFT = "DRAFT"
    READY_FOR_VALIDATION = "READY_FOR_VALIDATION"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    APPROVED_FOR_SCOPE_CONFIGURATION = "APPROVED_FOR_SCOPE_CONFIGURATION"
    SUSPENDED = "SUSPENDED"
    REVOKED = "REVOKED"


class PaperInstrumentAllowlist(FeedSealedModel):
    allowlist_id: UUID = Field(default_factory=uuid4)
    version: NonEmptyStr
    status: AllowlistStatus
    environment: Literal["TEST_ONLY", "PAPER"]
    instruments: tuple[FeedInstrument, ...]
    effective_from: UtcDateTime
    expires_at: UtcDateTime | None = None
    operator_reference: NonEmptyStr
    venue: Literal["INTERNAL_DURABLE_PAPER_VENUE"] = "INTERNAL_DURABLE_PAPER_VENUE"
    policy_hash: Sha256Hex
    model_hash: Sha256Hex
    order_types: tuple[Literal["MARKET", "LIMIT"], ...] = ("MARKET", "LIMIT")
    tif: Literal["DAY"] = "DAY"
    automated_close_positions: Literal[False] = False

    @model_validator(mode="after")
    def scope_valid(self) -> Self:
        if len(set(self.instruments)) != len(self.instruments):
            raise ValueError("duplicate scope instrument")
        if len({i.instrument_id for i in self.instruments}) != len(self.instruments):
            raise ValueError("ambiguous instrument identity")
        if self.expires_at is not None and self.expires_at <= self.effective_from:
            raise ValueError("invalid scope effective window")
        if self.status == AllowlistStatus.APPROVED_FOR_SCOPE_CONFIGURATION and (
            not self.instruments or not self.order_types
        ):
            raise ValueError("empty approved scope")
        return self


class PaperMarketFeedOutagePolicy(FeedSealedModel):
    version: NonEmptyStr
    disconnect_threshold_seconds: Annotated[int, Field(gt=0, strict=True)]
    stale_threshold_seconds: Annotated[int, Field(gt=0, strict=True)]
    reconnect_semantics: Literal["REVALIDATE_ALL_REQUIRE_FRESH_CONTIGUOUS_FACT"] = (
        "REVALIDATE_ALL_REQUIRE_FRESH_CONTIGUOUS_FACT"
    )
    allowed_degraded_states: tuple[Literal["RECOVERY_REQUIRED"], ...] = (
        "RECOVERY_REQUIRED",
    )
    execution_block_conditions: tuple[str, ...] = (
        "DISCONNECTED",
        "STALE",
        "INVALID",
        "FUTURE",
        "AUTHORITY",
        "GAP",
    )


class PaperFeedAuthorityBinding(FeedSealedModel):
    """Exact numerical policy binding extending M6-01's descriptive contract."""

    authority_hash: Sha256Hex
    provider_hash: Sha256Hex
    allowlist_hash: Sha256Hex
    outage_policy_hash: Sha256Hex


class OperationalMarketFact(FeedSealedModel):
    instrument: FeedInstrument
    timestamp: UtcDateTime
    received_at: UtcDateTime
    provider_hash: Sha256Hex
    authority_hash: Sha256Hex
    message_id: NonEmptyStr
    sequence: Annotated[int, Field(ge=0, strict=True)]
    source_hash: Sha256Hex

    @model_validator(mode="after")
    def event_time(self) -> Self:
        if self.timestamp > self.received_at:
            raise ValueError(FeedErrorCode.FUTURE_DATA.value)
        return self

    @property
    def message_payload_hash(self) -> str:
        # Reception is local transport metadata, not provider-message identity.
        return portfolio_semantic_hash(
            self.model_dump(mode="json", exclude={"content_hash", "received_at"})
        )


class OperationalPaperQuote(OperationalMarketFact):
    schema_id: Literal["QUOTE_V1"] = "QUOTE_V1"
    bid: Price
    ask: Price
    bid_size: Size | None = None
    ask_size: Size | None = None

    @model_validator(mode="after")
    def quote_valid(self) -> Self:
        if self.bid > self.ask:
            raise ValueError(FeedErrorCode.SCHEMA_INVALID.value)
        return self


class OperationalPaperBar(OperationalMarketFact):
    schema_id: Literal["BAR_V1"] = "BAR_V1"
    timeframe: NonEmptyStr
    open: Price
    high: Price
    low: Price
    close: Price
    volume: Size

    @model_validator(mode="after")
    def bar_valid(self) -> Self:
        if (
            not self.low
            <= min(self.open, self.close)
            <= max(self.open, self.close)
            <= self.high
        ):
            raise ValueError(FeedErrorCode.SCHEMA_INVALID.value)
        return self


MarketFact = OperationalPaperQuote | OperationalPaperBar


class FeedConnectionState(StrEnum):
    DISCONNECTED = "DISCONNECTED"
    CONNECTING = "CONNECTING"
    CONNECTED = "CONNECTED"
    DEGRADED = "DEGRADED"
    RECONNECTING = "RECONNECTING"
    FAILED = "FAILED"
    CLOSED = "CLOSED"


class PaperMarketFeedSession(FeedSealedModel):
    feed_session_id: UUID = Field(default_factory=uuid4)
    provider: PaperMarketDataProviderIdentity
    binding: PaperFeedAuthorityBinding
    connection_state: FeedConnectionState = FeedConnectionState.DISCONNECTED
    opened_at: UtcDateTime
    last_message_at: UtcDateTime | None = None
    last_healthy_at: UtcDateTime | None = None
    reconnect_count: Annotated[int, Field(ge=0)] = 0
    revision: Annotated[int, Field(ge=0)] = 0
    status: Literal["NOT_READY", "READY", "RECOVERY_REQUIRED", "CLOSED"] = "NOT_READY"
    subscriptions: tuple[FeedInstrument, ...] = ()


class FeedEvent(StrEnum):
    CONNECT_REQUESTED = "CONNECT_REQUESTED"
    CONNECTED = "CONNECTED"
    SUBSCRIBED = "SUBSCRIBED"
    DATA_ACCEPTED = "DATA_ACCEPTED"
    DATA_REJECTED = "DATA_REJECTED"
    STALE_DETECTED = "STALE_DETECTED"
    DISCONNECTED = "DISCONNECTED"
    RECONNECTING = "RECONNECTING"
    RECONNECTED = "RECONNECTED"
    CLOSED = "CLOSED"


class PaperMarketFeedAuditRecord(FeedSealedModel):
    audit_id: UUID = Field(default_factory=uuid4)
    feed_session_id: UUID
    revision: Annotated[int, Field(gt=0)]
    provider_hash: Sha256Hex
    binding: PaperFeedAuthorityBinding
    event: FeedEvent
    previous_session_hash: Sha256Hex
    session_hash: Sha256Hex
    before_health: FeedConnectionState
    after_health: FeedConnectionState
    before_readiness: NonEmptyStr
    after_readiness: NonEmptyStr
    timestamp: UtcDateTime
    reason: FeedErrorCode | None = None
    fact: MarketFact | None = Field(default=None, discriminator="schema_id")


class PaperMarketFeedRecoveryPlan(FeedSealedModel):
    session: PaperMarketFeedSession
    last_valid_fact: MarketFact | None = Field(default=None, discriminator="schema_id")
    gap_state: Literal["UNKNOWN", "GAP", "NO_KNOWN_GAP"]
    reconnect_required: Literal[True] = True
    subscription_restore_required: Literal[True] = True
    execution_blocked: Literal[True] = True


class OperationalPaperMarketContext(FeedSealedModel):
    """Explicit operational context, never relabeled as M5 synthetic authority.

    Matching must reacquire this through the feed guard; this milestone does not
    wire it into a venue or grant an execution authorization.
    """

    fact: MarketFact = Field(discriminator="schema_id")
    binding: PaperFeedAuthorityBinding
    feed_session_id: UUID
    session_revision: int
    environment: Literal["TEST_ONLY", "PAPER"]
    validated_at: UtcDateTime
    actual_activation_allowed: Literal[False] = False


class PaperInstrumentScopeValidator:
    @staticmethod
    def validate(
        scope: PaperInstrumentAllowlist | None,
        provider: PaperMarketDataProviderIdentity,
        binding: PaperFeedAuthorityBinding,
        policy: PaperMarketFeedOutagePolicy,
        now: UtcDateTime,
        instrument: FeedInstrument,
        *,
        order_type: str = "MARKET",
        tif: str = "DAY",
        venue: str = "INTERNAL_DURABLE_PAPER_VENUE",
        execution_policy_hash: str,
        model_hash: str,
        market_authority_hash: str,
    ) -> None:
        if scope is None:
            raise PaperFeedError(FeedErrorCode.NOT_CONFIGURED)
        # Revalidate even objects produced via model_copy/model_construct.
        scope = PaperInstrumentAllowlist.model_validate_json(scope.model_dump_json())
        if provider.content_hash != binding.provider_hash:
            raise PaperFeedError(FeedErrorCode.PROVIDER_MISMATCH)
        if market_authority_hash != binding.authority_hash:
            raise PaperFeedError(FeedErrorCode.AUTHORITY_MISMATCH)
        if policy.content_hash != binding.outage_policy_hash:
            raise PaperFeedError(FeedErrorCode.AUTHORITY_MISMATCH)
        if (
            scope.content_hash != binding.allowlist_hash
            or scope.environment != provider.environment
            or scope.status != AllowlistStatus.APPROVED_FOR_SCOPE_CONFIGURATION
            or now < scope.effective_from
            or (scope.expires_at is not None and now >= scope.expires_at)
            or order_type not in scope.order_types
            or tif != scope.tif
            or venue != scope.venue
            or execution_policy_hash != scope.policy_hash
            or model_hash != scope.model_hash
        ):
            raise PaperFeedError(FeedErrorCode.SCOPE_MISMATCH)
        if instrument not in scope.instruments:
            raise PaperFeedError(FeedErrorCode.INSTRUMENT_NOT_ALLOWED)
        if any(i not in provider.supported_instruments for i in scope.instruments):
            raise PaperFeedError(FeedErrorCode.SCOPE_MISMATCH)


def is_stale(
    fact: MarketFact, now: UtcDateTime, policy: PaperMarketFeedOutagePolicy
) -> bool:
    return now - fact.timestamp > timedelta(seconds=policy.stale_threshold_seconds)
