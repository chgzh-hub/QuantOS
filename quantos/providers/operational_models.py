"""Shared identities for CN QMT-gateway and US Alpaca market-data feeds."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.execution.paper_feed_models import FeedInstrument, FeedSealedModel


class OperationalMarket(StrEnum):
    CN = "CN"
    US = "US"


class OperationalProvider(StrEnum):
    QMT_GATEWAY = "QMT_GATEWAY"
    ALPACA_MARKET_DATA = "ALPACA_MARKET_DATA"


class MappingStatus(StrEnum):
    TEST_ONLY = "TEST_ONLY"
    VALIDATION_PENDING = "VALIDATION_PENDING"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    APPROVED_FOR_SCOPE_CONFIGURATION = "APPROVED_FOR_SCOPE_CONFIGURATION"
    SUSPENDED = "SUSPENDED"
    REVOKED = "REVOKED"


class ProviderInstrumentMapping(FeedSealedModel):
    mapping_id: UUID = Field(default_factory=uuid4)
    version: NonEmptyStr
    provider: OperationalProvider
    provider_symbol: NonEmptyStr
    instrument: FeedInstrument
    market: OperationalMarket
    status: MappingStatus
    operator_reference: NonEmptyStr
    effective_from: UtcDateTime
    expires_at: UtcDateTime | None = None

    @model_validator(mode="after")
    def validate_mapping(self) -> Self:
        if self.expires_at is not None and self.expires_at <= self.effective_from:
            raise ValueError("PROVIDER_MAPPING_WINDOW_INVALID")
        if (
            self.market is OperationalMarket.CN
            and self.provider is not OperationalProvider.QMT_GATEWAY
        ):
            raise ValueError("PROVIDER_MAPPING_PROVIDER_MISMATCH")
        if (
            self.market is OperationalMarket.US
            and self.provider is not OperationalProvider.ALPACA_MARKET_DATA
        ):
            raise ValueError("PROVIDER_MAPPING_PROVIDER_MISMATCH")
        return self


class MappingErrorCode(StrEnum):
    NOT_FOUND = "PROVIDER_INSTRUMENT_MAPPING_NOT_FOUND"
    CONFLICT = "PROVIDER_INSTRUMENT_MAPPING_CONFLICT_CRITICAL"
    INACTIVE = "PROVIDER_INSTRUMENT_MAPPING_INACTIVE"
    PROVIDER_MISMATCH = "PROVIDER_INSTRUMENT_PROVIDER_MISMATCH"


class MappingError(RuntimeError):
    def __init__(self, code: MappingErrorCode) -> None:
        self.code = code
        super().__init__(code.value)


class ProviderInstrumentMappingCatalog:
    """Immutable in-process view loaded from durable mapping authority."""

    def __init__(self, mappings: tuple[ProviderInstrumentMapping, ...]) -> None:
        by_source: dict[tuple[OperationalProvider, str], ProviderInstrumentMapping] = {}
        by_instrument: dict[UUID, ProviderInstrumentMapping] = {}
        for mapping in mappings:
            source_key = (mapping.provider, mapping.provider_symbol)
            old_source = by_source.get(source_key)
            old_instrument = by_instrument.get(mapping.instrument.instrument_id)
            if (old_source is not None and old_source != mapping) or (
                old_instrument is not None and old_instrument != mapping
            ):
                raise MappingError(MappingErrorCode.CONFLICT)
            by_source[source_key] = mapping
            by_instrument[mapping.instrument.instrument_id] = mapping
        self._source = by_source
        self._instrument = by_instrument

    def source(
        self,
        provider: OperationalProvider,
        provider_symbol: str,
        now: UtcDateTime,
    ) -> ProviderInstrumentMapping:
        mapping = self._source.get((provider, provider_symbol))
        if mapping is None:
            raise MappingError(MappingErrorCode.NOT_FOUND)
        self._active(mapping, now)
        return mapping

    def instrument(
        self,
        instrument: FeedInstrument,
        provider: OperationalProvider,
        now: UtcDateTime,
    ) -> ProviderInstrumentMapping:
        mapping = self._instrument.get(instrument.instrument_id)
        if mapping is None:
            raise MappingError(MappingErrorCode.NOT_FOUND)
        if mapping.instrument != instrument or mapping.provider is not provider:
            raise MappingError(MappingErrorCode.PROVIDER_MISMATCH)
        self._active(mapping, now)
        return mapping

    @staticmethod
    def _active(mapping: ProviderInstrumentMapping, now: UtcDateTime) -> None:
        if (
            mapping.status
            not in {
                MappingStatus.TEST_ONLY,
                MappingStatus.APPROVED_FOR_SCOPE_CONFIGURATION,
            }
            or now < mapping.effective_from
            or (mapping.expires_at is not None and now >= mapping.expires_at)
        ):
            raise MappingError(MappingErrorCode.INACTIVE)


class ProviderOperationalStatus(StrEnum):
    CONTRACT_READY_CONFIGURATION_PENDING = "CONTRACT_READY_CONFIGURATION_PENDING"
    OPERATIONAL_PROVIDER_VALIDATED = "OPERATIONAL_PROVIDER_VALIDATED"
    DEGRADED = "DEGRADED"
    NOT_CONFIGURED = "NOT_CONFIGURED"


class MarketFeedReadinessV2(FeedSealedModel):
    market: OperationalMarket
    provider: OperationalProvider
    configured: bool
    connected: bool
    subscribed: bool
    fresh: bool
    sequence_valid: bool
    authority_valid: bool
    scope_valid: bool
    rule_authority_valid: bool
    real_provider_validated: bool
    operationally_ready: bool
    status: ProviderOperationalStatus
    reason_codes: tuple[NonEmptyStr, ...]

    @model_validator(mode="after")
    def readiness_is_derived(self) -> Self:
        expected = all(
            (
                self.configured,
                self.connected,
                self.subscribed,
                self.fresh,
                self.sequence_valid,
                self.authority_valid,
                self.scope_valid,
                self.rule_authority_valid,
                self.real_provider_validated,
            )
        )
        if self.operationally_ready != expected:
            raise ValueError("PROVIDER_READINESS_NOT_DERIVED")
        return self


class DualMarketReadiness(FeedSealedModel):
    cn: MarketFeedReadinessV2
    us: MarketFeedReadinessV2
    required_markets: tuple[OperationalMarket, ...]
    aggregate_ready: bool
    actual_activation_allowed: Literal[False] = False

    @model_validator(mode="after")
    def aggregate_is_conservative(self) -> Self:
        selected = {OperationalMarket.CN: self.cn, OperationalMarket.US: self.us}
        expected = bool(self.required_markets) and all(
            selected[market].operationally_ready for market in self.required_markets
        )
        if self.aggregate_ready != expected:
            raise ValueError("DUAL_MARKET_READINESS_NOT_DERIVED")
        return self


class GatewayAuditEvent(StrEnum):
    IDENTITY_ACCEPTED = "IDENTITY_ACCEPTED"
    HEARTBEAT_ACCEPTED = "HEARTBEAT_ACCEPTED"
    HEARTBEAT_REJECTED = "HEARTBEAT_REJECTED"
    MESSAGE_ACCEPTED = "MESSAGE_ACCEPTED"
    MESSAGE_REJECTED = "MESSAGE_REJECTED"
    RESTART_DETECTED = "RESTART_DETECTED"


class PaperGatewayAuditRecord(FeedSealedModel):
    audit_id: UUID = Field(default_factory=uuid4)
    gateway_hash: Sha256Hex
    event: GatewayAuditEvent
    timestamp: UtcDateTime
    message_hash: Sha256Hex | None = None
    reason_code: NonEmptyStr | None = None
    raw_payload_retained: Literal[False] = False


Sequence = Annotated[int, Field(ge=0, strict=True)]
