"""Immutable portfolio accounting state, policy, context, and transition models."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import field_validator, model_validator

from quantos.core.models import PortfolioSnapshot, Position, Trade
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import SemanticVersion, Sha256Hex
from quantos.core.types import NonEmptyStr, NonNegativeDecimal, UtcDateTime
from quantos.portfolio.accounting_enums import (
    AccountingPositionMode,
    CommissionTreatment,
    CostBasisMethod,
    PortfolioTransitionType,
    TradeAccountingPolicyStatus,
    TradeApplicationStatus,
)
from quantos.portfolio.models import CashBalance, portfolio_semantic_hash

POLICY_NAMESPACE = UUID("57253d4e-9c66-560a-86df-ae92d95c00f8")
CONTEXT_NAMESPACE = UUID("9b25b23f-47f4-5202-b06b-bfb7b39f4481")
STATE_NAMESPACE = UUID("cd069bef-abed-5754-b9e6-f484528006e8")
TRANSITION_NAMESPACE = UUID("339b448e-fd3f-5c62-b785-ce9a18fc4d19")

_HashedModel = TypeVar("_HashedModel", bound=DomainModel)


def _currency(value: str) -> str:
    normalized = value.strip().upper()
    if len(normalized) != 3 or not normalized.isalpha():
        raise ValueError("currency must be a three-letter alphabetic code")
    return normalized


def trade_semantic_hash(trade: Trade) -> str:
    return portfolio_semantic_hash(trade.model_dump(mode="json"))


class AccountingInstrumentIdentity(DomainModel):
    instrument_id: UUID
    symbol: NonEmptyStr
    exchange: NonEmptyStr
    currency: str

    _normalize_currency = field_validator("currency")(_currency)

    @field_validator("exchange")
    @classmethod
    def normalize_exchange(cls, value: str) -> str:
        return value.strip().upper()


class TradeAccountingContext(DomainModel):
    context_id: UUID
    trade_id: UUID
    instrument: AccountingInstrumentIdentity
    position_mode: AccountingPositionMode
    context_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        trade_id: UUID,
        instrument: AccountingInstrumentIdentity,
        position_mode: AccountingPositionMode = AccountingPositionMode.DIRECTIONAL,
    ) -> TradeAccountingContext:
        return _finalize_hashed(
            cls,
            {
                "trade_id": trade_id,
                "instrument": instrument,
                "position_mode": position_mode,
            },
            "context",
            CONTEXT_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_context(self) -> Self:
        expected = _model_hash(self, {"context_id", "context_hash"})
        if self.context_hash != expected or self.context_id != uuid5(
            CONTEXT_NAMESPACE, expected
        ):
            raise ValueError("trade accounting context identity differs")
        return self


class TradeAccountingPolicy(DomainModel):
    policy_id: UUID
    version: SemanticVersion
    name: NonEmptyStr
    status: TradeAccountingPolicyStatus
    base_currency: str
    cost_basis_method: CostBasisMethod
    commission_treatment: CommissionTreatment
    out_of_order_behavior: NonEmptyStr
    duplicate_behavior: NonEmptyStr
    crossing_zero_behavior: NonEmptyStr
    cash_constraint: NonEmptyStr
    equal_timestamp_ordering: NonEmptyStr
    tax_lot_accounting: NonEmptyStr
    created_at: UtcDateTime
    policy_hash: Sha256Hex

    _normalize_currency = field_validator("base_currency")(_currency)

    @classmethod
    def create_testing(
        cls,
        *,
        version: str,
        name: str,
        base_currency: str,
        created_at: datetime,
    ) -> TradeAccountingPolicy:
        return _finalize_hashed(
            cls,
            {
                "version": version,
                "name": name,
                "status": TradeAccountingPolicyStatus.TESTING,
                "base_currency": base_currency,
                "cost_basis_method": CostBasisMethod.AVERAGE_COST,
                "commission_treatment": (
                    CommissionTreatment.INCLUDED_IN_COST_BASIS_AND_REALIZED_PNL
                ),
                "out_of_order_behavior": "REJECT",
                "duplicate_behavior": "EXACT_NOOP_CONFLICT_REJECT",
                "crossing_zero_behavior": "CLOSE_THEN_OPEN_RESIDUAL",
                "cash_constraint": "CURRENT_CASH_ONLY_NO_NEGATIVE_CASH",
                "equal_timestamp_ordering": "INPUT_SEQUENCE",
                "tax_lot_accounting": "TAX_LOT_ACCOUNTING_OUT_OF_SCOPE",
                "created_at": created_at,
            },
            "policy",
            POLICY_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        expected = _model_hash(self, {"policy_id", "policy_hash"})
        if self.policy_hash != expected or self.policy_id != uuid5(
            POLICY_NAMESPACE, expected
        ):
            raise ValueError("trade accounting policy identity differs")
        return self


class AccountingPosition(DomainModel):
    instrument: AccountingInstrumentIdentity
    position: Position

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        if self.instrument.symbol != self.position.symbol:
            raise ValueError("accounting position instrument symbol differs")
        if self.position.quantity == Decimal("0"):
            raise ValueError("active accounting positions cannot have zero quantity")
        return self


class AppliedTradeIdentity(DomainModel):
    trade_id: UUID
    trade_hash: Sha256Hex
    accounting_context_hash: Sha256Hex
    applied_identity_hash: Sha256Hex
    sequence: int
    timestamp: UtcDateTime

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        expected = portfolio_semantic_hash(
            {
                "trade_id": str(self.trade_id),
                "trade_hash": self.trade_hash,
                "accounting_context_hash": self.accounting_context_hash,
            }
        )
        if self.applied_identity_hash != expected or self.sequence <= 0:
            raise ValueError("applied trade identity differs")
        return self


class PortfolioAccountingState(DomainModel):
    state_id: UUID
    portfolio_id: UUID
    base_currency: str
    cash: Decimal
    positions: tuple[AccountingPosition, ...]
    realized_pnl: Decimal
    cumulative_commission: NonNegativeDecimal
    applied_trades: tuple[AppliedTradeIdentity, ...]
    accounting_timestamp: UtcDateTime
    sequence: int
    policy_id: UUID
    policy_version: SemanticVersion
    policy_hash: Sha256Hex
    state_hash: Sha256Hex

    _normalize_currency = field_validator("base_currency")(_currency)

    @classmethod
    def create_initial(
        cls,
        *,
        portfolio_id: UUID,
        base_currency: str,
        cash: Decimal,
        accounting_timestamp: datetime,
        policy: TradeAccountingPolicy,
        positions: tuple[AccountingPosition, ...] = (),
        realized_pnl: Decimal = Decimal("0"),
        cumulative_commission: Decimal = Decimal("0"),
    ) -> PortfolioAccountingState:
        if _currency(base_currency) != policy.base_currency:
            raise ValueError("initial state currency differs from accounting policy")
        if cash < Decimal("0"):
            raise ValueError("current cash-only policy requires non-negative cash")
        ordered = tuple(sorted(positions, key=_accounting_position_sort_key))
        return finalize_accounting_state(
            {
                "portfolio_id": portfolio_id,
                "base_currency": base_currency,
                "cash": cash,
                "positions": ordered,
                "realized_pnl": realized_pnl,
                "cumulative_commission": cumulative_commission,
                "applied_trades": (),
                "accounting_timestamp": accounting_timestamp,
                "sequence": 0,
                "policy_id": policy.policy_id,
                "policy_version": policy.version,
                "policy_hash": policy.policy_hash,
            }
        )

    def to_portfolio_snapshot(self) -> PortfolioSnapshot:
        positions = tuple(item.position for item in self.positions)
        market_value = sum(
            (item.quantity * item.market_price for item in positions),
            start=Decimal("0"),
        )
        unrealized = sum(
            (item.unrealized_pnl for item in positions), start=Decimal("0")
        )
        return PortfolioSnapshot(
            portfolio_id=self.portfolio_id,
            timestamp=self.accounting_timestamp,
            cash=self.cash,
            market_value=market_value,
            total_equity=self.cash + market_value,
            unrealized_pnl=unrealized,
            realized_pnl=self.realized_pnl,
            positions=positions,
        )

    def cash_balance(self) -> CashBalance:
        return CashBalance(
            currency=self.base_currency,
            available_cash=self.cash,
            settled_cash=self.cash,
            total_cash=self.cash,
        )

    @model_validator(mode="after")
    def validate_state(self) -> Self:
        if self.cash < Decimal("0"):
            raise ValueError("current cash-only accounting state cannot be negative")
        if self.positions != tuple(
            sorted(self.positions, key=_accounting_position_sort_key)
        ):
            raise ValueError("accounting positions must use canonical order")
        instrument_ids = tuple(item.instrument.instrument_id for item in self.positions)
        venue_ids = tuple(
            (item.instrument.symbol, item.instrument.exchange)
            for item in self.positions
        )
        if len(set(instrument_ids)) != len(instrument_ids) or len(
            set(venue_ids)
        ) != len(venue_ids):
            raise ValueError("accounting position identities must be unique")
        if self.sequence != len(self.applied_trades):
            raise ValueError("accounting sequence differs from applied trade ledger")
        if tuple(item.sequence for item in self.applied_trades) != tuple(
            range(1, self.sequence + 1)
        ):
            raise ValueError("applied trade sequences must be contiguous")
        if len({item.trade_id for item in self.applied_trades}) != len(
            self.applied_trades
        ):
            raise ValueError("applied trade identities must be unique")
        if any(
            item.timestamp > self.accounting_timestamp for item in self.applied_trades
        ):
            raise ValueError("accounting timestamp precedes an applied trade")
        expected = _model_hash(self, {"state_id", "state_hash"})
        if self.state_hash != expected or self.state_id != uuid5(
            STATE_NAMESPACE, expected
        ):
            raise ValueError("portfolio accounting state identity differs")
        return self


class PortfolioTradeTransition(DomainModel):
    transition_id: UUID
    sequence: int
    prior_state_hash: Sha256Hex
    trade_id: UUID
    trade_hash: Sha256Hex
    accounting_context_hash: Sha256Hex
    transition_type: PortfolioTransitionType
    signed_quantity_delta: Decimal
    cash_delta: Decimal
    realized_pnl_delta: Decimal
    commission_delta: NonNegativeDecimal
    position_before: AccountingPosition | None
    position_after: AccountingPosition | None
    resulting_state_hash: Sha256Hex
    transition_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_transition(self) -> Self:
        if self.sequence < 0:
            raise ValueError("transition sequence cannot be negative")
        expected = _model_hash(self, {"transition_id", "transition_hash"})
        if self.transition_hash != expected or self.transition_id != uuid5(
            TRANSITION_NAMESPACE, expected
        ):
            raise ValueError("portfolio transition identity differs")
        return self


class PortfolioTradeApplication(DomainModel):
    status: TradeApplicationStatus
    state: PortfolioAccountingState
    transition: PortfolioTradeTransition


def finalize_accounting_state(values: dict[str, object]) -> PortfolioAccountingState:
    return _finalize_hashed(PortfolioAccountingState, values, "state", STATE_NAMESPACE)


def finalize_transition(values: dict[str, object]) -> PortfolioTradeTransition:
    return _finalize_hashed(
        PortfolioTradeTransition, values, "transition", TRANSITION_NAMESPACE
    )


def _accounting_position_sort_key(
    value: AccountingPosition,
) -> tuple[str, str, str]:
    return (
        value.instrument.symbol,
        value.instrument.exchange,
        str(value.instrument.instrument_id),
    )


def _model_hash(value: DomainModel, exclude: set[str]) -> str:
    return portfolio_semantic_hash(value.model_dump(mode="json", exclude=exclude))


def _finalize_hashed(
    model: type[_HashedModel],
    values: dict[str, object],
    prefix: str,
    namespace: UUID,
) -> _HashedModel:
    provisional_values: dict[str, Any] = {
        **values,
        f"{prefix}_id": UUID(int=0),
        f"{prefix}_hash": "0" * 64,
    }
    provisional = model.model_construct(**provisional_values)
    value_hash = _model_hash(
        cast(DomainModel, provisional), {f"{prefix}_id", f"{prefix}_hash"}
    )
    return model.model_validate(
        {
            **values,
            f"{prefix}_id": uuid5(namespace, value_hash),
            f"{prefix}_hash": value_hash,
        }
    )
