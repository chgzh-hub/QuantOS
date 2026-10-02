"""Explicit M5-02 paper market authority and execution economics models."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, Protocol, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.enums import OrderType, Side
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import SemanticVersion, Sha256Hex
from quantos.core.types import (
    NonEmptyStr,
    NonNegativeDecimal,
    UnitDecimal,
    UtcDateTime,
)
from quantos.execution.broker_fill import BrokerFillEvent
from quantos.execution.broker_submission import (
    BrokerAdapterIdentity,
    BrokerSubmissionRequest,
)
from quantos.execution.paper import (
    PaperErrorCode,
    PaperMarketState,
    PaperModelIdentity,
    PaperModelKind,
    PaperRandomnessPolicy,
    PaperSimulationError,
)
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.execution_handoff import ExecutionEnvironment

AUTHORITY_NS = UUID("08d82f41-10a2-51ee-9fa8-2271e0d40d32")
FRESHNESS_NS = UUID("1970c8d1-7794-5a4a-b3c7-0a2c81313943")
CONTEXT_NS = UUID("2b5249dc-4dab-52d6-8df4-787c3a65eb51")
SEQUENCE_NS = UUID("3c9dc2ae-4d45-5c8c-9933-b78538e7e862")
MODEL_SET_NS = UUID("4d4a48af-e9d4-5c9c-a1ce-70bbc91cb825")
POLICY_NS = UUID("5e83542c-7254-577e-b998-0baec295f78f")
SCENARIO_NS = UUID("6fa2c739-9fe6-5525-b797-e4f037a80d8c")
PROVENANCE_NS = UUID("70240dd2-cc25-576c-81aa-fc6e5d09c13c")
OUTCOME_NS = UUID("81bfeb5a-1aee-51da-b208-80645dd73ef4")

_Hashed = TypeVar("_Hashed", bound=DomainModel)


class PaperMarketSourceType(StrEnum):
    SYNTHETIC_QUOTE = "synthetic_quote"
    SYNTHETIC_BAR = "synthetic_bar"
    SYNTHETIC_REFERENCE_PRICE = "synthetic_reference_price"


class PaperAdjustmentSemantics(StrEnum):
    NONE = "none"


class PaperPriceSourcePolicy(StrEnum):
    QUOTE_REQUIRED = "quote_required"
    QUOTE_WITH_EXPLICIT_REFERENCE_FALLBACK = "quote_with_explicit_reference_fallback"
    CONSERVATIVE_BAR_TOUCH = "conservative_bar_touch"


class PaperCommissionUnit(StrEnum):
    ABSOLUTE_CURRENCY_PER_FILL = "absolute_currency_per_fill"
    PROPORTIONAL_NOTIONAL_RATE = "proportional_notional_rate"


class PaperExecutionModelErrorCode(StrEnum):
    PAPER_MARKET_AUTHORITY_MISMATCH = "PAPER_MARKET_AUTHORITY_MISMATCH"
    PAPER_MARKET_CONTEXT_STALE = "PAPER_MARKET_CONTEXT_STALE"
    PAPER_MARKET_CONTEXT_FROM_FUTURE = "PAPER_MARKET_CONTEXT_FROM_FUTURE"
    PAPER_QUOTE_INVALID = "PAPER_QUOTE_INVALID"
    PAPER_BAR_INVALID = "PAPER_BAR_INVALID"
    PAPER_MODEL_SET_MISMATCH = "PAPER_MODEL_SET_MISMATCH"
    PAPER_FILL_NOT_ELIGIBLE = "PAPER_FILL_NOT_ELIGIBLE"
    PAPER_FILL_QUANTITY_INVALID = "PAPER_FILL_QUANTITY_INVALID"
    PAPER_SLIPPAGE_MODEL_MISMATCH = "PAPER_SLIPPAGE_MODEL_MISMATCH"
    PAPER_EXECUTION_PRICE_INVALID = "PAPER_EXECUTION_PRICE_INVALID"
    PAPER_LIMIT_PRICE_VIOLATION = "PAPER_LIMIT_PRICE_VIOLATION"
    PAPER_TIME_ORDERING_INVALID = "PAPER_TIME_ORDERING_INVALID"
    PAPER_COMMISSION_INVALID = "PAPER_COMMISSION_INVALID"
    PAPER_LOOKAHEAD_DETECTED = "PAPER_LOOKAHEAD_DETECTED"
    PAPER_CONTEXT_SEQUENCE_INVALID = "PAPER_CONTEXT_SEQUENCE_INVALID"


class PaperExecutionModelError(RuntimeError):
    def __init__(self, code: PaperExecutionModelErrorCode | PaperErrorCode) -> None:
        self.code = code
        super().__init__(code.value)


class PaperMarketFreshnessPolicy(DomainModel):
    freshness_policy_id: UUID
    version: SemanticVersion
    max_age_seconds: int
    authority: Literal["SYNTHETIC_TEST_ONLY"]
    freshness_policy_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls, *, version: str, max_age_seconds: int
    ) -> PaperMarketFreshnessPolicy:
        if max_age_seconds < 0:
            raise ValueError("synthetic freshness seconds cannot be negative")
        return _finish(
            cls,
            {
                "version": version,
                "max_age_seconds": max_age_seconds,
                "authority": "SYNTHETIC_TEST_ONLY",
            },
            "freshness_policy",
            FRESHNESS_NS,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "freshness_policy", FRESHNESS_NS)
        return self


class PaperMarketDataAuthority(DomainModel):
    authority_id: UUID
    version: SemanticVersion
    source_type: PaperMarketSourceType
    allowed_instruments: tuple[NonEmptyStr, ...]
    market_data_schema_identity: NonEmptyStr
    timestamp_policy: Literal["EXPLICIT_UTC_MARKET_TIMESTAMP"]
    freshness_policy_hash: Sha256Hex
    adjustment_semantics: Literal[PaperAdjustmentSemantics.NONE]
    provenance_hash: Sha256Hex
    scope: Literal["ENGINEERING_ONLY_NO_PROVIDER"]
    authority_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls,
        *,
        version: str,
        source_type: PaperMarketSourceType,
        allowed_instruments: tuple[str, ...],
        market_data_schema_identity: str,
        freshness: PaperMarketFreshnessPolicy,
        provenance: dict[str, object],
    ) -> PaperMarketDataAuthority:
        if not allowed_instruments or len(set(allowed_instruments)) != len(
            allowed_instruments
        ):
            raise ValueError("allowed instruments must be nonempty and unique")
        return _finish(
            cls,
            {
                "version": version,
                "source_type": source_type,
                "allowed_instruments": allowed_instruments,
                "market_data_schema_identity": market_data_schema_identity,
                "timestamp_policy": "EXPLICIT_UTC_MARKET_TIMESTAMP",
                "freshness_policy_hash": freshness.freshness_policy_hash,
                "adjustment_semantics": PaperAdjustmentSemantics.NONE,
                "provenance_hash": portfolio_semantic_hash(provenance),
                "scope": "ENGINEERING_ONLY_NO_PROVIDER",
            },
            "authority",
            AUTHORITY_NS,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "authority", AUTHORITY_NS)
        return self


class PaperMarketContextV2(DomainModel):
    context_id: UUID
    instrument_id: NonEmptyStr
    symbol: NonEmptyStr
    exchange: NonEmptyStr
    market_timestamp: UtcDateTime
    received_timestamp: UtcDateTime
    sequence: int
    market_state: PaperMarketState
    source_type: PaperMarketSourceType
    reference_price: NonNegativeDecimal | None
    bid: NonNegativeDecimal | None
    ask: NonNegativeDecimal | None
    bid_size: NonNegativeDecimal | None
    ask_size: NonNegativeDecimal | None
    bar_open: NonNegativeDecimal | None
    bar_high: NonNegativeDecimal | None
    bar_low: NonNegativeDecimal | None
    bar_close: NonNegativeDecimal | None
    bar_volume: NonNegativeDecimal | None
    authority_hash: Sha256Hex
    freshness_policy_hash: Sha256Hex
    context_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        instrument_id: str,
        symbol: str,
        exchange: str,
        market_timestamp: datetime,
        received_timestamp: datetime,
        sequence: int,
        market_state: PaperMarketState,
        authority: PaperMarketDataAuthority,
        freshness: PaperMarketFreshnessPolicy,
        reference_price: Decimal | None = None,
        bid: Decimal | None = None,
        ask: Decimal | None = None,
        bid_size: Decimal | None = None,
        ask_size: Decimal | None = None,
        bar_open: Decimal | None = None,
        bar_high: Decimal | None = None,
        bar_low: Decimal | None = None,
        bar_close: Decimal | None = None,
        bar_volume: Decimal | None = None,
    ) -> PaperMarketContextV2:
        instrument_key = f"{symbol}@{exchange}"
        if instrument_key not in authority.allowed_instruments:
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_MARKET_AUTHORITY_MISMATCH
            )
        if authority.freshness_policy_hash != freshness.freshness_policy_hash:
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_MARKET_AUTHORITY_MISMATCH
            )
        return _finish(
            cls,
            {
                "instrument_id": instrument_id,
                "symbol": symbol,
                "exchange": exchange,
                "market_timestamp": market_timestamp,
                "received_timestamp": received_timestamp,
                "sequence": sequence,
                "market_state": market_state,
                "source_type": authority.source_type,
                "reference_price": reference_price,
                "bid": bid,
                "ask": ask,
                "bid_size": bid_size,
                "ask_size": ask_size,
                "bar_open": bar_open,
                "bar_high": bar_high,
                "bar_low": bar_low,
                "bar_close": bar_close,
                "bar_volume": bar_volume,
                "authority_hash": authority.authority_hash,
                "freshness_policy_hash": freshness.freshness_policy_hash,
            },
            "context",
            CONTEXT_NS,
        )

    @property
    def has_quote(self) -> bool:
        return self.bid is not None and self.ask is not None

    @property
    def has_bar(self) -> bool:
        return all(
            value is not None
            for value in (
                self.bar_open,
                self.bar_high,
                self.bar_low,
                self.bar_close,
                self.bar_volume,
            )
        )

    @model_validator(mode="after")
    def validate_context(self) -> Self:
        if self.sequence <= 0 or self.received_timestamp < self.market_timestamp:
            raise ValueError(
                PaperExecutionModelErrorCode.PAPER_TIME_ORDERING_INVALID.value
            )
        if self.reference_price is not None and self.reference_price <= 0:
            raise ValueError(
                PaperExecutionModelErrorCode.PAPER_EXECUTION_PRICE_INVALID.value
            )
        quote_values = (self.bid, self.ask, self.bid_size, self.ask_size)
        if any(value is not None for value in quote_values):
            if (
                not self.has_quote
                or (self.bid_size is None) != (self.ask_size is None)
                or (self.bid is not None and self.bid <= 0)
                or (self.ask is not None and self.ask <= 0)
            ):
                raise ValueError(PaperExecutionModelErrorCode.PAPER_QUOTE_INVALID.value)
            assert self.bid is not None and self.ask is not None
            if self.bid > self.ask:
                raise ValueError(PaperExecutionModelErrorCode.PAPER_QUOTE_INVALID.value)
        bar_values = (
            self.bar_open,
            self.bar_high,
            self.bar_low,
            self.bar_close,
            self.bar_volume,
        )
        if any(value is not None for value in bar_values):
            if not self.has_bar:
                raise ValueError(PaperExecutionModelErrorCode.PAPER_BAR_INVALID.value)
            assert self.bar_high is not None and self.bar_low is not None
            assert self.bar_open is not None and self.bar_close is not None
            if (
                min(self.bar_open, self.bar_high, self.bar_low, self.bar_close) <= 0
                or self.bar_high < max(self.bar_open, self.bar_close, self.bar_low)
                or self.bar_low > min(self.bar_open, self.bar_close, self.bar_high)
            ):
                raise ValueError(PaperExecutionModelErrorCode.PAPER_BAR_INVALID.value)
        required = {
            PaperMarketSourceType.SYNTHETIC_QUOTE: self.has_quote,
            PaperMarketSourceType.SYNTHETIC_BAR: self.has_bar,
            PaperMarketSourceType.SYNTHETIC_REFERENCE_PRICE: (
                self.reference_price is not None
            ),
        }
        if not required[self.source_type]:
            code = (
                PaperExecutionModelErrorCode.PAPER_QUOTE_INVALID
                if self.source_type is PaperMarketSourceType.SYNTHETIC_QUOTE
                else PaperExecutionModelErrorCode.PAPER_BAR_INVALID
                if self.source_type is PaperMarketSourceType.SYNTHETIC_BAR
                else PaperExecutionModelErrorCode.PAPER_EXECUTION_PRICE_INVALID
            )
            raise ValueError(code.value)
        _check(self, "context", CONTEXT_NS)
        return self


class PaperMarketContextSequence(DomainModel):
    sequence_id: UUID
    authority_hash: Sha256Hex
    context_hashes: tuple[Sha256Hex, ...]
    market_timestamps: tuple[UtcDateTime, ...]
    explicit_sequences: tuple[int, ...]
    sequence_hash: Sha256Hex

    @classmethod
    def create(
        cls, contexts: tuple[PaperMarketContextV2, ...]
    ) -> PaperMarketContextSequence:
        if not contexts:
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_CONTEXT_SEQUENCE_INVALID
            )
        authority = contexts[0].authority_hash
        if any(context.authority_hash != authority for context in contexts):
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_MARKET_AUTHORITY_MISMATCH
            )
        return _finish(
            cls,
            {
                "authority_hash": authority,
                "context_hashes": tuple(x.context_hash for x in contexts),
                "market_timestamps": tuple(x.market_timestamp for x in contexts),
                "explicit_sequences": tuple(x.sequence for x in contexts),
            },
            "sequence",
            SEQUENCE_NS,
        )

    @model_validator(mode="after")
    def validate_sequence(self) -> Self:
        expected = tuple(range(1, len(self.context_hashes) + 1))
        if (
            self.explicit_sequences != expected
            or len(set(self.context_hashes)) != len(self.context_hashes)
            or self.market_timestamps != tuple(sorted(self.market_timestamps))
        ):
            raise ValueError(
                PaperExecutionModelErrorCode.PAPER_CONTEXT_SEQUENCE_INVALID.value
            )
        _check(self, "sequence", SEQUENCE_NS)
        return self


class PaperFillModelV2(Protocol):
    identity: PaperModelIdentity

    def raw_price(
        self, *, request: BrokerSubmissionRequest, context: PaperMarketContextV2
    ) -> tuple[Decimal | None, str, str]: ...


class PaperSlippageModel(Protocol):
    identity: PaperModelIdentity

    def apply(self, *, side: Side, raw_price: Decimal) -> Decimal: ...


class PaperLatencyModelV2(Protocol):
    identity: PaperModelIdentity

    def accepted_at(self, request_time: datetime) -> datetime: ...

    def fill_at(self, *, accepted_at: datetime, market_time: datetime) -> datetime: ...

    def cancellation_at(self, request_time: datetime) -> datetime: ...


class PaperCommissionModel(Protocol):
    identity: PaperModelIdentity

    def calculate(self, *, quantity: Decimal, price: Decimal) -> Decimal: ...


class NoSlippageSyntheticModel:
    def __init__(self, *, version: str = "2.0.0") -> None:
        self.identity = PaperModelIdentity.create(
            kind=PaperModelKind.SLIPPAGE,
            model_name="NO_SLIPPAGE_SYNTHETIC_TEST_ONLY",
            version=version,
            configuration={"bps": "0", "authority": "synthetic-test-only"},
        )

    def apply(self, *, side: Side, raw_price: Decimal) -> Decimal:
        del side
        return raw_price


class FixedAdverseSlippageSyntheticModel:
    def __init__(self, *, bps: Decimal, version: str = "2.0.0") -> None:
        if bps < 0:
            raise ValueError("adverse synthetic bps cannot be negative")
        self.bps = bps
        self.identity = PaperModelIdentity.create(
            kind=PaperModelKind.SLIPPAGE,
            model_name="FIXED_ADVERSE_SLIPPAGE_SYNTHETIC_TEST_ONLY",
            version=version,
            configuration={"bps": str(bps), "authority": "synthetic-test-only"},
        )

    def apply(self, *, side: Side, raw_price: Decimal) -> Decimal:
        multiplier = Decimal("1") + (
            self.bps / Decimal("10000")
            if side is Side.BUY
            else -(self.bps / Decimal("10000"))
        )
        adjusted = raw_price * multiplier
        if adjusted <= 0:
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_EXECUTION_PRICE_INVALID
            )
        return adjusted


class FixedLatencySyntheticModelV2:
    def __init__(
        self,
        *,
        submission_ms: int,
        fill_ms: int,
        cancellation_ms: int,
        version: str = "2.0.0",
    ) -> None:
        if min(submission_ms, fill_ms, cancellation_ms) < 0:
            raise ValueError("synthetic latency cannot be negative")
        self.submission_ms = submission_ms
        self.fill_ms = fill_ms
        self.cancellation_ms = cancellation_ms
        self.identity = PaperModelIdentity.create(
            kind=PaperModelKind.LATENCY,
            model_name="FIXED_LATENCY_SYNTHETIC_TEST_ONLY",
            version=version,
            configuration={
                "submission_ms": submission_ms,
                "fill_ms": fill_ms,
                "cancellation_ms": cancellation_ms,
                "authority": "synthetic-test-only",
            },
        )

    def accepted_at(self, request_time: datetime) -> datetime:
        return request_time + timedelta(milliseconds=self.submission_ms)

    def fill_at(self, *, accepted_at: datetime, market_time: datetime) -> datetime:
        base = max(accepted_at, market_time)
        return base + timedelta(milliseconds=self.fill_ms)

    def cancellation_at(self, request_time: datetime) -> datetime:
        return request_time + timedelta(milliseconds=self.cancellation_ms)


class PaperCommissionModelV2:
    def __init__(
        self,
        *,
        unit: PaperCommissionUnit,
        value: Decimal,
        version: str = "2.0.0",
    ) -> None:
        if value < 0:
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_COMMISSION_INVALID
            )
        self.unit = unit
        self.value = value
        self.identity = PaperModelIdentity.create(
            kind=PaperModelKind.COMMISSION,
            model_name="PAPER_COMMISSION_MODEL_V2_SYNTHETIC_TEST_ONLY",
            version=version,
            configuration={
                "unit": unit.value,
                "value": str(value),
                "currency_assumption": "portfolio_base_currency",
            },
        )

    def calculate(self, *, quantity: Decimal, price: Decimal) -> Decimal:
        commission = (
            self.value
            if self.unit is PaperCommissionUnit.ABSOLUTE_CURRENCY_PER_FILL
            else quantity * price * self.value
        )
        if commission < 0:
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_COMMISSION_INVALID
            )
        return commission


class DeterministicPaperFillModelV2:
    def __init__(
        self,
        *,
        price_source_policy: PaperPriceSourcePolicy,
        version: str = "2.0.0",
    ) -> None:
        self.price_source_policy = price_source_policy
        self.identity = PaperModelIdentity.create(
            kind=PaperModelKind.FILL,
            model_name="DETERMINISTIC_PAPER_FILL_MODEL_V2_ENGINEERING_ONLY",
            version=version,
            configuration={
                "price_source_policy": price_source_policy.value,
                "bar_touch": "potentially_executable_no_fill",
                "quantity": "scenario_fraction_of_order",
            },
        )

    def raw_price(
        self, *, request: BrokerSubmissionRequest, context: PaperMarketContextV2
    ) -> tuple[Decimal | None, str, str]:
        if self.price_source_policy is PaperPriceSourcePolicy.CONSERVATIVE_BAR_TOUCH:
            if request.order_type is not OrderType.LIMIT or not context.has_bar:
                raise PaperExecutionModelError(
                    PaperExecutionModelErrorCode.PAPER_FILL_NOT_ELIGIBLE
                )
            assert request.limit_price is not None
            assert context.bar_low is not None and context.bar_high is not None
            touched = (
                context.bar_low <= request.limit_price
                if request.side is Side.BUY
                else context.bar_high >= request.limit_price
            )
            return (
                None,
                "bar_low" if request.side is Side.BUY else "bar_high",
                "POTENTIALLY_EXECUTABLE_NO_FILL" if touched else "NOT_EXECUTABLE",
            )
        if context.has_quote:
            price = context.ask if request.side is Side.BUY else context.bid
            assert price is not None
            return price, "ask" if request.side is Side.BUY else "bid", "QUOTE"
        if (
            self.price_source_policy
            is PaperPriceSourcePolicy.QUOTE_WITH_EXPLICIT_REFERENCE_FALLBACK
            and context.reference_price is not None
        ):
            return context.reference_price, "reference_price", "EXPLICIT_FALLBACK"
        raise PaperExecutionModelError(PaperExecutionModelErrorCode.PAPER_QUOTE_INVALID)


class PaperExecutionModelSet(DomainModel):
    model_set_id: UUID
    fill_model_hash: Sha256Hex
    slippage_model_hash: Sha256Hex
    latency_model_hash: Sha256Hex
    commission_model_hash: Sha256Hex
    randomness_policy_hash: Sha256Hex
    market_data_authority_hash: Sha256Hex
    composition_order: tuple[str, ...]
    environment: Literal[ExecutionEnvironment.SIMULATION]
    model_set_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        fill: PaperFillModelV2,
        slippage: PaperSlippageModel,
        latency: PaperLatencyModelV2,
        commission: PaperCommissionModel,
        randomness: PaperRandomnessPolicy,
        authority: PaperMarketDataAuthority,
    ) -> PaperExecutionModelSet:
        return _finish(
            cls,
            {
                "fill_model_hash": fill.identity.identity_hash,
                "slippage_model_hash": slippage.identity.identity_hash,
                "latency_model_hash": latency.identity.identity_hash,
                "commission_model_hash": commission.identity.identity_hash,
                "randomness_policy_hash": randomness.randomness_hash,
                "market_data_authority_hash": authority.authority_hash,
                "composition_order": (
                    "MarketContext",
                    "FillEligibility",
                    "FillQuantity",
                    "ExecutionPrice/Slippage",
                    "Latency",
                    "Commission",
                    "BrokerFillEvent",
                ),
                "environment": ExecutionEnvironment.SIMULATION,
            },
            "model_set",
            MODEL_SET_NS,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "model_set", MODEL_SET_NS)
        return self


class PaperExecutionPolicyV2(DomainModel):
    policy_id: UUID
    version: SemanticVersion
    base_policy_hash: Sha256Hex
    model_set_hash: Sha256Hex
    environment: Literal[ExecutionEnvironment.SIMULATION]
    lifecycle_status: Literal["TESTING"]
    limit_protection: Literal["VALIDATE_AND_FAIL"]
    paper_enabled: Literal[False]
    policy_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls, *, version: str, base_policy_hash: str, model_set: PaperExecutionModelSet
    ) -> PaperExecutionPolicyV2:
        return _finish(
            cls,
            {
                "version": version,
                "base_policy_hash": base_policy_hash,
                "model_set_hash": model_set.model_set_hash,
                "environment": ExecutionEnvironment.SIMULATION,
                "lifecycle_status": "TESTING",
                "limit_protection": "VALIDATE_AND_FAIL",
                "paper_enabled": False,
            },
            "policy",
            POLICY_NS,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "policy", POLICY_NS)
        return self


class PaperExecutionScenarioV2(DomainModel):
    scenario_id: UUID
    paper_account_hash: Sha256Hex
    venue_identity_hash: Sha256Hex
    policy_hash: Sha256Hex
    model_set_hash: Sha256Hex
    market_authority_hash: Sha256Hex
    context_sequence_hash: Sha256Hex
    randomness_policy_hash: Sha256Hex
    decision_time: UtcDateTime
    fill_fractions: tuple[UnitDecimal, ...]
    environment: Literal[ExecutionEnvironment.SIMULATION]
    scenario_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        paper_account_hash: str,
        venue_identity_hash: str,
        policy: PaperExecutionPolicyV2,
        model_set: PaperExecutionModelSet,
        sequence: PaperMarketContextSequence,
        randomness: PaperRandomnessPolicy,
        decision_time: datetime,
        fill_fractions: tuple[Decimal, ...],
    ) -> PaperExecutionScenarioV2:
        if len(fill_fractions) != len(sequence.context_hashes):
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_CONTEXT_SEQUENCE_INVALID
            )
        if sum(fill_fractions, Decimal("0")) > Decimal("1"):
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_FILL_QUANTITY_INVALID
            )
        return _finish(
            cls,
            {
                "paper_account_hash": paper_account_hash,
                "venue_identity_hash": venue_identity_hash,
                "policy_hash": policy.policy_hash,
                "model_set_hash": model_set.model_set_hash,
                "market_authority_hash": model_set.market_data_authority_hash,
                "context_sequence_hash": sequence.sequence_hash,
                "randomness_policy_hash": randomness.randomness_hash,
                "decision_time": decision_time,
                "fill_fractions": fill_fractions,
                "environment": ExecutionEnvironment.SIMULATION,
            },
            "scenario",
            SCENARIO_NS,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "scenario", SCENARIO_NS)
        return self


class PaperFillEconomicProvenance(DomainModel):
    provenance_id: UUID
    market_context_hash: Sha256Hex
    market_authority_hash: Sha256Hex
    model_set_hash: Sha256Hex
    scenario_hash: Sha256Hex
    fill_model_hash: Sha256Hex
    slippage_model_hash: Sha256Hex
    latency_model_hash: Sha256Hex
    commission_model_hash: Sha256Hex
    randomness_policy_hash: Sha256Hex
    market_field_used: NonEmptyStr
    quantity_reason: NonEmptyStr
    price_reason: NonEmptyStr
    time_reason: NonEmptyStr
    commission_reason: NonEmptyStr
    provenance_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "provenance", PROVENANCE_NS)
        return self


class PaperExecutionOutcomeV2(DomainModel):
    outcome_id: UUID
    eligible: bool
    reason_code: NonEmptyStr
    fill: BrokerFillEvent | None
    provenance: PaperFillEconomicProvenance
    outcome_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        if self.eligible != (self.fill is not None):
            raise ValueError("paper outcome fill eligibility differs")
        _check(self, "outcome", OUTCOME_NS)
        return self


class PaperExecutionModelValidator:
    def validate(
        self,
        *,
        request: BrokerSubmissionRequest,
        adapter: BrokerAdapterIdentity,
        context: PaperMarketContextV2,
        freshness: PaperMarketFreshnessPolicy,
        authority: PaperMarketDataAuthority,
        model_set: PaperExecutionModelSet,
        policy: PaperExecutionPolicyV2,
        scenario: PaperExecutionScenarioV2,
        sequence: PaperMarketContextSequence,
    ) -> None:
        if request.adapter_identity_hash != adapter.identity_hash:
            raise PaperExecutionModelError(PaperErrorCode.PAPER_VENUE_MISMATCH)
        if (
            context.authority_hash != authority.authority_hash
            or model_set.market_data_authority_hash != authority.authority_hash
            or scenario.market_authority_hash != authority.authority_hash
        ):
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_MARKET_AUTHORITY_MISMATCH
            )
        if (
            context.freshness_policy_hash != freshness.freshness_policy_hash
            or authority.freshness_policy_hash != freshness.freshness_policy_hash
        ):
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_MARKET_AUTHORITY_MISMATCH
            )
        if (
            policy.model_set_hash != model_set.model_set_hash
            or scenario.model_set_hash != model_set.model_set_hash
            or scenario.policy_hash != policy.policy_hash
        ):
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_MODEL_SET_MISMATCH
            )
        if (
            sequence.sequence_hash != scenario.context_sequence_hash
            or context.context_hash not in sequence.context_hashes
        ):
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_CONTEXT_SEQUENCE_INVALID
            )
        if context.market_timestamp > scenario.decision_time:
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_MARKET_CONTEXT_FROM_FUTURE
            )
        age = scenario.decision_time - context.market_timestamp
        if age.total_seconds() > freshness.max_age_seconds:
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_MARKET_CONTEXT_STALE
            )
        index = sequence.context_hashes.index(context.context_hash)
        if any(
            timestamp > scenario.decision_time
            for timestamp in sequence.market_timestamps[: index + 1]
        ):
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_LOOKAHEAD_DETECTED
            )


class PaperExecutionModelEngineV2:
    def __init__(
        self,
        *,
        fill_model: PaperFillModelV2,
        slippage_model: PaperSlippageModel,
        latency_model: PaperLatencyModelV2,
        commission_model: PaperCommissionModel,
        model_set: PaperExecutionModelSet,
    ) -> None:
        self.fill_model = fill_model
        self.slippage_model = slippage_model
        self.latency_model = latency_model
        self.commission_model = commission_model
        self.model_set = model_set

    def evaluate(
        self,
        *,
        request: BrokerSubmissionRequest,
        broker_order_id: str,
        adapter: BrokerAdapterIdentity,
        context: PaperMarketContextV2,
        freshness: PaperMarketFreshnessPolicy,
        authority: PaperMarketDataAuthority,
        policy: PaperExecutionPolicyV2,
        scenario: PaperExecutionScenarioV2,
        sequence: PaperMarketContextSequence,
        remaining_quantity: Decimal,
        fill_sequence: int,
    ) -> PaperExecutionOutcomeV2:
        PaperExecutionModelValidator().validate(
            request=request,
            adapter=adapter,
            context=context,
            freshness=freshness,
            authority=authority,
            model_set=self.model_set,
            policy=policy,
            scenario=scenario,
            sequence=sequence,
        )
        self._validate_model_hashes()
        if context.market_state is PaperMarketState.CLOSED:
            raise PaperSimulationError(PaperErrorCode.PAPER_MARKET_CLOSED)
        if context.market_state is PaperMarketState.HALTED:
            raise PaperSimulationError(PaperErrorCode.PAPER_MARKET_HALTED)
        if remaining_quantity <= 0 or remaining_quantity > request.quantity:
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_FILL_QUANTITY_INVALID
            )
        index = sequence.context_hashes.index(context.context_hash)
        fraction = scenario.fill_fractions[index]
        raw_price, field, source_reason = self.fill_model.raw_price(
            request=request, context=context
        )
        if raw_price is None or fraction == 0:
            return self._outcome(
                request=request,
                context=context,
                scenario=scenario,
                field=field,
                eligible=False,
                reason=source_reason,
                fill=None,
            )
        if request.order_type is OrderType.LIMIT:
            assert request.limit_price is not None
            eligible = (
                raw_price <= request.limit_price
                if request.side is Side.BUY
                else raw_price >= request.limit_price
            )
            if not eligible:
                return self._outcome(
                    request=request,
                    context=context,
                    scenario=scenario,
                    field=field,
                    eligible=False,
                    reason="LIMIT_NOT_EXECUTABLE",
                    fill=None,
                )
        quantity = request.quantity * fraction
        if quantity <= 0 or quantity > remaining_quantity:
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_FILL_QUANTITY_INVALID
            )
        price = self.slippage_model.apply(side=request.side, raw_price=raw_price)
        if price <= 0:
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_EXECUTION_PRICE_INVALID
            )
        if request.order_type is OrderType.LIMIT:
            assert request.limit_price is not None
            violates = (
                price > request.limit_price
                if request.side is Side.BUY
                else price < request.limit_price
            )
            if violates:
                raise PaperExecutionModelError(
                    PaperExecutionModelErrorCode.PAPER_LIMIT_PRICE_VIOLATION
                )
        accepted_at = self.latency_model.accepted_at(request.created_at)
        fill_at = self.latency_model.fill_at(
            accepted_at=accepted_at, market_time=context.market_timestamp
        )
        if accepted_at < request.created_at or fill_at < accepted_at:
            raise PaperExecutionModelError(
                PaperExecutionModelErrorCode.PAPER_TIME_ORDERING_INVALID
            )
        commission = self.commission_model.calculate(quantity=quantity, price=price)
        broker_fill_id = _broker_fill_id(
            request=request,
            broker_order_id=broker_order_id,
            context=context,
            model_set=self.model_set,
            scenario=scenario,
            fill_sequence=fill_sequence,
        )
        fill = BrokerFillEvent.create(
            adapter=adapter,
            client_order_id=request.client_order_id,
            broker_order_id=broker_order_id,
            broker_fill_id=broker_fill_id,
            order_id=request.order_id,
            symbol=request.symbol,
            side=request.side,
            fill_quantity=quantity,
            fill_price=price,
            commission=commission,
            fill_timestamp=fill_at,
            received_at=fill_at,
            broker_sequence=fill_sequence,
        )
        return self._outcome(
            request=request,
            context=context,
            scenario=scenario,
            field=field,
            eligible=True,
            reason=source_reason,
            fill=fill,
        )

    def _validate_model_hashes(self) -> None:
        checks = (
            (
                self.model_set.fill_model_hash,
                self.fill_model.identity.identity_hash,
                PaperExecutionModelErrorCode.PAPER_MODEL_SET_MISMATCH,
            ),
            (
                self.model_set.slippage_model_hash,
                self.slippage_model.identity.identity_hash,
                PaperExecutionModelErrorCode.PAPER_SLIPPAGE_MODEL_MISMATCH,
            ),
            (
                self.model_set.latency_model_hash,
                self.latency_model.identity.identity_hash,
                PaperErrorCode.PAPER_LATENCY_MODEL_MISMATCH,
            ),
            (
                self.model_set.commission_model_hash,
                self.commission_model.identity.identity_hash,
                PaperErrorCode.PAPER_COMMISSION_MODEL_MISMATCH,
            ),
        )
        for expected, actual, code in checks:
            if expected != actual:
                raise PaperExecutionModelError(code)

    def _outcome(
        self,
        *,
        request: BrokerSubmissionRequest,
        context: PaperMarketContextV2,
        scenario: PaperExecutionScenarioV2,
        field: str,
        eligible: bool,
        reason: str,
        fill: BrokerFillEvent | None,
    ) -> PaperExecutionOutcomeV2:
        provenance = _finish(
            PaperFillEconomicProvenance,
            {
                "market_context_hash": context.context_hash,
                "market_authority_hash": context.authority_hash,
                "model_set_hash": self.model_set.model_set_hash,
                "scenario_hash": scenario.scenario_hash,
                "fill_model_hash": self.model_set.fill_model_hash,
                "slippage_model_hash": self.model_set.slippage_model_hash,
                "latency_model_hash": self.model_set.latency_model_hash,
                "commission_model_hash": self.model_set.commission_model_hash,
                "randomness_policy_hash": self.model_set.randomness_policy_hash,
                "market_field_used": field,
                "quantity_reason": "SCENARIO_CONTEXT_FRACTION",
                "price_reason": reason,
                "time_reason": "EXPLICIT_MARKET_TIME_PLUS_VERSIONED_LATENCY",
                "commission_reason": "VERSIONED_COMMISSION_MODEL",
            },
            "provenance",
            PROVENANCE_NS,
        )
        return _finish(
            PaperExecutionOutcomeV2,
            {
                "eligible": eligible,
                "reason_code": reason,
                "fill": fill,
                "provenance": provenance,
            },
            "outcome",
            OUTCOME_NS,
        )


def _broker_fill_id(
    *,
    request: BrokerSubmissionRequest,
    broker_order_id: str,
    context: PaperMarketContextV2,
    model_set: PaperExecutionModelSet,
    scenario: PaperExecutionScenarioV2,
    fill_sequence: int,
) -> str:
    digest = portfolio_semantic_hash(
        {
            "request_hash": request.request_hash,
            "broker_order_id": broker_order_id,
            "context_hash": context.context_hash,
            "model_set_hash": model_set.model_set_hash,
            "scenario_hash": scenario.scenario_hash,
            "fill_sequence": fill_sequence,
        }
    )
    return f"paper-v2-fill-{digest[:24]}"


def _finish(
    model: type[_Hashed], values: dict[str, object], prefix: str, namespace: UUID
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
