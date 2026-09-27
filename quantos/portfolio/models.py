"""Immutable portfolio mark, policy, valuation, and state models."""

from __future__ import annotations

import hashlib
from datetime import datetime
from decimal import Decimal
from typing import Any, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import field_validator, model_validator

from quantos.core.enums import PositionSide
from quantos.core.models import PortfolioSnapshot, Position
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import SemanticVersion, Sha256Hex
from quantos.core.types import NonEmptyStr, PositiveDecimal, UtcDateTime
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.portfolio.enums import (
    EquityStatus,
    MarkConflictStatus,
    MarkSelectionRule,
    MarkStalenessStatus,
    PortfolioValuationPolicyStatus,
    RatioStatus,
    UnrealizedPnLConsistency,
)

MARK_NAMESPACE = UUID("f7555379-97ef-566b-a34e-444306040d94")
MARK_CONTEXT_NAMESPACE = UUID("6af28aa5-c654-50a4-af89-a903afc44136")
VALUATION_POLICY_NAMESPACE = UUID("fc3242e0-34af-5dc0-b941-2fa38ac9a49b")
VALUATION_NAMESPACE = UUID("4b740088-8a81-5dc4-8051-582a822beb30")

_HashedModel = TypeVar("_HashedModel", bound=DomainModel)


def portfolio_semantic_hash(value: object) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _model_hash(value: DomainModel, *, exclude: set[str]) -> str:
    return portfolio_semantic_hash(value.model_dump(mode="json", exclude=exclude))


def _currency(value: str) -> str:
    normalized = value.strip().upper()
    if len(normalized) != 3 or not normalized.isalpha():
        raise ValueError("currency must be a three-letter alphabetic code")
    return normalized


class CashBalance(DomainModel):
    """Explicit single-currency cash facts supplied by accounting state."""

    currency: str
    available_cash: Decimal
    settled_cash: Decimal
    total_cash: Decimal

    _normalize_currency = field_validator("currency")(_currency)


class PortfolioMarketMark(DomainModel):
    """One approved, provider-independent instrument mark."""

    mark_id: UUID
    instrument_id: UUID
    symbol: NonEmptyStr
    exchange: NonEmptyStr
    currency: str
    price: PositiveDecimal
    timestamp: UtcDateTime
    source_identity: NonEmptyStr
    mark_hash: Sha256Hex

    _normalize_currency = field_validator("currency")(_currency)

    @field_validator("exchange")
    @classmethod
    def normalize_exchange(cls, value: str) -> str:
        return value.strip().upper()

    @classmethod
    def create(
        cls,
        *,
        instrument_id: UUID,
        symbol: str,
        exchange: str,
        currency: str,
        price: Decimal,
        timestamp: datetime,
        source_identity: str,
    ) -> PortfolioMarketMark:
        values: dict[str, object] = {
            "instrument_id": instrument_id,
            "symbol": symbol,
            "exchange": exchange,
            "currency": currency,
            "price": price,
            "timestamp": timestamp,
            "source_identity": source_identity,
        }
        return _finalize_hashed(cls, values, "mark", MARK_NAMESPACE)

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        expected = _model_hash(self, exclude={"mark_id", "mark_hash"})
        if self.mark_hash != expected or self.mark_id != uuid5(
            MARK_NAMESPACE, expected
        ):
            raise ValueError("portfolio market mark identity differs")
        return self


class PortfolioMarketContext(DomainModel):
    """Canonical approved marks; never performs a Provider fetch."""

    context_id: UUID
    marks: tuple[PortfolioMarketMark, ...]
    context_hash: Sha256Hex

    @classmethod
    def create(
        cls, *, marks: tuple[PortfolioMarketMark, ...]
    ) -> PortfolioMarketContext:
        ordered = tuple(sorted(marks, key=_mark_sort_key))
        values: dict[str, object] = {"marks": ordered}
        return _finalize_hashed(cls, values, "context", MARK_CONTEXT_NAMESPACE)

    @model_validator(mode="after")
    def validate_context(self) -> Self:
        if self.marks != tuple(sorted(self.marks, key=_mark_sort_key)):
            raise ValueError("portfolio market marks must use canonical order")
        instrument_ids = tuple(item.instrument_id for item in self.marks)
        venue_keys = tuple((item.symbol, item.exchange) for item in self.marks)
        if len(set(instrument_ids)) != len(instrument_ids):
            raise ValueError("market context instrument identities must be unique")
        if len(set(venue_keys)) != len(venue_keys):
            raise ValueError("market context symbol/exchange identities must be unique")
        expected = _model_hash(self, exclude={"context_id", "context_hash"})
        if self.context_hash != expected or self.context_id != uuid5(
            MARK_CONTEXT_NAMESPACE, expected
        ):
            raise ValueError("portfolio market context identity differs")
        return self


class PortfolioValuationPolicy(DomainModel):
    """Explicit mark and currency authority without arbitrary thresholds."""

    policy_id: UUID
    version: SemanticVersion
    name: NonEmptyStr
    status: PortfolioValuationPolicyStatus
    valuation_currency: str
    mark_selection_rule: MarkSelectionRule
    max_mark_age_seconds: PositiveDecimal | None = None
    stale_mark_handling: NonEmptyStr
    missing_mark_handling: NonEmptyStr
    zero_equity_handling: NonEmptyStr
    created_at: UtcDateTime
    policy_hash: Sha256Hex

    _normalize_currency = field_validator("valuation_currency")(_currency)

    @classmethod
    def create_testing(
        cls,
        *,
        version: str,
        name: str,
        valuation_currency: str,
        created_at: datetime,
        max_mark_age_seconds: Decimal | None = None,
    ) -> PortfolioValuationPolicy:
        values: dict[str, object] = {
            "version": version,
            "name": name,
            "status": PortfolioValuationPolicyStatus.TESTING,
            "valuation_currency": valuation_currency,
            "mark_selection_rule": MarkSelectionRule.APPROVED_CONTEXT,
            "max_mark_age_seconds": max_mark_age_seconds,
            "stale_mark_handling": "REJECT_WHEN_EXPLICIT_MAX_AGE_EXCEEDED",
            "missing_mark_handling": "FAIL_CLOSED",
            "zero_equity_handling": "RATIOS_AND_WEIGHTS_UNDEFINED",
            "created_at": created_at,
        }
        return _finalize_hashed(cls, values, "policy", VALUATION_POLICY_NAMESPACE)

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        expected = _model_hash(self, exclude={"policy_id", "policy_hash"})
        if self.policy_hash != expected or self.policy_id != uuid5(
            VALUATION_POLICY_NAMESPACE, expected
        ):
            raise ValueError("portfolio valuation policy identity differs")
        return self


class PositionValuation(DomainModel):
    instrument_id: UUID
    symbol: NonEmptyStr
    exchange: NonEmptyStr
    currency: str
    position_side: PositionSide
    quantity: Decimal
    average_price: Decimal
    source_market_price: Decimal
    approved_mark_price: PositiveDecimal
    mark_timestamp: UtcDateTime
    mark_hash: Sha256Hex
    mark_staleness: MarkStalenessStatus
    mark_conflict: MarkConflictStatus
    market_value: Decimal
    realized_pnl: Decimal
    source_unrealized_pnl: Decimal
    unrealized_pnl: Decimal
    unrealized_pnl_consistency: UnrealizedPnLConsistency
    signed_weight: Decimal | None
    absolute_weight: Decimal | None

    _normalize_currency = field_validator("currency")(_currency)


class PortfolioValuation(DomainModel):
    """Complete immutable Portfolio State at one valuation timestamp."""

    valuation_id: UUID
    portfolio_id: UUID
    source_snapshot_hash: Sha256Hex
    snapshot_hash: Sha256Hex
    cash: CashBalance
    valuation_currency: str
    positions: tuple[PositionValuation, ...]
    total_market_value: Decimal
    equity: Decimal
    nav: Decimal
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    gross_exposure: Decimal
    net_exposure: Decimal
    gross_exposure_ratio: Decimal | None
    net_exposure_ratio: Decimal | None
    equity_status: EquityStatus
    ratio_status: RatioStatus
    valuation_timestamp: UtcDateTime
    market_context_id: UUID
    market_context_hash: Sha256Hex
    policy_id: UUID
    policy_version: SemanticVersion
    policy_hash: Sha256Hex
    tax_lot_accounting: NonEmptyStr
    valuation_hash: Sha256Hex

    _normalize_currency = field_validator("valuation_currency")(_currency)

    def to_portfolio_snapshot(self) -> PortfolioSnapshot:
        """Return the existing core snapshot model for RiskContext integration."""

        positions = tuple(
            Position(
                symbol=item.symbol,
                quantity=item.quantity,
                average_price=item.average_price,
                market_price=item.approved_mark_price,
                unrealized_pnl=item.unrealized_pnl,
                realized_pnl=item.realized_pnl,
                position_side=item.position_side,
            )
            for item in self.positions
        )
        return PortfolioSnapshot(
            portfolio_id=self.portfolio_id,
            timestamp=self.valuation_timestamp,
            cash=self.cash.total_cash,
            market_value=self.total_market_value,
            total_equity=self.equity,
            unrealized_pnl=self.unrealized_pnl,
            realized_pnl=self.realized_pnl,
            positions=positions,
        )

    @model_validator(mode="after")
    def validate_valuation(self) -> Self:
        if self.positions != tuple(
            sorted(self.positions, key=_position_value_sort_key)
        ):
            raise ValueError("position valuations must use canonical order")
        calculated_market = sum(
            (item.market_value for item in self.positions), start=Decimal("0")
        )
        calculated_gross = sum(
            (abs(item.market_value) for item in self.positions), start=Decimal("0")
        )
        calculated_unrealized = sum(
            (item.unrealized_pnl for item in self.positions), start=Decimal("0")
        )
        if (
            self.total_market_value != calculated_market
            or self.net_exposure != calculated_market
            or self.gross_exposure != calculated_gross
            or self.equity != self.cash.total_cash + calculated_market
            or self.nav != self.equity
            or self.unrealized_pnl != calculated_unrealized
        ):
            raise ValueError("portfolio valuation aggregate facts differ")
        expected = _model_hash(self, exclude={"valuation_id", "valuation_hash"})
        if self.valuation_hash != expected or self.valuation_id != uuid5(
            VALUATION_NAMESPACE, expected
        ):
            raise ValueError("portfolio valuation identity differs")
        return self


def finalize_portfolio_valuation(values: dict[str, object]) -> PortfolioValuation:
    return _finalize_hashed(
        PortfolioValuation, values, "valuation", VALUATION_NAMESPACE
    )


def _mark_sort_key(value: PortfolioMarketMark) -> tuple[str, str, str, str]:
    return value.symbol, value.exchange, value.currency, str(value.instrument_id)


def _position_value_sort_key(
    value: PositionValuation,
) -> tuple[str, str, str, str]:
    return (
        value.symbol,
        value.exchange,
        value.position_side.value,
        str(value.instrument_id),
    )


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
        cast(DomainModel, provisional),
        exclude={f"{prefix}_id", f"{prefix}_hash"},
    )
    return model.model_validate(
        {
            **values,
            f"{prefix}_id": uuid5(namespace, value_hash),
            f"{prefix}_hash": value_hash,
        }
    )
