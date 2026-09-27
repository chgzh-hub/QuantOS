"""Frozen synthetic fixture registry for M3-02 engineering evaluation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid5

from quantos.core.enums import PositionSide
from quantos.core.models import PortfolioSnapshot, Position
from quantos.core.models.base import DomainModel
from quantos.portfolio.engine import PortfolioValuationEngine
from quantos.portfolio.enums import PortfolioValuationErrorCode
from quantos.portfolio.errors import PortfolioValuationError
from quantos.portfolio.models import (
    CashBalance,
    PortfolioMarketContext,
    PortfolioMarketMark,
    PortfolioValuationPolicy,
)

SYNTHETIC_NAMESPACE = UUID("dfb71d6e-09d6-56b8-902c-dbd36611112a")
SYNTHETIC_NOW = datetime(2026, 9, 27, tzinfo=timezone.utc)
SYNTHETIC_PORTFOLIO_ID = UUID("00000000-0000-0000-0000-000000003002")

SYNTHETIC_FIXTURE_REGISTRY = (
    "empty_cash_only_portfolio",
    "one_long_position",
    "multiple_long_positions",
    "short_generic_position",
    "net_positive_position",
    "net_negative_position",
    "zero_equity_portfolio",
    "negative_equity_portfolio",
    "missing_mark",
    "future_mark",
    "duplicate_position",
    "multi_currency_without_fx",
    "mark_conflict",
    "deterministic_replay",
)


class SyntheticValuationOutcome(DomainModel):
    fixture: str
    status: str
    valuation_hash: str | None = None
    error_code: PortfolioValuationErrorCode | None = None


def m3_testing_valuation_policy() -> PortfolioValuationPolicy:
    return PortfolioValuationPolicy.create_testing(
        version="1.0.0",
        name="M3-02 single-currency approved-mark testing policy",
        valuation_currency="USD",
        created_at=SYNTHETIC_NOW,
        max_mark_age_seconds=None,
    )


def run_synthetic_fixture_registry() -> tuple[SyntheticValuationOutcome, ...]:
    engine = PortfolioValuationEngine()
    policy = m3_testing_valuation_policy()
    results: list[SyntheticValuationOutcome] = []
    replay_hash: str | None = None
    for name in SYNTHETIC_FIXTURE_REGISTRY:
        snapshot, cash, context = build_synthetic_fixture(name)
        try:
            value = engine.value(
                snapshot=snapshot,
                cash=cash,
                market_context=context,
                policy=policy,
                valuation_timestamp=SYNTHETIC_NOW,
            )
        except PortfolioValuationError as error:
            results.append(
                SyntheticValuationOutcome(
                    fixture=name,
                    status="EXPECTED_FAIL_SAFE",
                    error_code=error.code,
                )
            )
            continue
        if name == "one_long_position":
            replay_hash = value.valuation_hash
        if name == "deterministic_replay" and value.valuation_hash != replay_hash:
            raise RuntimeError("Synthetic deterministic replay identity differs.")
        results.append(
            SyntheticValuationOutcome(
                fixture=name,
                status="VALUED",
                valuation_hash=value.valuation_hash,
            )
        )
    return tuple(results)


def build_synthetic_fixture(
    name: str,
) -> tuple[PortfolioSnapshot, CashBalance, PortfolioMarketContext]:
    if name == "empty_cash_only_portfolio":
        return _bundle(positions=(), cash="1000", marks=())
    if name in {"one_long_position", "deterministic_replay"}:
        position = _position("AAA", "2", "90", "100", PositionSide.LONG)
        return _bundle(positions=(position,), cash="1000", marks=(_mark("AAA", "100"),))
    if name == "multiple_long_positions":
        first = _position("AAA", "2", "90", "100", PositionSide.LONG)
        second = _position("BBB", "3", "50", "55", PositionSide.LONG)
        return _bundle(
            positions=(second, first),
            cash="500",
            marks=(_mark("BBB", "55"), _mark("AAA", "100")),
        )
    if name == "short_generic_position":
        position = _position("AAA", "-2", "100", "90", PositionSide.SHORT)
        return _bundle(positions=(position,), cash="1000", marks=(_mark("AAA", "90"),))
    if name == "net_positive_position":
        position = _position("AAA", "2", "90", "100", PositionSide.NET)
        return _bundle(positions=(position,), cash="1000", marks=(_mark("AAA", "100"),))
    if name == "net_negative_position":
        position = _position("AAA", "-2", "100", "90", PositionSide.NET)
        return _bundle(positions=(position,), cash="1000", marks=(_mark("AAA", "90"),))
    if name == "zero_equity_portfolio":
        position = _position("AAA", "1", "100", "100", PositionSide.LONG)
        return _bundle(positions=(position,), cash="-100", marks=(_mark("AAA", "100"),))
    if name == "negative_equity_portfolio":
        position = _position("AAA", "1", "100", "100", PositionSide.LONG)
        return _bundle(positions=(position,), cash="-200", marks=(_mark("AAA", "100"),))
    if name == "missing_mark":
        position = _position("AAA", "1", "100", "100", PositionSide.LONG)
        return _bundle(positions=(position,), cash="100", marks=())
    if name == "future_mark":
        position = _position("AAA", "1", "100", "100", PositionSide.LONG)
        return _bundle(
            positions=(position,),
            cash="100",
            marks=(
                _mark("AAA", "100", timestamp=SYNTHETIC_NOW + timedelta(seconds=1)),
            ),
        )
    if name == "duplicate_position":
        position = _position("AAA", "1", "100", "100", PositionSide.LONG)
        return _bundle(
            positions=(position, position),
            cash="100",
            marks=(_mark("AAA", "100"),),
        )
    if name == "multi_currency_without_fx":
        position = _position("AAA", "1", "100", "100", PositionSide.LONG)
        return _bundle(
            positions=(position,),
            cash="100",
            marks=(_mark("AAA", "100", currency="EUR"),),
        )
    if name == "mark_conflict":
        position = _position("AAA", "1", "80", "90", PositionSide.LONG)
        return _bundle(positions=(position,), cash="100", marks=(_mark("AAA", "100"),))
    raise ValueError("Unknown synthetic fixture identity.")


def _position(
    symbol: str,
    quantity: str,
    average_price: str,
    market_price: str,
    side: PositionSide,
) -> Position:
    quantity_value = Decimal(quantity)
    average = Decimal(average_price)
    market = Decimal(market_price)
    return Position(
        symbol=symbol,
        quantity=quantity_value,
        average_price=average,
        market_price=market,
        unrealized_pnl=quantity_value * (market - average),
        realized_pnl=Decimal("0"),
        position_side=side,
    )


def _mark(
    symbol: str,
    price: str,
    *,
    currency: str = "USD",
    timestamp: datetime = SYNTHETIC_NOW,
) -> PortfolioMarketMark:
    return PortfolioMarketMark.create(
        instrument_id=uuid5(SYNTHETIC_NAMESPACE, f"{symbol}:XNYS"),
        symbol=symbol,
        exchange="XNYS",
        currency=currency,
        price=Decimal(price),
        timestamp=timestamp,
        source_identity="synthetic-m3-02",
    )


def _bundle(
    *,
    positions: tuple[Position, ...],
    cash: str,
    marks: tuple[PortfolioMarketMark, ...],
) -> tuple[PortfolioSnapshot, CashBalance, PortfolioMarketContext]:
    cash_value = Decimal(cash)
    market = sum(
        (position.quantity * position.market_price for position in positions),
        start=Decimal("0"),
    )
    unrealized = sum(
        (position.unrealized_pnl for position in positions), start=Decimal("0")
    )
    snapshot = PortfolioSnapshot(
        portfolio_id=SYNTHETIC_PORTFOLIO_ID,
        timestamp=SYNTHETIC_NOW,
        cash=cash_value,
        market_value=market,
        total_equity=cash_value + market,
        unrealized_pnl=unrealized,
        realized_pnl=Decimal("0"),
        positions=positions,
    )
    cash_balance = CashBalance(
        currency="USD",
        available_cash=cash_value,
        settled_cash=cash_value,
        total_cash=cash_value,
    )
    return snapshot, cash_balance, PortfolioMarketContext.create(marks=marks)
