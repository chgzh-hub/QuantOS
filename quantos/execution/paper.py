"""Deterministic, SIMULATION-only paper venue foundation for M5-01."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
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
    PositiveDecimal,
    UnitDecimal,
    UtcDateTime,
)
from quantos.execution.broker_cancellation import (
    BrokerCancellationAdapter,
    BrokerCancelRequest,
    BrokerCancelResult,
    BrokerOrderState,
    BrokerOrderStatusReport,
    CancelAdapterCallError,
    CancelErrorCode,
    CancelResultStatus,
)
from quantos.execution.broker_fill import BrokerFillEvent
from quantos.execution.broker_submission import (
    BrokerAdapterIdentity,
    BrokerLookupStatus,
    BrokerStatusLookup,
    BrokerSubmissionRequest,
    BrokerSubmissionResult,
    BrokerSubmissionStatus,
)
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.execution_handoff import ExecutionEnvironment

VENUE_NS = UUID("16c8ec54-2805-5a4d-b164-0b2b095f48e4")
ACCOUNT_NS = UUID("1f16ad0a-01ef-5745-b87b-9e19fb3e2d65")
MODEL_NS = UUID("2f52660a-6bec-567a-a2ec-f68669aec609")
RANDOMNESS_NS = UUID("361f2584-2323-599b-af22-e1d71698b725")
MARKET_NS = UUID("479b82f8-47a7-5ea9-bb65-e85e426b8151")
POLICY_NS = UUID("53ca1c25-96b9-528f-a5f9-c3f8f966156c")
SCENARIO_NS = UUID("65ba0fab-f846-55e9-8ed9-b44f04628e89")
PROVENANCE_NS = UUID("7c382c28-c112-56aa-b7b4-2d959b98d641")
BATCH_NS = UUID("8bad491e-cbcd-50fc-be73-448d749e40bd")
AUDIT_NS = UUID("99b84122-fcf0-5301-ae86-f08758973a4c")

_Hashed = TypeVar("_Hashed", bound=DomainModel)


class PaperPolicyLifecycle(StrEnum):
    TESTING = "testing"


class PaperMarketState(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    HALTED = "halted"


class PaperRandomnessMode(StrEnum):
    DETERMINISTIC = "deterministic"
    SEEDED = "seeded"


class PaperSubmissionBehavior(StrEnum):
    ACCEPT = "accept"
    REJECT = "reject"


class PaperFillBehavior(StrEnum):
    FULL_FILL = "full_fill"
    NO_FILL = "no_fill"
    PARTIAL_FILL = "partial_fill"
    MULTI_PARTIAL_FILL = "multi_partial_fill"


class PaperVenueOrderStatus(StrEnum):
    OPEN = "open"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"


class PaperModelKind(StrEnum):
    FILL = "fill"
    SLIPPAGE = "slippage"
    LATENCY = "latency"
    COMMISSION = "commission"


class PaperErrorCode(StrEnum):
    PAPER_POLICY_MISMATCH = "PAPER_POLICY_MISMATCH"
    PAPER_ACCOUNT_MISMATCH = "PAPER_ACCOUNT_MISMATCH"
    PAPER_VENUE_MISMATCH = "PAPER_VENUE_MISMATCH"
    PAPER_MARKET_CONTEXT_MISSING = "PAPER_MARKET_CONTEXT_MISSING"
    PAPER_MARKET_CLOSED = "PAPER_MARKET_CLOSED"
    PAPER_MARKET_HALTED = "PAPER_MARKET_HALTED"
    PAPER_REFERENCE_PRICE_INVALID = "PAPER_REFERENCE_PRICE_INVALID"
    PAPER_FILL_MODEL_MISMATCH = "PAPER_FILL_MODEL_MISMATCH"
    PAPER_LATENCY_MODEL_MISMATCH = "PAPER_LATENCY_MODEL_MISMATCH"
    PAPER_COMMISSION_MODEL_MISMATCH = "PAPER_COMMISSION_MODEL_MISMATCH"
    PAPER_SCENARIO_IDENTITY_CONFLICT = "PAPER_SCENARIO_IDENTITY_CONFLICT"
    PAPER_RANDOMNESS_POLICY_INVALID = "PAPER_RANDOMNESS_POLICY_INVALID"
    PAPER_ENVIRONMENT_NOT_AUTHORIZED = "PAPER_ENVIRONMENT_NOT_AUTHORIZED"
    PAPER_ADAPTER_STATE_CONFLICT = "PAPER_ADAPTER_STATE_CONFLICT"


class PaperSimulationError(RuntimeError):
    def __init__(self, code: PaperErrorCode) -> None:
        self.code = code
        super().__init__(code.value)


class PaperVenueIdentity(DomainModel):
    venue_id: UUID
    venue_name: NonEmptyStr
    adapter_id: NonEmptyStr
    adapter_version: SemanticVersion
    environment: Literal[ExecutionEnvironment.SIMULATION]
    authority: Literal["ENGINEERING_SIMULATION_ONLY"]
    venue_hash: Sha256Hex

    @classmethod
    def create(
        cls, *, venue_name: str, adapter_id: str, adapter_version: str
    ) -> PaperVenueIdentity:
        return _finish(
            cls,
            {
                "venue_name": venue_name,
                "adapter_id": adapter_id,
                "adapter_version": adapter_version,
                "environment": ExecutionEnvironment.SIMULATION,
                "authority": "ENGINEERING_SIMULATION_ONLY",
            },
            "venue",
            VENUE_NS,
        )

    def broker_adapter_identity(self) -> BrokerAdapterIdentity:
        return BrokerAdapterIdentity.create_paper(
            adapter_id=self.adapter_id, version=self.adapter_version
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "venue", VENUE_NS)
        return self


class PaperAccount(DomainModel):
    paper_account_id: UUID
    venue_identity_hash: Sha256Hex
    base_currency: NonEmptyStr
    account_label: NonEmptyStr
    created_at: UtcDateTime
    authority: Literal["OPAQUE_IDENTITY_ONLY_NOT_CASH_AUTHORITY"]
    account_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        venue: PaperVenueIdentity,
        base_currency: str,
        account_label: str,
        created_at: datetime,
    ) -> PaperAccount:
        return _finish(
            cls,
            {
                "venue_identity_hash": venue.venue_hash,
                "base_currency": base_currency.upper(),
                "account_label": account_label,
                "created_at": created_at,
                "authority": "OPAQUE_IDENTITY_ONLY_NOT_CASH_AUTHORITY",
            },
            "account",
            ACCOUNT_NS,
            id_field="paper_account_id",
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "account", ACCOUNT_NS, id_field="paper_account_id")
        return self


class PaperModelIdentity(DomainModel):
    model_id: UUID
    kind: PaperModelKind
    model_name: NonEmptyStr
    version: SemanticVersion
    configuration_hash: Sha256Hex
    authority: Literal["SYNTHETIC_TEST_ONLY"]
    identity_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        kind: PaperModelKind,
        model_name: str,
        version: str,
        configuration: dict[str, object],
    ) -> PaperModelIdentity:
        return _finish(
            cls,
            {
                "kind": kind,
                "model_name": model_name,
                "version": version,
                "configuration_hash": portfolio_semantic_hash(configuration),
                "authority": "SYNTHETIC_TEST_ONLY",
            },
            "identity",
            MODEL_NS,
            id_field="model_id",
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "identity", MODEL_NS, id_field="model_id")
        return self


class PaperRandomnessPolicy(DomainModel):
    randomness_policy_id: UUID
    mode: PaperRandomnessMode
    seed: int | None
    model_version: SemanticVersion
    scenario_identity: NonEmptyStr | None
    randomness_hash: Sha256Hex

    @classmethod
    def deterministic(cls, *, model_version: str = "1.0.0") -> PaperRandomnessPolicy:
        return _finish(
            cls,
            {
                "mode": PaperRandomnessMode.DETERMINISTIC,
                "seed": None,
                "model_version": model_version,
                "scenario_identity": None,
            },
            "randomness",
            RANDOMNESS_NS,
            id_field="randomness_policy_id",
        )

    @classmethod
    def seeded(
        cls, *, seed: int, model_version: str, scenario_identity: str
    ) -> PaperRandomnessPolicy:
        return _finish(
            cls,
            {
                "mode": PaperRandomnessMode.SEEDED,
                "seed": seed,
                "model_version": model_version,
                "scenario_identity": scenario_identity,
            },
            "randomness",
            RANDOMNESS_NS,
            id_field="randomness_policy_id",
        )

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        seeded = self.mode is PaperRandomnessMode.SEEDED
        if seeded != (self.seed is not None and self.scenario_identity is not None):
            raise ValueError(PaperErrorCode.PAPER_RANDOMNESS_POLICY_INVALID.value)
        _check(
            self,
            "randomness",
            RANDOMNESS_NS,
            id_field="randomness_policy_id",
        )
        return self


class PaperMarketContext(DomainModel):
    context_id: UUID
    instrument_identity: NonEmptyStr
    symbol: NonEmptyStr
    exchange: NonEmptyStr
    timestamp: UtcDateTime
    market_state: PaperMarketState
    reference_price: PositiveDecimal | None
    bid: PositiveDecimal | None
    ask: PositiveDecimal | None
    bar_context_hash: Sha256Hex | None
    source_identity: NonEmptyStr
    authority: Literal["SYNTHETIC_DETERMINISTIC_CONTEXT_ONLY"]
    context_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        instrument_identity: str,
        symbol: str,
        exchange: str,
        timestamp: datetime,
        market_state: PaperMarketState,
        reference_price: Decimal | None,
        source_identity: str,
        bid: Decimal | None = None,
        ask: Decimal | None = None,
        bar_context_hash: str | None = None,
    ) -> PaperMarketContext:
        return _finish(
            cls,
            {
                "instrument_identity": instrument_identity,
                "symbol": symbol,
                "exchange": exchange,
                "timestamp": timestamp,
                "market_state": market_state,
                "reference_price": reference_price,
                "bid": bid,
                "ask": ask,
                "bar_context_hash": bar_context_hash,
                "source_identity": source_identity,
                "authority": "SYNTHETIC_DETERMINISTIC_CONTEXT_ONLY",
            },
            "context",
            MARKET_NS,
        )

    @model_validator(mode="after")
    def validate_context(self) -> Self:
        if (self.bid is None) != (self.ask is None):
            raise ValueError("bid and ask must be provided together")
        if self.bid is not None and self.ask is not None and self.bid > self.ask:
            raise ValueError("bid must not exceed ask")
        _check(self, "context", MARKET_NS)
        return self


class PaperExecutionPolicy(DomainModel):
    policy_id: UUID
    version: SemanticVersion
    lifecycle_status: Literal[PaperPolicyLifecycle.TESTING]
    venue_identity_hash: Sha256Hex
    environment: Literal[ExecutionEnvironment.SIMULATION]
    supported_order_types: tuple[OrderType, ...]
    fill_model_identity_hash: Sha256Hex
    latency_model_identity_hash: Sha256Hex
    commission_model_identity_hash: Sha256Hex
    market_context_policy_identity: NonEmptyStr
    randomness_policy_hash: Sha256Hex
    cancellation_semantics_identity: NonEmptyStr
    authority: Literal["ENGINEERING_ONLY_PAPER_DISABLED"]
    policy_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls,
        *,
        version: str,
        venue: PaperVenueIdentity,
        fill_model: PaperModelIdentity,
        latency_model: PaperModelIdentity,
        commission_model: PaperModelIdentity,
        randomness: PaperRandomnessPolicy,
        market_context_policy_identity: str,
        cancellation_semantics_identity: str,
    ) -> PaperExecutionPolicy:
        if (
            fill_model.kind is not PaperModelKind.FILL
            or latency_model.kind is not PaperModelKind.LATENCY
            or commission_model.kind is not PaperModelKind.COMMISSION
        ):
            raise PaperSimulationError(PaperErrorCode.PAPER_POLICY_MISMATCH)
        return _finish(
            cls,
            {
                "version": version,
                "lifecycle_status": PaperPolicyLifecycle.TESTING,
                "venue_identity_hash": venue.venue_hash,
                "environment": ExecutionEnvironment.SIMULATION,
                "supported_order_types": (OrderType.MARKET, OrderType.LIMIT),
                "fill_model_identity_hash": fill_model.identity_hash,
                "latency_model_identity_hash": latency_model.identity_hash,
                "commission_model_identity_hash": commission_model.identity_hash,
                "market_context_policy_identity": market_context_policy_identity,
                "randomness_policy_hash": randomness.randomness_hash,
                "cancellation_semantics_identity": cancellation_semantics_identity,
                "authority": "ENGINEERING_ONLY_PAPER_DISABLED",
            },
            "policy",
            POLICY_NS,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "policy", POLICY_NS)
        return self


class PaperExecutionScenario(DomainModel):
    scenario_id: UUID
    paper_account_hash: Sha256Hex
    venue_identity_hash: Sha256Hex
    execution_policy_hash: Sha256Hex
    fill_model_hash: Sha256Hex
    latency_model_hash: Sha256Hex
    commission_model_hash: Sha256Hex
    randomness_policy_hash: Sha256Hex
    market_context_authority: NonEmptyStr
    submission_behavior: PaperSubmissionBehavior
    fill_behavior: PaperFillBehavior
    fill_fractions: tuple[UnitDecimal, ...]
    fixture_timestamp: UtcDateTime
    environment: Literal[ExecutionEnvironment.SIMULATION]
    scenario_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        account: PaperAccount,
        venue: PaperVenueIdentity,
        policy: PaperExecutionPolicy,
        fill_model: PaperModelIdentity,
        latency_model: PaperModelIdentity,
        commission_model: PaperModelIdentity,
        randomness: PaperRandomnessPolicy,
        market_context_authority: str,
        submission_behavior: PaperSubmissionBehavior,
        fill_behavior: PaperFillBehavior,
        fill_fractions: tuple[Decimal, ...],
        fixture_timestamp: datetime,
    ) -> PaperExecutionScenario:
        return _finish(
            cls,
            {
                "paper_account_hash": account.account_hash,
                "venue_identity_hash": venue.venue_hash,
                "execution_policy_hash": policy.policy_hash,
                "fill_model_hash": fill_model.identity_hash,
                "latency_model_hash": latency_model.identity_hash,
                "commission_model_hash": commission_model.identity_hash,
                "randomness_policy_hash": randomness.randomness_hash,
                "market_context_authority": market_context_authority,
                "submission_behavior": submission_behavior,
                "fill_behavior": fill_behavior,
                "fill_fractions": fill_fractions,
                "fixture_timestamp": fixture_timestamp,
                "environment": ExecutionEnvironment.SIMULATION,
            },
            "scenario",
            SCENARIO_NS,
        )

    @model_validator(mode="after")
    def validate_scenario(self) -> Self:
        total = sum(self.fill_fractions, Decimal("0"))
        valid = {
            PaperFillBehavior.FULL_FILL: self.fill_fractions == (Decimal("1"),),
            PaperFillBehavior.NO_FILL: not self.fill_fractions,
            PaperFillBehavior.PARTIAL_FILL: (
                len(self.fill_fractions) == 1 and Decimal("0") < total < Decimal("1")
            ),
            PaperFillBehavior.MULTI_PARTIAL_FILL: (
                len(self.fill_fractions) >= 2
                and all(value > 0 for value in self.fill_fractions)
                and total <= Decimal("1")
            ),
        }
        if not valid[self.fill_behavior]:
            raise ValueError("paper fill fractions differ from fill behavior")
        if (
            self.submission_behavior is PaperSubmissionBehavior.REJECT
            and self.fill_behavior is not PaperFillBehavior.NO_FILL
        ):
            raise ValueError("rejected submission cannot produce fills")
        _check(self, "scenario", SCENARIO_NS)
        return self


class PaperExecutionProvenance(DomainModel):
    provenance_id: UUID
    scenario_hash: Sha256Hex
    paper_account_hash: Sha256Hex
    venue_identity_hash: Sha256Hex
    execution_policy_hash: Sha256Hex
    market_context_hash: Sha256Hex
    fill_model_hash: Sha256Hex
    latency_model_hash: Sha256Hex
    commission_model_hash: Sha256Hex
    randomness_policy_hash: Sha256Hex
    adapter_identity_hash: Sha256Hex
    adapter_version: SemanticVersion
    provenance_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        scenario: PaperExecutionScenario,
        context: PaperMarketContext,
        adapter: BrokerAdapterIdentity,
    ) -> PaperExecutionProvenance:
        return _finish(
            cls,
            {
                "scenario_hash": scenario.scenario_hash,
                "paper_account_hash": scenario.paper_account_hash,
                "venue_identity_hash": scenario.venue_identity_hash,
                "execution_policy_hash": scenario.execution_policy_hash,
                "market_context_hash": context.context_hash,
                "fill_model_hash": scenario.fill_model_hash,
                "latency_model_hash": scenario.latency_model_hash,
                "commission_model_hash": scenario.commission_model_hash,
                "randomness_policy_hash": scenario.randomness_policy_hash,
                "adapter_identity_hash": adapter.identity_hash,
                "adapter_version": adapter.version,
            },
            "provenance",
            PROVENANCE_NS,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "provenance", PROVENANCE_NS)
        return self


class PaperFillBatch(DomainModel):
    batch_id: UUID
    broker_order_id: NonEmptyStr
    request_hash: Sha256Hex
    fills: tuple[BrokerFillEvent, ...]
    provenance: PaperExecutionProvenance
    result_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        broker_order_id: str,
        request: BrokerSubmissionRequest,
        fills: tuple[BrokerFillEvent, ...],
        provenance: PaperExecutionProvenance,
    ) -> PaperFillBatch:
        return _finish(
            cls,
            {
                "broker_order_id": broker_order_id,
                "request_hash": request.request_hash,
                "fills": fills,
                "provenance": provenance,
            },
            "result",
            BATCH_NS,
            id_field="batch_id",
        )

    @model_validator(mode="after")
    def validate_batch(self) -> Self:
        if any(fill.broker_order_id != self.broker_order_id for fill in self.fills):
            raise ValueError("fill batch broker identity differs")
        sequences = tuple(fill.broker_sequence for fill in self.fills)
        if sequences != tuple(range(1, len(self.fills) + 1)):
            raise ValueError("fill sequence differs")
        if len({fill.fill_identity_hash for fill in self.fills}) != len(self.fills):
            raise ValueError("duplicate paper fill identity")
        _check(self, "result", BATCH_NS, id_field="batch_id")
        return self


class PaperBrokerSimulationAudit(DomainModel):
    audit_id: UUID
    scenario_hash: Sha256Hex
    submission_result_hash: Sha256Hex
    broker_order_id: NonEmptyStr
    fill_identity_hashes: tuple[Sha256Hex, ...]
    provenance_hash: Sha256Hex
    deterministic_result_hash: Sha256Hex
    audit_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        scenario: PaperExecutionScenario,
        submission: BrokerSubmissionResult,
        batch: PaperFillBatch,
    ) -> PaperBrokerSimulationAudit:
        if submission.broker_order_id != batch.broker_order_id:
            raise PaperSimulationError(PaperErrorCode.PAPER_ADAPTER_STATE_CONFLICT)
        result_hash = portfolio_semantic_hash(
            {
                "submission": submission.response_hash,
                "batch": batch.result_hash,
                "scenario": scenario.scenario_hash,
            }
        )
        return _finish(
            cls,
            {
                "scenario_hash": scenario.scenario_hash,
                "submission_result_hash": submission.response_hash,
                "broker_order_id": batch.broker_order_id,
                "fill_identity_hashes": tuple(
                    fill.fill_identity_hash for fill in batch.fills
                ),
                "provenance_hash": batch.provenance.provenance_hash,
                "deterministic_result_hash": result_hash,
            },
            "audit",
            AUDIT_NS,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        _check(self, "audit", AUDIT_NS)
        return self


class PaperLatencyModel(Protocol):
    @property
    def identity(self) -> PaperModelIdentity: ...

    def resolve_timestamp(self, timestamp: datetime) -> datetime: ...


class PaperCommissionModel(Protocol):
    @property
    def identity(self) -> PaperModelIdentity: ...

    def commission_for(self, *, sequence: int) -> Decimal: ...


class PaperFillModel(Protocol):
    @property
    def identity(self) -> PaperModelIdentity: ...

    def generate(
        self,
        *,
        request: BrokerSubmissionRequest,
        broker_order_id: str,
        adapter: BrokerAdapterIdentity,
        context: PaperMarketContext,
        policy: PaperExecutionPolicy,
        scenario: PaperExecutionScenario,
        latency_model: PaperLatencyModel,
        commission_model: PaperCommissionModel,
    ) -> PaperFillBatch: ...


class ZeroLatencySyntheticTestModel:
    def __init__(self, *, version: str = "1.0.0") -> None:
        self._identity = PaperModelIdentity.create(
            kind=PaperModelKind.LATENCY,
            model_name="ZERO_LATENCY_SYNTHETIC_TEST_ONLY",
            version=version,
            configuration={"latency": "zero", "authority": "synthetic-test-only"},
        )

    @property
    def identity(self) -> PaperModelIdentity:
        return self._identity

    def resolve_timestamp(self, timestamp: datetime) -> datetime:
        return timestamp


class FixedCommissionSyntheticTestModel:
    def __init__(
        self, *, per_fill: Decimal = Decimal("0"), version: str = "1.0.0"
    ) -> None:
        if per_fill < 0:
            raise ValueError("synthetic commission cannot be negative")
        self._per_fill = per_fill
        self._identity = PaperModelIdentity.create(
            kind=PaperModelKind.COMMISSION,
            model_name="FIXED_COMMISSION_SYNTHETIC_TEST_ONLY",
            version=version,
            configuration={
                "per_fill": str(per_fill),
                "authority": "synthetic-test-only",
            },
        )

    @property
    def identity(self) -> PaperModelIdentity:
        return self._identity

    def commission_for(self, *, sequence: int) -> Decimal:
        if sequence <= 0:
            raise ValueError("fill sequence must be positive")
        return self._per_fill


class DeterministicPaperFillModelV1:
    def __init__(self, *, version: str = "1.0.0") -> None:
        self._identity = PaperModelIdentity.create(
            kind=PaperModelKind.FILL,
            model_name="DETERMINISTIC_PAPER_FILL_MODEL_V1_ENGINEERING_ONLY",
            version=version,
            configuration={
                "price": "explicit_reference_price",
                "randomness": "none",
                "authority": "engineering-only",
            },
        )

    @property
    def identity(self) -> PaperModelIdentity:
        return self._identity

    def generate(
        self,
        *,
        request: BrokerSubmissionRequest,
        broker_order_id: str,
        adapter: BrokerAdapterIdentity,
        context: PaperMarketContext,
        policy: PaperExecutionPolicy,
        scenario: PaperExecutionScenario,
        latency_model: PaperLatencyModel,
        commission_model: PaperCommissionModel,
    ) -> PaperFillBatch:
        _validate_model_authority(
            policy=policy,
            scenario=scenario,
            fill=self.identity,
            latency=latency_model.identity,
            commission=commission_model.identity,
        )
        if context.source_identity != scenario.market_context_authority:
            raise PaperSimulationError(PaperErrorCode.PAPER_MARKET_CONTEXT_MISSING)
        if context.symbol != request.symbol:
            raise PaperSimulationError(PaperErrorCode.PAPER_MARKET_CONTEXT_MISSING)
        if context.market_state is PaperMarketState.CLOSED:
            raise PaperSimulationError(PaperErrorCode.PAPER_MARKET_CLOSED)
        if context.market_state is PaperMarketState.HALTED:
            raise PaperSimulationError(PaperErrorCode.PAPER_MARKET_HALTED)
        if context.reference_price is None:
            raise PaperSimulationError(PaperErrorCode.PAPER_REFERENCE_PRICE_INVALID)
        if request.order_type not in policy.supported_order_types:
            raise PaperSimulationError(PaperErrorCode.PAPER_POLICY_MISMATCH)
        provenance = PaperExecutionProvenance.create(
            scenario=scenario, context=context, adapter=adapter
        )
        if scenario.fill_behavior is PaperFillBehavior.NO_FILL or not _limit_matches(
            request, context.reference_price
        ):
            return PaperFillBatch.create(
                broker_order_id=broker_order_id,
                request=request,
                fills=(),
                provenance=provenance,
            )
        fill_timestamp = latency_model.resolve_timestamp(context.timestamp)
        fills = tuple(
            BrokerFillEvent.create(
                adapter=adapter,
                client_order_id=request.client_order_id,
                broker_order_id=broker_order_id,
                broker_fill_id=_paper_fill_id(
                    request=request,
                    broker_order_id=broker_order_id,
                    context=context,
                    scenario=scenario,
                    fill_model=self.identity,
                    sequence=sequence,
                ),
                order_id=request.order_id,
                symbol=request.symbol,
                side=request.side,
                fill_quantity=request.quantity * fraction,
                fill_price=context.reference_price,
                commission=commission_model.commission_for(sequence=sequence),
                fill_timestamp=fill_timestamp,
                received_at=fill_timestamp,
                broker_sequence=sequence,
            )
            for sequence, fraction in enumerate(scenario.fill_fractions, 1)
        )
        return PaperFillBatch.create(
            broker_order_id=broker_order_id,
            request=request,
            fills=fills,
            provenance=provenance,
        )


@dataclass(frozen=True, slots=True)
class _VenueOrder:
    request_hash: str
    order_id: UUID
    client_order_id: str
    broker_order_id: str
    quantity: Decimal
    status: PaperVenueOrderStatus
    cumulative_filled_quantity: Decimal
    submission: BrokerSubmissionResult
    fill_batch: PaperFillBatch | None = None
    cancel_effective_at: datetime | None = None


class PaperBrokerAdapter:
    """In-memory external-venue simulator; never mutates QuantOS domain state."""

    def __init__(
        self,
        *,
        venue: PaperVenueIdentity,
        account: PaperAccount,
        policy: PaperExecutionPolicy,
        scenario: PaperExecutionScenario,
        fill_model: PaperFillModel,
        latency_model: PaperLatencyModel,
        commission_model: PaperCommissionModel,
        randomness: PaperRandomnessPolicy,
    ) -> None:
        self._validate_authority(
            venue,
            account,
            policy,
            scenario,
            fill_model,
            latency_model,
            commission_model,
            randomness,
        )
        self.venue = venue
        self.account = account
        self.policy = policy
        self.scenario = scenario
        self.fill_model = fill_model
        self.latency_model = latency_model
        self.commission_model = commission_model
        self.randomness = randomness
        self._identity = venue.broker_adapter_identity()
        self._orders: dict[str, _VenueOrder] = {}
        self._request_hashes: dict[str, str] = {}
        self._submissions: dict[str, BrokerSubmissionResult] = {}
        self.submit_calls = 0
        self.lookup_calls = 0
        self.cancel_calls = 0

    @property
    def identity(self) -> BrokerAdapterIdentity:
        return self._identity

    async def submit_order(
        self, request: BrokerSubmissionRequest
    ) -> BrokerSubmissionResult:
        self.submit_calls += 1
        if request.adapter_identity_hash != self.identity.identity_hash:
            raise PaperSimulationError(PaperErrorCode.PAPER_VENUE_MISMATCH)
        existing_hash = self._request_hashes.get(request.client_order_id)
        existing_result = self._submissions.get(request.client_order_id)
        if existing_hash is not None or existing_result is not None:
            if existing_hash != request.request_hash or existing_result is None:
                raise PaperSimulationError(PaperErrorCode.PAPER_ADAPTER_STATE_CONFLICT)
            return existing_result
        if self.scenario.submission_behavior is PaperSubmissionBehavior.REJECT:
            result = BrokerSubmissionResult.create(
                request=request,
                status=BrokerSubmissionStatus.REJECTED,
                broker_order_id=None,
                accepted_at=None,
                reason_code="PAPER_ENGINEERING_SCENARIO_REJECT",
                adapter_identity_hash=self.identity.identity_hash,
            )
            self._request_hashes[request.client_order_id] = request.request_hash
            self._submissions[request.client_order_id] = result
            return result
        broker_order_id = _paper_order_id(
            request.client_order_id, self.venue, self.scenario
        )
        result = BrokerSubmissionResult.create(
            request=request,
            status=BrokerSubmissionStatus.SUBMITTED,
            broker_order_id=broker_order_id,
            accepted_at=self.scenario.fixture_timestamp,
            reason_code="PAPER_ENGINEERING_SCENARIO_ACCEPT",
            adapter_identity_hash=self.identity.identity_hash,
        )
        self._request_hashes[request.client_order_id] = request.request_hash
        self._submissions[request.client_order_id] = result
        self._orders[request.client_order_id] = _VenueOrder(
            request_hash=request.request_hash,
            order_id=request.order_id,
            client_order_id=request.client_order_id,
            broker_order_id=broker_order_id,
            quantity=request.quantity,
            status=PaperVenueOrderStatus.OPEN,
            cumulative_filled_quantity=Decimal("0"),
            submission=result,
        )
        return result

    async def get_order_status(self, client_order_id: str) -> BrokerStatusLookup:
        self.lookup_calls += 1
        result = self._submissions.get(client_order_id)
        status = (
            BrokerLookupStatus.NOT_FOUND
            if result is None
            else BrokerLookupStatus.FOUND_ACCEPTED
            if result.status is BrokerSubmissionStatus.SUBMITTED
            else BrokerLookupStatus.FOUND_REJECTED
        )
        return BrokerStatusLookup.create(
            client_order_id=client_order_id,
            status=status,
            broker_order_id=None if result is None else result.broker_order_id,
            strong_not_found=result is None,
            reason_code=(
                "PAPER_ENGINEERING_STRONG_NOT_FOUND"
                if result is None
                else "PAPER_ENGINEERING_FOUND_ACCEPTED"
                if status is BrokerLookupStatus.FOUND_ACCEPTED
                else "PAPER_ENGINEERING_FOUND_REJECTED"
            ),
            observed_at=self.scenario.fixture_timestamp,
            adapter_identity_hash=self.identity.identity_hash,
        )

    async def cancel_order(self, client_order_id: str) -> None:
        """Satisfy BrokerAdapter; local lifecycle remains owned by M4 services."""
        self.cancel_calls += 1
        self._cancel_venue(client_order_id, self.scenario.fixture_timestamp)

    def cancellation_adapter(self) -> BrokerCancellationAdapter:
        return _PaperCancellationAdapter(self)

    def generate_fills(
        self,
        *,
        request: BrokerSubmissionRequest,
        context: PaperMarketContext,
    ) -> PaperFillBatch:
        order = self._orders.get(request.client_order_id)
        if order is None or order.request_hash != request.request_hash:
            raise PaperSimulationError(PaperErrorCode.PAPER_ADAPTER_STATE_CONFLICT)
        if order.status is PaperVenueOrderStatus.CANCELLED:
            raise PaperSimulationError(PaperErrorCode.PAPER_ADAPTER_STATE_CONFLICT)
        if order.fill_batch is not None:
            expected_context = order.fill_batch.provenance.market_context_hash
            if expected_context != context.context_hash:
                raise PaperSimulationError(
                    PaperErrorCode.PAPER_SCENARIO_IDENTITY_CONFLICT
                )
            return order.fill_batch
        batch = self.fill_model.generate(
            request=request,
            broker_order_id=order.broker_order_id,
            adapter=self.identity,
            context=context,
            policy=self.policy,
            scenario=self.scenario,
            latency_model=self.latency_model,
            commission_model=self.commission_model,
        )
        cumulative = sum((fill.fill_quantity for fill in batch.fills), Decimal("0"))
        if cumulative > order.quantity:
            raise PaperSimulationError(PaperErrorCode.PAPER_ADAPTER_STATE_CONFLICT)
        status = (
            PaperVenueOrderStatus.FILLED
            if cumulative == order.quantity
            else PaperVenueOrderStatus.PARTIALLY_FILLED
            if cumulative > 0
            else PaperVenueOrderStatus.OPEN
        )
        self._orders[request.client_order_id] = replace(
            order,
            status=status,
            cumulative_filled_quantity=cumulative,
            fill_batch=batch,
        )
        return batch

    def create_audit(
        self, *, request: BrokerSubmissionRequest, batch: PaperFillBatch
    ) -> PaperBrokerSimulationAudit:
        order = self._orders.get(request.client_order_id)
        if order is None:
            raise PaperSimulationError(PaperErrorCode.PAPER_ADAPTER_STATE_CONFLICT)
        return PaperBrokerSimulationAudit.create(
            scenario=self.scenario, submission=order.submission, batch=batch
        )

    @staticmethod
    def _validate_authority(
        venue: PaperVenueIdentity,
        account: PaperAccount,
        policy: PaperExecutionPolicy,
        scenario: PaperExecutionScenario,
        fill_model: PaperFillModel,
        latency_model: PaperLatencyModel,
        commission_model: PaperCommissionModel,
        randomness: PaperRandomnessPolicy,
    ) -> None:
        if venue.environment is not ExecutionEnvironment.SIMULATION:
            raise PaperSimulationError(PaperErrorCode.PAPER_ENVIRONMENT_NOT_AUTHORIZED)
        if account.venue_identity_hash != venue.venue_hash:
            raise PaperSimulationError(PaperErrorCode.PAPER_ACCOUNT_MISMATCH)
        if policy.venue_identity_hash != venue.venue_hash:
            raise PaperSimulationError(PaperErrorCode.PAPER_VENUE_MISMATCH)
        if (
            scenario.paper_account_hash != account.account_hash
            or scenario.venue_identity_hash != venue.venue_hash
            or scenario.execution_policy_hash != policy.policy_hash
            or scenario.randomness_policy_hash != randomness.randomness_hash
        ):
            raise PaperSimulationError(PaperErrorCode.PAPER_SCENARIO_IDENTITY_CONFLICT)
        _validate_model_authority(
            policy=policy,
            scenario=scenario,
            fill=fill_model.identity,
            latency=latency_model.identity,
            commission=commission_model.identity,
        )

    def _cancel_venue(self, client_order_id: str, at: datetime) -> _VenueOrder:
        order = self._orders.get(client_order_id)
        if order is None or order.status is PaperVenueOrderStatus.FILLED:
            raise PaperSimulationError(PaperErrorCode.PAPER_ADAPTER_STATE_CONFLICT)
        updated = replace(
            order, status=PaperVenueOrderStatus.CANCELLED, cancel_effective_at=at
        )
        self._orders[client_order_id] = updated
        return updated


class _PaperCancellationAdapter:
    def __init__(self, venue: PaperBrokerAdapter) -> None:
        self._venue = venue
        self.cancel_calls = 0
        self.status_lookup_calls = 0

    @property
    def identity(self) -> BrokerAdapterIdentity:
        return self._venue.identity

    async def cancel_order(self, request: BrokerCancelRequest) -> BrokerCancelResult:
        self.cancel_calls += 1
        self._validate(request)
        if request.client_order_id is None:
            raise CancelAdapterCallError(CancelErrorCode.CANCEL_NOT_ALLOWED, sent=False)
        self._venue._cancel_venue(
            request.client_order_id, self._venue.scenario.fixture_timestamp
        )
        return BrokerCancelResult.create(
            request=request,
            status=CancelResultStatus.CANCELLED,
            reason_code="PAPER_ENGINEERING_CANCELLED",
            acknowledged_at=self._venue.scenario.fixture_timestamp,
            cancel_effective_at=self._venue.scenario.fixture_timestamp,
        )

    async def get_broker_order_status(
        self, request: BrokerCancelRequest
    ) -> BrokerOrderStatusReport:
        self.status_lookup_calls += 1
        self._validate(request)
        order = self._venue._orders.get(request.client_order_id or "")
        if order is None:
            state = BrokerOrderState.NOT_FOUND
            cumulative: Decimal | None = None
            effective = None
        else:
            state = {
                PaperVenueOrderStatus.OPEN: BrokerOrderState.OPEN,
                PaperVenueOrderStatus.PARTIALLY_FILLED: (
                    BrokerOrderState.PARTIALLY_FILLED
                ),
                PaperVenueOrderStatus.FILLED: BrokerOrderState.FILLED,
                PaperVenueOrderStatus.CANCELLED: BrokerOrderState.CANCELLED,
            }[order.status]
            cumulative = order.cumulative_filled_quantity
            effective = order.cancel_effective_at
        return BrokerOrderStatusReport.create(
            client_order_id=request.client_order_id or "missing-client-order-id",
            broker_order_id=request.broker_order_id or "missing-broker-order-id",
            state=state,
            cumulative_filled_quantity=cumulative,
            cancel_effective_at=effective,
            observed_at=self._venue.scenario.fixture_timestamp,
            adapter_identity_hash=self.identity.identity_hash,
        )

    def _validate(self, request: BrokerCancelRequest) -> None:
        if request.local_only:
            raise CancelAdapterCallError(CancelErrorCode.CANCEL_NOT_ALLOWED, sent=False)
        if request.adapter_identity_hash != self.identity.identity_hash:
            raise CancelAdapterCallError(
                CancelErrorCode.ADAPTER_AUTHORITY_MISMATCH, sent=False
            )


def paper_broker_order_id(
    client_order_id: str,
    venue: PaperVenueIdentity,
    scenario: PaperExecutionScenario,
    *,
    session_id: UUID | None = None,
) -> str:
    """Return the frozen deterministic ID, optionally scoped to a durable session."""
    material: dict[str, object] = {
        "client_order_id": client_order_id,
        "venue_identity_hash": venue.venue_hash,
        "scenario_hash": scenario.scenario_hash,
    }
    if session_id is not None:
        material["session_id"] = str(session_id)
    return f"paper-{portfolio_semantic_hash(material)[:24]}"


def _paper_order_id(
    client_order_id: str,
    venue: PaperVenueIdentity,
    scenario: PaperExecutionScenario,
) -> str:
    return paper_broker_order_id(client_order_id, venue, scenario)


def _paper_fill_id(
    *,
    request: BrokerSubmissionRequest,
    broker_order_id: str,
    context: PaperMarketContext,
    scenario: PaperExecutionScenario,
    fill_model: PaperModelIdentity,
    sequence: int,
) -> str:
    value = portfolio_semantic_hash(
        {
            "request_hash": request.request_hash,
            "broker_order_id": broker_order_id,
            "context_hash": context.context_hash,
            "scenario_hash": scenario.scenario_hash,
            "fill_model_hash": fill_model.identity_hash,
            "sequence": sequence,
        }
    )
    return f"paper-fill-{value[:24]}"


def _limit_matches(request: BrokerSubmissionRequest, price: Decimal) -> bool:
    if request.order_type is OrderType.MARKET:
        return True
    if request.limit_price is None:
        return False
    return (
        price <= request.limit_price
        if request.side is Side.BUY
        else price >= request.limit_price
    )


def _validate_model_authority(
    *,
    policy: PaperExecutionPolicy,
    scenario: PaperExecutionScenario,
    fill: PaperModelIdentity,
    latency: PaperModelIdentity,
    commission: PaperModelIdentity,
) -> None:
    checks = (
        (
            policy.fill_model_identity_hash == fill.identity_hash
            and scenario.fill_model_hash == fill.identity_hash,
            PaperErrorCode.PAPER_FILL_MODEL_MISMATCH,
        ),
        (
            policy.latency_model_identity_hash == latency.identity_hash
            and scenario.latency_model_hash == latency.identity_hash,
            PaperErrorCode.PAPER_LATENCY_MODEL_MISMATCH,
        ),
        (
            policy.commission_model_identity_hash == commission.identity_hash
            and scenario.commission_model_hash == commission.identity_hash,
            PaperErrorCode.PAPER_COMMISSION_MODEL_MISMATCH,
        ),
    )
    for valid, code in checks:
        if not valid:
            raise PaperSimulationError(code)


def _finish(
    model: type[_Hashed],
    values: dict[str, object],
    prefix: str,
    namespace: UUID,
    *,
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
        {**values, identity: uuid5(namespace, value_hash), digest: value_hash}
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
    if getattr(value, digest) != expected or getattr(value, identity) != uuid5(
        namespace, expected
    ):
        raise ValueError(f"{prefix} identity differs")
